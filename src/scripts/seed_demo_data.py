"""Idempotent demo seed script: creates 10 verified eFootball users and 15 community posts.

Usage (from backend/):
    python -m src.scripts.seed_demo_data
"""

import asyncio
import sys
from datetime import timedelta
from typing import Any

from beanie import PydanticObjectId

from src.app.module.auth.auth_model import Auth
from src.app.module.legal.legal_model import LegalDocType
from src.app.module.legal.legal_service import LegalService
from src.app.module.post.post_model import Post, PostAuthorSummary
from src.app.module.user.user_model import User
from src.connection.connect_db import connect_db, disconnect_db
from src.util.base_document import utcnow
from src.util.enum import EnumUserRole

DEMO_PASSWORD = "Player@1234"

DEMO_USERS = [
    {
        "name": "Arif Hasan",
        "email": "arif.efootball@example.com",
        "playStyle": "QUICK_COUNTER",
        "favoritePlayer": "Kylian Mbappe",
        "favoriteFormation": "4-2-1-3",
        "address": "Dhaka, Bangladesh",
        "dateOfBirth": "2000-03-14",
    },
    {
        "name": "Nafis Rahman",
        "email": "nafis.efootball@example.com",
        "playStyle": "POSSESSION_GAME",
        "favoritePlayer": "Lionel Messi",
        "favoriteFormation": "4-3-3",
        "address": "Chattogram, Bangladesh",
        "dateOfBirth": "1999-07-22",
    },
    {
        "name": "Tariq Mahmud",
        "email": "tariq.efootball@example.com",
        "playStyle": "LONG_BALL_COUNTER",
        "favoritePlayer": "Erling Haaland",
        "favoriteFormation": "4-1-2-3",
        "address": "Sylhet, Bangladesh",
        "dateOfBirth": "2001-11-05",
    },
    {
        "name": "Sabbir Ahmed",
        "email": "sabbir.efootball@example.com",
        "playStyle": "OUT_WIDE",
        "favoritePlayer": "Vinicius Junior",
        "favoriteFormation": "3-2-3-2",
        "address": "Rajshahi, Bangladesh",
        "dateOfBirth": "1998-05-19",
    },
    {
        "name": "Rashed Karim",
        "email": "rashed.efootball@example.com",
        "playStyle": "QUICK_COUNTER",
        "favoritePlayer": "Jude Bellingham",
        "favoriteFormation": "4-2-2-2",
        "address": "Khulna, Bangladesh",
        "dateOfBirth": "2002-01-08",
    },
    {
        "name": "Mehedi Islam",
        "email": "mehedi.efootball@example.com",
        "playStyle": "POSSESSION_GAME",
        "favoritePlayer": "Kevin De Bruyne",
        "favoriteFormation": "4-1-4-1",
        "address": "Dhaka, Bangladesh",
        "dateOfBirth": "1997-09-30",
    },
    {
        "name": "Zayed Chowdhury",
        "email": "zayed.efootball@example.com",
        "playStyle": "LONG_BALL_COUNTER",
        "favoritePlayer": "Neymar Jr",
        "favoriteFormation": "4-3-1-2",
        "address": "Cumilla, Bangladesh",
        "dateOfBirth": "2000-12-11",
    },
    {
        "name": "Farhan Kabir",
        "email": "farhan.efootball@example.com",
        "playStyle": "QUICK_COUNTER",
        "favoritePlayer": "Cristiano Ronaldo",
        "favoriteFormation": "4-2-4",
        "address": "Barishal, Bangladesh",
        "dateOfBirth": "1999-02-27",
    },
    {
        "name": "Imran Hossain",
        "email": "imran.efootball@example.com",
        "playStyle": "OUT_WIDE",
        "favoritePlayer": "Mohamed Salah",
        "favoriteFormation": "3-4-3",
        "address": "Rangpur, Bangladesh",
        "dateOfBirth": "2001-06-16",
    },
    {
        "name": "Tanvir Alam",
        "email": "tanvir.efootball@example.com",
        "playStyle": "LONG_BALL",
        "favoritePlayer": "Rodri",
        "favoriteFormation": "5-2-1-2",
        "address": "Gazipur, Bangladesh",
        "dateOfBirth": "1998-08-03",
    },
]

