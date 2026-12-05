"""Marka (logo) w zamowieniach (5.12, ten sam wybor co na fakturze, ofercie i WZ).
Tylko nowa, pusta kolumna orders.brand_id (NULL = logo firmy, jak dotad); cofniecie usuwa kolumne.

Revision ID: 0144
Revises: 0143
"""
import sqlalchemy as sa
from alembic import op

revision = "0144"
down_revision = "0143"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as b:
        b.add_column(sa.Column("brand_id", sa.Integer, nullable=True))
        b.create_foreign_key("fk_orders_brand", "company_brands", ["brand_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("orders") as b:
        b.drop_constraint("fk_orders_brand", type_="foreignkey")
        b.drop_column("brand_id")
