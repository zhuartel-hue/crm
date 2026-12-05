"""Pracownicy (wlasciciel 2026-12-05): zmiana dat nieobecnosci. Pracownik prosi o zmiane dat zaakceptowanego
urlopu (pola change_* przy wniosku czekaja na decyzje szefa), szef i pracownik zmieniaja daty wniosku, ktory czeka.
Kazda zmiana dat zostaje w historii absence_changes. Cofniecie usuwa tabele i kolumny.

Revision ID: 0146
Revises: 0145
"""
import sqlalchemy as sa
from alembic import op

revision = "0146"
down_revision = "0145"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("absences", sa.Column("change_from", sa.Date(), nullable=True))
    op.add_column("absences", sa.Column("change_to", sa.Date(), nullable=True))
    op.add_column("absences", sa.Column("change_note", sa.Text(), nullable=False, server_default=""))
    op.create_table(
        "absence_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_absence_changes_company"),
                  nullable=False),
        sa.Column("absence_id", sa.Integer(),
                  sa.ForeignKey("absences.id", ondelete="CASCADE", name="fk_absence_changes_absence"), nullable=False),
        sa.Column("old_from", sa.Date(), nullable=False),
        sa.Column("old_to", sa.Date(), nullable=False),
        sa.Column("new_from", sa.Date(), nullable=False),
        sa.Column("new_to", sa.Date(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="done"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_absence_changes_company_id", "absence_changes", ["company_id"])
    op.create_index("ix_absence_changes_absence_id", "absence_changes", ["absence_id"])


def downgrade() -> None:
    op.drop_table("absence_changes")
    with op.batch_alter_table("absences") as b:
        b.drop_column("change_note")
        b.drop_column("change_to")
        b.drop_column("change_from")
