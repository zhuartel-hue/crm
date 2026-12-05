"""Maile Sygnavo do klientow: wzory (systemowe i wlasne) i kolejka z zatwierdzaniem. Tylko dodawanie; odwracalna.

Revision ID: 0127
Revises: 0126
"""
import sqlalchemy as sa
from alembic import op

revision = "0127"
down_revision = "0126"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sygnavo_templates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("key", sa.String(30), nullable=True, unique=True),
        sa.Column("name", sa.String(120), nullable=False, server_default=""),
        sa.Column("subject", sa.String(300), nullable=False, server_default=""),
        sa.Column("body", sa.Text, nullable=False, server_default=""),
        sa.Column("body_html", sa.Text, nullable=False, server_default=""),
        sa.Column("approve", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_table(
        "sygnavo_mails",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("org_ref", sa.Integer, nullable=True),
        sa.Column("kind", sa.String(30), nullable=False, server_default=""),
        sa.Column("to_email", sa.String(500), nullable=False, server_default=""),
        sa.Column("subject", sa.String(300), nullable=False, server_default=""),
        sa.Column("body", sa.Text, nullable=False, server_default=""),
        sa.Column("body_html", sa.Text, nullable=False, server_default=""),
        sa.Column("invoice_ref", sa.Integer, nullable=True),
        sa.Column("status", sa.String(15), nullable=False, server_default="czeka"),
        sa.Column("error", sa.Text, nullable=False, server_default=""),
        sa.Column("approved_by", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_sygnavo_mails_org_ref", "sygnavo_mails", ["org_ref"])
    op.create_index("ix_sygnavo_mails_status", "sygnavo_mails", ["status"])


def downgrade() -> None:
    op.drop_index("ix_sygnavo_mails_status", "sygnavo_mails")
    op.drop_index("ix_sygnavo_mails_org_ref", "sygnavo_mails")
    op.drop_table("sygnavo_mails")
    op.drop_table("sygnavo_templates")
