"""Status doreczenia wyslanych maili (zwroty od serwerow) i wejscia klientow na strone platnosci.

Wlasciciel 2026-12-02: przy wyslanym mailu po prawej "doreczony / odrzucony" oraz "klient otworzyl link".
Maile wyslane od 1.12.2026 (start pracy w Sygnavo) dostaja status od razu: od tego dnia w zadnej skrzynce nie
ma zwrotu od serwera poczty (sprawdzone 2.12), wiec dla nich "brak zwrotu" jest prawda. Starszych nie oceniamy.

Revision ID: 0132
Revises: 0131
"""
import sqlalchemy as sa
from alembic import op

revision = "0132"
down_revision = "0131"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mail_messages") as b:
        b.add_column(sa.Column("dsn_track", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("dsn_state", sa.String(10), nullable=False, server_default=""))
        b.add_column(sa.Column("dsn_reason", sa.String(300), nullable=False, server_default=""))
        b.add_column(sa.Column("dsn_detail", sa.Text(), nullable=False, server_default=""))
        b.add_column(sa.Column("dsn_at", sa.DateTime(), nullable=True))
        b.add_column(sa.Column("dsn_mail_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("dsn_for_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_mail_dsn_mail", "mail_messages", ["dsn_mail_id"], ["id"], ondelete="SET NULL")
        b.create_foreign_key("fk_mail_dsn_for", "mail_messages", ["dsn_for_id"], ["id"], ondelete="SET NULL")
    op.create_table(
        "pay_link_visits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("link_id", sa.Integer(), sa.ForeignKey("pay_links.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("device", sa.String(10), nullable=False, server_default=""),
    )
    op.create_index("ix_pay_link_visits_company_id", "pay_link_visits", ["company_id"])
    op.create_index("ix_pay_visit_link_at", "pay_link_visits", ["link_id", "at"])
    op.execute("UPDATE mail_messages SET dsn_track = true WHERE direction = 'out' AND folder <> 'firmao' "
               "AND date >= '2026-12-01 00:00:00'")


def downgrade() -> None:
    op.drop_index("ix_pay_visit_link_at", table_name="pay_link_visits")
    op.drop_index("ix_pay_link_visits_company_id", table_name="pay_link_visits")
    op.drop_table("pay_link_visits")
    with op.batch_alter_table("mail_messages") as b:
        b.drop_constraint("fk_mail_dsn_for", type_="foreignkey")
        b.drop_constraint("fk_mail_dsn_mail", type_="foreignkey")
        for c in ("dsn_for_id", "dsn_mail_id", "dsn_at", "dsn_detail", "dsn_reason", "dsn_state", "dsn_track"):
            b.drop_column(c)
