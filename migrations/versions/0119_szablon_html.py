"""Szablon maila z grafika: email_templates.body_html (edytor Grafika / HTML). Tylko dodanie kolumny; odwracalna.

Pusty = szablon tekstowy jak dotad (body).

Revision ID: 0119
Revises: 0118
"""

import sqlalchemy as sa
from alembic import op

revision = "0119"
down_revision = "0118"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("email_templates") as b:
        b.add_column(sa.Column("body_html", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("email_templates") as b:
        b.drop_column("body_html")
