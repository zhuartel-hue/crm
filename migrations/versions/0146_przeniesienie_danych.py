"""Przeniesienie danych z innego programu (5.12, iFirma): nowa tabela data_migrations; cofniecie ja usuwa.

Revision ID: 0146
Revises: 0144 (gdy wejdzie 0145 apartamenty: zmienic na 0145)
"""
import sqlalchemy as sa
from alembic import op

revision = "0146"
down_revision = "0144"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_migrations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id", name="fk_data_migrations_company"),
                  nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("login", sa.String(200), nullable=False, server_default=""),
        sa.Column("secret", sa.Text, nullable=False, server_default=""),
        sa.Column("date_from", sa.Date, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
        sa.Column("progress", sa.String(300), nullable=False, server_default=""),
        sa.Column("result", sa.Text, nullable=False, server_default=""),
        sa.Column("error", sa.Text, nullable=False, server_default=""),
        sa.Column("created_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime, nullable=True),
        sa.Column("finished_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_data_migrations_company_id", "data_migrations", ["company_id"])


def downgrade() -> None:
    op.drop_index("ix_data_migrations_company_id", table_name="data_migrations")
    op.drop_table("data_migrations")
