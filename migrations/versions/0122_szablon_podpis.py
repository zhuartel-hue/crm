"""Podpis osoby w szablonie maila: email_templates.footer_id (znacznik {podpis}). Tylko dodanie kolumny; odwracalna.

Podpisy to szablony rodzaju "podpis" tej samej firmy; NULL = szablon bez podpisu osoby.

Revision ID: 0122
Revises: 0121
"""

import sqlalchemy as sa
from alembic import op

revision = "0122"
down_revision = "0121"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("email_templates") as b:
        b.add_column(sa.Column("footer_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_email_templates_footer", "email_templates", ["footer_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("email_templates") as b:
        b.drop_constraint("fk_email_templates_footer", type_="foreignkey")
        b.drop_column("footer_id")