DEMO_POSTS: list[dict[str, Any]] = [
    {
        "author_idx": 0,
        "headline": "4-2-1-3 Quick Counter Guide for Division 1 Push",
        "body": "Set one DMF on Anchoring and Deep Line so your back four never gets caught on through balls. Works great against 4-3-1-2 ping-pong meta.",
        "tags": ["tactics", "quickcounter", "division1"],
        "hours_ago": 1,
    },
    {
        "author_idx": 1,
        "headline": "Why Creative Playmaker AMF Beats Hole Player in Possession",
        "body": "Having a Creative Playmaker between your wingers creates constant triangular passing lanes around the box without draining stamina early.",
        "tags": ["possession", "amf", "tips"],
        "hours_ago": 2,
    },
    {
        "author_idx": 2,
        "headline": "Long Ball Counter Defense Setup That Stopped 12-Game Streak",
        "body": "Pairing an Anchor Man with an Orchestrator and keeping fullbacks Defensive gave me 6 clean sheets in a row tonight.",
        "tags": ["lbc", "defense", "squad"],
        "hours_ago": 3,
    },
    {
        "author_idx": 3,
        "headline": "Out Wide 3-2-3-2 Crossing Meta Breakdown",
        "body": "Use Cross Specialist RMF/LMF with Pinpoint Crossing and a Target Man or Fox in the Box CF. Stunning crosses from the half-space are lethal.",
        "tags": ["outwide", "crossing", "formation"],
        "hours_ago": 4,
    },
    {
        "author_idx": 4,
        "headline": "Best Progression Build for Epic Bellingham (AMF/CMF)",
        "body": "Give him 8 Passing, 10 Dribbling, 8 Dexterity, and 8 Lower Body Strength. He bosses midfield both defensively and in late box runs.",
        "tags": ["build", "bellingham", "midfield"],
        "hours_ago": 5,
    },
    {
        "author_idx": 5,
        "headline": "How to Beat High Press in the First 20 Minutes",
        "body": "Don't force passes out of your CBs. Trigger one-two with your GK to fullback, switch play diagonally to the opposite winger, and exploit empty space.",
        "tags": ["possession", "buildup", "gameplay"],
        "hours_ago": 6,
    },
    {
        "author_idx": 6,
        "headline": "Anyone Up for 1v1 Golden Goal Friendly Rooms Tonight?",
        "body": "Testing my new 4-3-1-2 diamond setup before weekend rank push. Drop a live room on Home if you want quick warm-up matches.",
        "tags": ["friendly", "goldengoal", "1v1"],
        "hours_ago": 7,
    },
    {
        "author_idx": 7,
        "headline": "4-2-4 Ultra Attacking Second Half Comeback Plan",
        "body": "Only switch to 4-2-4 after minute 60 when trailing. Bring on two Super-Sub CFs and set Counter Target on your main striker.",
        "tags": ["supersub", "comeback", "424"],
        "hours_ago": 8,
    },
    {
        "author_idx": 8,
        "headline": "Salah Blitz Curler Angles You Should Practice",
        "body": "Cut inside to the edge of the right half-space around 22 yards and power up 65% finesse. Keepers struggle to reach the far top corner.",
        "tags": ["salah", "finishing", "tips"],
        "hours_ago": 9,
    },
    {
        "author_idx": 9,
        "headline": "5-2-1-2 Counter Setup for Laggy Online Matches",
        "body": "When connection bars drop, simple two-pass transitions between your AMF and two Goal Poacher CFs are much more reliable than tight dribbling.",
        "tags": ["5212", "online", "tactics"],
        "hours_ago": 10,
    },
    {
        "author_idx": 0,
        "headline": "Top 5 Standard GP Players Still Worth Maxing Out",
        "body": "Base Mbappe, Rodri, Saliba, Courtois, and Pedri still outperform many featured cards when trained cleanly for team playstyle.",
        "tags": ["gpplayers", "squadbuilding", "f2p"],
        "hours_ago": 12,
    },
    {
        "author_idx": 1,
        "headline": "Double Touch + Stunning Shot Timing Tip",
        "body": "Trigger Double Touch slightly diagonally before pressing shoot rather than straight into the defender's hitbox.",
        "tags": ["skills", "dribbling", "tutorial"],
        "hours_ago": 14,
    },
    {
        "author_idx": 2,
        "headline": "Goalkeeper Skill Training Priority: Low Punt vs Fighting Spirit",
        "body": "Always add Low Punt first on Offensive GKs so you can launch fast counters right after catching a corner.",
        "tags": ["goalkeeper", "skills", "lbc"],
        "hours_ago": 16,
    },
    {
        "author_idx": 4,
        "headline": "Co-op 3v3 Room Etiquette for Smooth Wins",
        "body": "Don't spam teammate press with two players at once—one presses the ball carrier while the second cuts the passing lane.",
        "tags": ["3v3", "coop", "teamwork"],
        "hours_ago": 18,
    },
    {
        "author_idx": 5,
        "headline": "Weekend Division Rank Targets — What Rating Are You Aiming For?",
        "body": "Sitting at 1,840 rating right now with zero losses in the last 8 matches. Share your current formation and target rank below!",
        "tags": ["divisions", "rankpush", "community"],
        "hours_ago": 20,
    },
]


