"""Recepcja → Wiadomosci (wlasciciel 2026-12-05): automatyczne wiadomosci do klientek (przypomnienie przed wizyta,
podziekowanie po wizycie, potwierdzenie umowienia), e-mail albo SMS, z trescia i zasadami ustawianymi przez salon.

Tylko nowe tabele (zasady + dziennik wyslanych, jedna wiadomosc na zasade i wizyte); cofniecie je usuwa.

Revision ID: 0141
Revises: 0140
"""
import sqlalchemy as sa
from alembic import op

revision = "0141"
down_revision = "0140"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "appointment_message_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_appt_msg_rules_company"),
                  nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("channel", sa.String(5), nullable=False),
        sa.Column("trigger", sa.String(10), nullable=False),
        sa.Column("hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("staff_id", sa.Integer(), sa.ForeignKey("resources.id", ondelete="SET NULL",
                                                          name="fk_appt_msg_rules_staff"), nullable=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL",
                                                            name="fk_appt_msg_rules_product"), nullable=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("mail_accounts.id", ondelete="SET NULL",
                                                            name="fk_appt_msg_rules_account"), nullable=True),
        sa.Column("subject", sa.String(200), nullable=False, server_default=""),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("active_since", sa.DateTime(), nullable=True),
        sa.Column("since_appointment_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_appointment_message_rules_company_id", "appointment_message_rules", ["company_id"])
    op.create_table(
        "appointment_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_appt_messages_company"),
                  nullable=False),
        sa.Column("rule_id", sa.Integer(), sa.ForeignKey("appointment_message_rules.id", ondelete="CASCADE",
                                                         name="fk_appt_messages_rule"), nullable=False),
        sa.Column("appointment_id", sa.Integer(), sa.ForeignKey("appointments.id", ondelete="CASCADE",
                                                                name="fk_appt_messages_appointment"), nullable=False),
        sa.Column("channel", sa.String(5), nullable=False),
        sa.Column("recipient", sa.String(200), nullable=False, server_default=""),
        sa.Column("status", sa.String(10), nullable=False, server_default="sent"),
        sa.Column("error", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("rule_id", "appointment_id", name="uq_appt_messages_rule_appt"),
    )
    op.create_index("ix_appointment_messages_company_id", "appointment_messages", ["company_id"])
    op.create_index("ix_appointment_messages_rule_id", "appointment_messages", ["rule_id"])
    op.create_index("ix_appointment_messages_appointment_id", "appointment_messages", ["appointment_id"])


def downgrade() -> None:
    op.drop_index("ix_appointment_messages_appointment_id", "appointment_messages")
    op.drop_index("ix_appointment_messages_rule_id", "appointment_messages")
    op.drop_index("ix_appointment_messages_company_id", "appointment_messages")
    op.drop_table("appointment_messages")
    op.drop_index("ix_appointment_message_rules_company_id", "appointment_message_rules")
    op.drop_table("appointment_message_rules")
