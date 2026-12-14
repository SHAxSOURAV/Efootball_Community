"""Guided Feedback, Visibility Privacy, Rate Limiting & Atomic Upvote Tests."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from src.app.module.feedback.feedback_service import (
    delete_feedback,
    get_feedback,
    list_public_feedbacks,
    post_feedback,
    toggle_feedback_vote,
    update_feedback_with_reply,
)
from src.error.api_error import ApiError
from src.util.base_document import utcnow


def _user(role: str = "USER") -> dict[str, str]:
    return {
        "authId": str(ObjectId()),
        "userId": str(ObjectId()),
        "email": "player@example.com",
        "role": role,
        "name": "Player One",
    }


@pytest.mark.asyncio
async def test_unauthenticated_feedback_forces_private_and_drops_image() -> None:
    inserted_docs: list[dict] = []

    class FakeFeedback:
        def __init__(self, **kw):
            self.id = ObjectId()
            self._kw = kw
            inserted_docs.append(kw)

        async def insert(self):
            return self

        def model_dump(self, by_alias: bool = True):
            return {"_id": self.id, **self._kw}

    with (
        patch("src.app.module.feedback.feedback_service.Feedback", FakeFeedback),
        patch("src.app.module.feedback.feedback_service.fire_and_forget", side_effect=lambda c: c.close()),
        patch("src.app.module.feedback.feedback_service.post_notification", return_value=AsyncMock()()),
    ):
        res = await post_feedback(
            None,
            {
                "name": "Guest",
                "email": "guest@example.com",
                "visibility": "public",
                "imageUrl": "https://cdn.example.com/evil.jpg",
                "feedback": "Please add dark mode",
            },
        )
    assert res["visibility"] == "private"
    assert res["imageUrl"] is None
    assert inserted_docs[0]["visibility"] == "private"


@pytest.mark.asyncio
async def test_feedback_rate_limit_and_guided_submission() -> None:
    user = _user()
    user_col = MagicMock()
    user_col.find_one = AsyncMock(return_value={"_id": ObjectId(user["userId"]), "name": "Rafiq", "email": "rafiq@gmail.com"})

    fake_redis = MagicMock()
    fake_redis.set = AsyncMock(side_effect=[True, False])
    fake_redis.incr = AsyncMock(return_value=1)
    fake_redis.expire = AsyncMock()

    class FakeFeedback:
        def __init__(self, **kw):
            self.id = ObjectId()
            self._kw = kw

        async def insert(self):
            return self

        def model_dump(self, by_alias: bool = True):
            return {"_id": self.id, **self._kw}

    with (
        patch("src.app.module.feedback.feedback_service.User.get_pymongo_collection", return_value=user_col),
        patch("src.app.module.feedback.feedback_service.Feedback", FakeFeedback),
        patch("src.app.module.feedback.feedback_service.get_redis_client", return_value=fake_redis),
        patch("src.app.module.feedback.feedback_service.fire_and_forget", side_effect=lambda c: c.close()),
        patch("src.app.module.feedback.feedback_service.post_notification", return_value=AsyncMock()()),
    ):
        res = await post_feedback(
            user,
            {
                "category": "bug_report",
                "visibility": "public",
                "subject": "Chat lag on scroll",
                "feedback": "Trade chat scrolls slow with screenshots.",
                "followUpAnswers": [{"question": "Where?", "answer": "Trade Chat"}],
                "imageUrl": "https://res.cloudinary.com/demo/image/upload/v1/bug.jpg",
            },
        )
        assert res["category"] == "bug_report"
        assert res["visibility"] == "public"
        assert res["imageUrl"].startswith("https://")

        with pytest.raises(ApiError, match="wait a few seconds"):
            await post_feedback(user, {"feedback": "Duplicate spam click"})


@pytest.mark.asyncio
async def test_public_feed_omits_email_and_sorts_by_top_votes() -> None:
    viewer = _user()
    other_auth = ObjectId()
    fb1_id = ObjectId()
    fb2_id = ObjectId()

    raw_docs = [
        {
            "_id": fb1_id,
            "authId": other_auth,
            "user": ObjectId(),
            "name": "Hasan",
            "email": "secret-hasan@gmail.com",
            "category": "feature_request",
            "subject": "More Filters",
            "feedback": "Please add squad rating filter.",
            "visibility": "public",
            "voteCount": 18,
            "status": "PLANNED",
            "createdAt": utcnow(),
        },
        {
            "_id": fb2_id,
            "authId": ObjectId(viewer["authId"]),
            "user": ObjectId(viewer["userId"]),
            "name": "Player One",
            "email": "player@example.com",
            "category": "bug_report",
            "subject": "Minor typo",
            "feedback": "Typo on giveaway header.",
            "visibility": "public",
            "voteCount": 3,
            "status": "PENDING",
            "createdAt": utcnow(),
        },
    ]

    sort_captured: list = []

    def fake_find(_flt):
        chain = MagicMock()
        chain.sort = lambda spec: (sort_captured.append(spec), chain)[1]
        chain.skip = lambda _s: chain
        chain.limit = lambda _l: chain
        chain.to_list = AsyncMock(return_value=raw_docs)
        return chain

    fb_col = MagicMock()
    fb_col.find = fake_find
    fb_col.count_documents = AsyncMock(return_value=2)
    fb_col.distinct = AsyncMock(return_value=["feature_request", "bug_report"])

    user_col = MagicMock()
    user_col.find = MagicMock(
        return_value=SimpleNamespace(
            to_list=AsyncMock(return_value=[{"_id": ObjectId(), "authId": other_auth, "name": "Hasan", "profile_image": "https://img/a.jpg"}])
        )
    )
    vote_col = MagicMock()
    vote_col.find = MagicMock(
        return_value=SimpleNamespace(to_list=AsyncMock(return_value=[{"feedbackId": fb1_id}]))
    )

    with (
        patch("src.app.module.feedback.feedback_service.Feedback.get_pymongo_collection", return_value=fb_col),
        patch("src.app.module.feedback.feedback_service.User.get_pymongo_collection", return_value=user_col),
        patch("src.app.module.feedback.feedback_service.FeedbackVote.get_pymongo_collection", return_value=vote_col),
    ):
        res = await list_public_feedbacks(viewer, {"sort": "top"})

    assert sort_captured[0][0] == ("voteCount", -1)
    assert "email" not in res["feedback"][0]
    assert res["feedback"][0]["hasVoted"] is True
    assert res["feedback"][1]["email"] == "player@example.com"
    assert res["meta"]["publicTotal"] == 2
    assert res["meta"]["availableCategories"] == ["bug_report", "feature_request"]


@pytest.mark.asyncio
async def test_private_feedback_idor_and_atomic_vote_toggle() -> None:
    viewer = _user()
    owner_auth = ObjectId()
    private_id = ObjectId()
    public_id = ObjectId()

    fb_col = MagicMock()
    fb_col.find_one = AsyncMock(
        side_effect=[
            {"_id": private_id, "authId": owner_auth, "user": ObjectId(), "visibility": "private", "isDeleted": False},
            {"_id": private_id, "visibility": "private", "voteCount": 0},
            {"_id": public_id, "visibility": "public", "voteCount": 0},
            {"_id": public_id, "visibility": "public", "voteCount": 1},
            {"_id": public_id, "visibility": "public", "voteCount": 1},
            {"_id": public_id, "voteCount": 1},
        ]
    )
    fb_col.find_one_and_update = AsyncMock(
        side_effect=[
            {"_id": public_id, "voteCount": 1},
            {"_id": public_id, "voteCount": 0},
        ]
    )

    vote_col = MagicMock()
    vote_col.find_one_and_delete = AsyncMock(side_effect=[None, {"_id": ObjectId()}, None])
    vote_col.insert_one = AsyncMock(side_effect=[SimpleNamespace(inserted_id=ObjectId()), DuplicateKeyError("dup")])

    async def fake_tx(fn):
        return await fn(None)

    with (
        patch("src.app.module.feedback.feedback_service.Feedback.get_pymongo_collection", return_value=fb_col),
        patch("src.app.module.feedback.feedback_service.FeedbackVote.get_pymongo_collection", return_value=vote_col),
        patch("src.app.module.feedback.feedback_service.run_in_transaction", side_effect=fake_tx),
    ):
        with pytest.raises(ApiError, match="private"):
            await get_feedback(viewer, {"feedbackId": str(private_id)})

        with pytest.raises(ApiError, match="only allowed on public"):
            await toggle_feedback_vote(viewer, str(private_id))

        up = await toggle_feedback_vote(viewer, str(public_id))
        assert up == {"feedbackId": str(public_id), "hasVoted": True, "voteCount": 1}

        down = await toggle_feedback_vote(viewer, str(public_id))
        assert down == {"feedbackId": str(public_id), "hasVoted": False, "voteCount": 0}

        dup = await toggle_feedback_vote(viewer, str(public_id))
        assert dup["hasVoted"] is True


@pytest.mark.asyncio
async def test_admin_update_notifies_author_and_delete_blocks_non_owner() -> None:
    admin = _user("SUPER_ADMIN")
    non_owner = _user("USER")
    fb_oid = ObjectId()
    author_uid = ObjectId()

    fb_col = MagicMock()
    fb_col.find_one = AsyncMock(return_value={"_id": fb_oid, "status": "PENDING", "user": author_uid})
    fb_col.find_one_and_update = AsyncMock(
        side_effect=[
            {"_id": fb_oid, "user": author_uid, "authId": ObjectId(), "status": "RESOLVED", "reply": "Fixed in v2", "visibility": "public"},
            None,
        ]
    )
    user_col = MagicMock()
    user_col.find = MagicMock(return_value=SimpleNamespace(to_list=AsyncMock(return_value=[])))
    vote_col = MagicMock()
    vote_col.find = MagicMock(return_value=SimpleNamespace(to_list=AsyncMock(return_value=[])))

    with (
        patch("src.app.module.feedback.feedback_service.Feedback.get_pymongo_collection", return_value=fb_col),
        patch("src.app.module.feedback.feedback_service.User.get_pymongo_collection", return_value=user_col),
        patch("src.app.module.feedback.feedback_service.FeedbackVote.get_pymongo_collection", return_value=vote_col),
        patch("src.app.module.feedback.feedback_service.post_notification", return_value=AsyncMock()()) as mock_notif,
        patch("src.app.module.feedback.feedback_service.fire_and_forget", side_effect=lambda c: c.close()),
    ):
        updated = await update_feedback_with_reply(admin, {"feedbackId": str(fb_oid), "reply": "Fixed in v2"})
        assert updated["status"] == "RESOLVED"
        mock_notif.assert_called_once()
        assert mock_notif.call_args.kwargs["data"]["type"] == "feedback"

        with pytest.raises(ApiError, match="not found or access denied"):
            await delete_feedback(non_owner, {"feedbackId": str(fb_oid)})
