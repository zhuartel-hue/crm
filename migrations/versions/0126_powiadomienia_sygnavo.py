"""Powiadomienia dla wlasciciela Sygnavo (nowa firma, zmiana planu, koniec okresu probnego): kolejka maili.
Tylko dodawanie; odwracalna.

Revision ID: 0126
Revises: 0125
"""
import sqlalchemy as sa
from alembic import op

revision = "0126"
down_revision = "0125"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sygnavo_notices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("body", sa.Text, nullable=False, server_default=""),
        sa.Column("org_ref", sa.Integer, nullable=True),
        sa.Column("sent_at", sa.DateTime, nullable=True),
        sa.Column("error", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("ix_sygnavo_notices_sent_at", "sygnavo_notices", ["sent_at"])


def downgrade() -> None:
    op.drop_index("ix_sygnavo_notices_sent_at", "sygnavo_notices")
    op.drop_table("sygnavo_notices")
