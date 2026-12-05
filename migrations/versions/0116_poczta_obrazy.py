"""Poczta: maile HTML z grafika. Obrazki osadzone (cid:, np. kod QR) przy zalacznikach i lista nadawcow,
od ktorych firma zawsze pokazuje obrazy z internetu. Tylko dodawanie; migracja odwracalna.

Revision ID: 0116
Revises: 0115
"""

import sqlalchemy as sa
from alembic import op

revision = "0116"
down_revision = "0115"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mail_attachments") as b:
        b.add_column(sa.Column("content_id", sa.String(300), nullable=False, server_default=""))
        b.add_column(sa.Column("inline", sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_table(
        "mail_image_trust",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pattern", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.UniqueConstraint("company_id", "pattern", name="uq_mail_image_trust"),
    )
    op.create_index("ix_mail_image_trust_company_id", "mail_image_trust", ["company_id"])


def downgrade() -> None:
    op.drop_index("ix_mail_image_trust_company_id", table_name="mail_image_trust")
    op.drop_table("mail_image_trust")
    with op.batch_alter_table("mail_attachments") as b:
        b.drop_column("inline")
        b.drop_column("content_id")
