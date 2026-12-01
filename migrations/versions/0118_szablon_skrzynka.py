"""Szablon maila przypisany do skrzynki (email_templates.account_id). Tylko dodanie kolumny; odwracalna.

NULL = szablon dla wszystkich skrzynek firmy (jak dotad).

Revision ID: 0118
Revises: 0117
"""

import sqlalchemy as sa
from alembic import op

revision = "0118"
down_revision = "0117"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("email_templates") as b:
        b.add_column(sa.Column("account_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_email_templates_account", "mail_accounts", ["account_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("email_templates") as b:
        b.drop_constraint("fk_email_templates_account", type_="foreignkey")
        b.drop_column("account_id")
