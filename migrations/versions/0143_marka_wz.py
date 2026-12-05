"""Marka (logo) na WZ (wlasciciel 2026-12-05: "na wz tez powinna byc mozliwosc wyboru marki").
Tylko nowa, pusta kolumna deliveries.brand_id (NULL = jak dotad, WZ bez logo); cofniecie usuwa kolumne.

Revision ID: 0143
Revises: 0142
"""
import sqlalchemy as sa
from alembic import op

revision = "0143"
down_revision = "0142"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("deliveries") as b:
        b.add_column(sa.Column("brand_id", sa.Integer, nullable=True))
        b.create_foreign_key("fk_deliveries_brand", "company_brands", ["brand_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("deliveries") as b:
        b.drop_constraint("fk_deliveries_brand", type_="foreignkey")
        b.drop_column("brand_id")