async def seed_demo_data() -> None:
    await connect_db()
    now = utcnow()

    bundle = await LegalService.get_active_bundle()
    terms_version = str(bundle[LegalDocType.TERMS_AND_CONDITIONS.value]["version"])
    privacy_version = str(bundle[LegalDocType.PRIVACY_POLICY.value]["version"])

    created_users = 0
    user_records: list[tuple[Auth, User]] = []

    for spec in DEMO_USERS:
        existing_auth = await Auth.find_one({"email": spec["email"]})
        if existing_auth:
            existing_user = await User.find_one({"authId": existing_auth.id})
            if existing_user:
                user_records.append((existing_auth, existing_user))
                continue

        auth = existing_auth
        if auth is None:
            auth = Auth(
                name=spec["name"],
                email=spec["email"],
                password=DEMO_PASSWORD,
                role=EnumUserRole.USER,
                status="ACTIVE",
                isVerified=True,
                isActive=True,
                acceptedTermsVersion=terms_version,
                acceptedTermsAt=now,
                acceptedPrivacyVersion=privacy_version,
                acceptedPrivacyAt=now,
            )
            await auth.insert()
            created_users += 1

        user = await User.find_one({"authId": auth.id})
        if user is None:
            user = User(
                authId=PydanticObjectId(auth.id),
                name=spec["name"],
                email=spec["email"],
                gender="MALE",
                dateOfBirth=spec["dateOfBirth"],
                playStyle=spec["playStyle"],
                favoritePlayer=spec["favoritePlayer"],
                favoriteFormation=spec["favoriteFormation"],
                address=spec["address"],
                profileCompleted=True,
            )
            await user.insert()

        user_records.append((auth, user))

    created_posts = 0
    for item in DEMO_POSTS:
        auth, user = user_records[item["author_idx"]]
        existing_post = await Post.find_one(
            {
                "authorId": PydanticObjectId(auth.id),
                "headline": item["headline"],
                "isDeleted": {"$ne": True},
            }
        )
        if existing_post:
            continue

        ts = now - timedelta(hours=int(item["hours_ago"]))
        post = Post(
            authorId=PydanticObjectId(auth.id),
            author=PostAuthorSummary(
                authId=PydanticObjectId(auth.id),
                userId=PydanticObjectId(user.id),
                name=user.name,
                profile_image=user.profile_image,
                playStyle=user.playStyle,
                favoriteFormation=user.favoriteFormation,
            ),
            headline=item["headline"],
            body=item["body"],
            tags=list(item["tags"]),
            photos=[],
            createdAt=ts,
            updatedAt=ts,
        )
        await post.insert()
        created_posts += 1

    total_users = await Auth.find({"role": EnumUserRole.USER, "isDeleted": {"$ne": True}}).count()
    total_posts = await Post.find({"isDeleted": {"$ne": True}}).count()
    print(
        f"Seed complete: +{created_users} users (total USERs={total_users}), "
        f"+{created_posts} posts (total posts={total_posts})"
    )

    await disconnect_db()


if __name__ == "__main__":
    try:
        asyncio.run(seed_demo_data())
        sys.exit(0)
    except Exception as exc:
        print("Demo seed failed:", exc, file=sys.stderr)
        sys.exit(1)
