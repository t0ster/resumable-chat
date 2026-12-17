"""add chat owner

Revision ID: ac61a1c69a50
Revises: ce6745b9bfb1
Create Date: 2026-12-17 18:40:26.348618

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ac61a1c69a50"
down_revision: str | None = "ce6745b9bfb1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Chats from before sign-in have no owner to give them: drop them, with
    # their LangGraph threads (thread_id = chat id), so a chat created later
    # with a reused id can't inherit one. The checkpoint tables exist only
    # once LangGraph's setup() has run (after migrations, in prestart).
    op.execute("""
        DO $$
        BEGIN
            IF to_regclass('checkpoints') IS NOT NULL THEN
                DELETE FROM checkpoint_writes
                    WHERE thread_id IN (SELECT id::text FROM chat);
                DELETE FROM checkpoint_blobs
                    WHERE thread_id IN (SELECT id::text FROM chat);
                DELETE FROM checkpoints
                    WHERE thread_id IN (SELECT id::text FROM chat);
            END IF;
        END $$
    """)
    op.execute("DELETE FROM chat")
    op.add_column("chat", sa.Column("user_id", sa.Uuid(), nullable=False))
    op.drop_index(op.f("ix_chat_updated_at_id"), table_name="chat")
    op.create_index(
        "ix_chat_user_id_updated_at_id",
        "chat",
        ["user_id", "updated_at", "id"],
        unique=False,
    )
    op.create_foreign_key(
        "chat_user_id_fkey", "chat", "user", ["user_id"], ["id"], ondelete="CASCADE"
    )


def downgrade() -> None:
    op.drop_constraint("chat_user_id_fkey", "chat", type_="foreignkey")
    op.drop_index("ix_chat_user_id_updated_at_id", table_name="chat")
    op.create_index(
        op.f("ix_chat_updated_at_id"), "chat", ["updated_at", "id"], unique=False
    )
    op.drop_column("chat", "user_id")
