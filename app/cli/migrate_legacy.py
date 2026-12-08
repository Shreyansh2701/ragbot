#!/usr/bin/env python3
"""
Legacy Collection Migration Script.

Scans the Qdrant cluster for pre-existing collections (from GlobalChatbot v1)
and claims them into the relational database under the specified user account.
"""

import argparse
import sys
from pathlib import Path

# Add project root to sys.path when invoked directly as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.core.config import settings
from app.db.models import KnowledgeBase, User
from app.db.session import SessionLocal
from app.rag.vector_store import get_client


def migrate_collections(owner_email: str):
    db = SessionLocal()
    try:
        user = db.query(User).filter_by(email=owner_email.lower().strip()).first()
        if not user:
            print(f"Error: User with email '{owner_email}' not found.", file=sys.stderr)
            print("Please create the user first via /auth/register or ADMIN_EMAIL seed.", file=sys.stderr)
            sys.exit(1)

        client = get_client()
        collections_resp = client.get_collections()
        qdrant_cols = [c.name for c in collections_resp.collections]

        print(f"Found {len(qdrant_cols)} collections in Qdrant: {', '.join(qdrant_cols)}")

        claimed = 0
        for col_name in qdrant_cols:
            # Check if collection is already tracked in database
            existing = db.query(KnowledgeBase).filter_by(qdrant_col=col_name).first()
            if existing:
                print(f"  • '{col_name}' is already claimed by owner ID {existing.owner_id}. Skipping.")
                continue

            # Determine display name
            display_name = col_name
            if display_name.startswith("kb_"):
                display_name = display_name[3:]

            # Ensure unique display name for owner
            candidate_name = display_name
            idx = 1
            while db.query(KnowledgeBase).filter_by(owner_id=user.id, display_name=candidate_name).first():
                candidate_name = f"{display_name}_{idx}"
                idx += 1

            new_kb = KnowledgeBase(
                owner_id=user.id,
                display_name=candidate_name,
                qdrant_col=col_name,
            )
            db.add(new_kb)
            db.commit()
            print(f"  ✓ Claimed '{col_name}' as '{candidate_name}' (ID: {new_kb.id}) for user '{user.email}'.")
            claimed += 1

        print(f"\nMigration complete. Claimed {claimed} collections.")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Claim legacy Qdrant collections into GlobalChatbot v2 DB.")
    parser.add_argument("--owner", required=True, help="Email address of the user who will own the collections.")
    args = parser.parse_args()
    migrate_collections(args.owner)
