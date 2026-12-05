"""Recepcja: urlopy i nieobecnosci osob z grafiku (wlasciciel 2026-12-05: dostepnosc specjalistow widoczna w recepcji).

Tylko nowa tabela; cofniecie ja usuwa. Przerwy w ciagu dnia nie potrzebuja zmian w bazie: godziny dnia w grafiku
mozna wpisac jako kilka zakresow, np. "9:00-13:00, 14:00-17:00".

UWAGA przy laczeniu paczek: jesli inna galaz tez doda 0140, przestaw down_revision na najnowsza migracje paczki.

Revision ID: 0140
Revises: 0139
"""
import sqlalchemy as sa
from alembic import op

revision = "0140"
down_revision = "0139"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "resource_absences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_resource_absences_company"),
                  nullable=False),
        sa.Column("resource_id", sa.Integer(),
                  sa.ForeignKey("resources.id", ondelete="CASCADE", name="fk_resource_absences_resource"), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False, server_default="urlop"),
        sa.Column("note", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_resource_absences_company_id", "resource_absences", ["company_id"])
    op.create_index("ix_resource_absences_resource_id", "resource_absences", ["resource_id"])


def downgrade() -> None:
    op.drop_index("ix_resource_absences_resource_id", "resource_absences")
    op.drop_index("ix_resource_absences_company_id", "resource_absences")
    op.drop_table("resource_absences")
