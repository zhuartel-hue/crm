"""SMS przypomnienie o wizycie (INTEGRACJA SMS, wlasciciel 2026-12-04): SMS pamieta wizyte, o ktorej przypomina,
zeby nie wyslac drugi raz. Tylko nowa kolumna (pusta); cofniecie usuwa kolumne.

Revision ID: 0138
Revises: 0137
"""
import sqlalchemy as sa
from alembic import op

revision = "0138"
down_revision = "0137"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sms_messages") as b:
        b.add_column(sa.Column("appointment_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_sms_messages_appointment", "appointments", ["appointment_id"], ["id"],
                             ondelete="SET NULL")
        b.create_index("ix_sms_messages_appointment_id", ["appointment_id"])


def downgrade() -> None:
    with op.batch_alter_table("sms_messages") as b:
        b.drop_index("ix_sms_messages_appointment_id")
        b.drop_constraint("fk_sms_messages_appointment", type_="foreignkey")
        b.drop_column("appointment_id")
