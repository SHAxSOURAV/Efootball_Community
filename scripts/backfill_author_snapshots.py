"""One-time idempotent backfill for stale embedded author snapshots.

Syncs `posts.author` and `post_comments.authorName` / `authorImage` against live
`users` and `admins` records using PyMongo Async bulk operations.

Usage:
    cd backend
    uv run python scripts/backfill_author_snapshots.py --dry-run
    uv run python scripts/backfill_author_snapshots.py
"""

import argparse
import asyncio
from typing import Any

from bson import ObjectId

from src.app.module.admin.admin_model import Admin
from src.app.module.post.post_interaction_model import PostComment
from src.app.module.post.post_model import Post
from src.app.module.user.author_sync_service import AUTHOR_SUMMARY_PROJECTION
from src.app.module.user.user_model import User
from src.connection.connect_db import connect_db, disconnect_db


async def backfill_author_snapshots(*, dry_run: bool = False) -> dict[str, int]:
    post_col = Post.get_pymongo_collection()
    comment_col = PostComment.get_pymongo_collection()

    post_author_ids = await post_col.distinct("authorId")
    comment_author_ids = await comment_col.distinct("authorId")
    all_oids: list[ObjectId] = list(
        {
            oid
            for oid in [*post_author_ids, *comment_author_ids]
            if isinstance(oid, ObjectId)
        }
    )

    if not all_oids:
        return {"authorsScanned": 0, "postsUpdated": 0, "commentsUpdated": 0}

    user_rows, admin_rows = await asyncio.gather(
        User.get_pymongo_collection()
        .find({"authId": {"$in": all_oids}}, AUTHOR_SUMMARY_PROJECTION)
        .to_list(length=len(all_oids)),
        Admin.get_pymongo_collection()
        .find({"authId": {"$in": all_oids}}, AUTHOR_SUMMARY_PROJECTION)
        .to_list(length=len(all_oids)),
    )

    profiles: dict[ObjectId, dict[str, Any]] = {}
    for row in [*admin_rows, *user_rows]:
        profiles[row["authId"]] = row

    posts_updated = 0
    comments_updated = 0

    for auth_oid, prof in profiles.items():
        name = prof.get("name") or "Player"
        profile_image = prof.get("profile_image")
        play_style = prof.get("playStyle")
        formation = prof.get("favoriteFormation")

        post_filter: dict[str, Any] = {
            "authorId": auth_oid,
            "$or": [
                {"author.name": {"$ne": name}},
                {"author.profile_image": {"$ne": profile_image}},
                {"author.playStyle": {"$ne": play_style}},
                {"author.favoriteFormation": {"$ne": formation}},
            ],
        }
        comment_filter: dict[str, Any] = {
            "authorId": auth_oid,
            "$or": [
                {"authorName": {"$ne": name}},
                {"authorImage": {"$ne": profile_image}},
            ],
        }

        if dry_run:
            p_cnt, c_cnt = await asyncio.gather(
                post_col.count_documents(post_filter),
                comment_col.count_documents(comment_filter),
            )
            posts_updated += int(p_cnt)
            comments_updated += int(c_cnt)
        else:
            p_res, c_res = await asyncio.gather(
                post_col.update_many(
                    post_filter,
                    {
                        "$set": {
                            "author.name": name,
                            "author.profile_image": profile_image,
                            "author.playStyle": play_style,
                            "author.favoriteFormation": formation,
                        }
                    },
                ),
                comment_col.update_many(
                    comment_filter,
                    {"$set": {"authorName": name, "authorImage": profile_image}},
                ),
            )
            posts_updated += int(p_res.modified_count)
            comments_updated += int(c_res.modified_count)

    return {
        "authorsScanned": len(profiles),
        "postsUpdated": posts_updated,
        "commentsUpdated": comments_updated,
    }


async def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill stale Post & PostComment author snapshots"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Count stale documents without writing updates",
    )
    args = parser.parse_args()

    await connect_db()
    try:
        stats = await backfill_author_snapshots(dry_run=args.dry_run)
        mode = "DRY RUN" if args.dry_run else "APPLIED"
        print(f"[{mode}] {stats}")
    finally:
        await disconnect_db()


if __name__ == "__main__":
    asyncio.run(_main())
