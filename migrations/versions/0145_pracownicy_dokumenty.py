"""Modul Pracownicy (wlasciciel 2026-12-05): dokumenty pracownika z data waznosci (CV, badania, BHP, uprawnienia)
oraz potwierdzenie godzin z zamknietego miesiaca przez pracownika (telefon, podpis palcem); system czasu pracy
pracownika (kolumna z wartoscia domyslna). Cofniecie usuwa tabele i kolumne.

Revision ID: 0145
Revises: 0144
"""
import sqlalchemy as sa
from alembic import op

revision = "0145"
down_revision = "0144"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("work_system", sa.String(20), nullable=False, server_default="podstawowy"))
    op.create_table(
        "employee_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_employee_documents_company"),
                  nullable=False),
        sa.Column("employee_id", sa.Integer(),
                  sa.ForeignKey("employees.id", ondelete="CASCADE", name="fk_employee_documents_employee"),
                  nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("title", sa.String(200), nullable=False, server_default=""),
        sa.Column("issued_on", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("filename", sa.String(200), nullable=False, server_default=""),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("data", sa.LargeBinary(), nullable=True),
        sa.Column("storage_key", sa.String(120), nullable=False, server_default=""),
        sa.Column("added_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_employee_documents_company_id", "employee_documents", ["company_id"])
    op.create_index("ix_employee_documents_employee_id", "employee_documents", ["employee_id"])
    op.create_table(
        "month_confirmations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_month_confirmations_company"),
                  nullable=False),
        sa.Column("employee_id", sa.Integer(),
                  sa.ForeignKey("employees.id", ondelete="CASCADE", name="fk_month_confirmations_employee"),
                  nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("worked", sa.Integer(), nullable=False),
        sa.Column("norm", sa.Integer(), nullable=False),
        sa.Column("signature", sa.LargeBinary(), nullable=True),
        sa.Column("ip", sa.String(64), nullable=False, server_default=""),
        sa.Column("device", sa.String(300), nullable=False, server_default=""),
        sa.Column("by_login", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_month_confirmations_company_id", "month_confirmations", ["company_id"])
    op.create_index("ix_month_confirmations_employee_id", "month_confirmations", ["employee_id"])


def downgrade() -> None:
    op.drop_column("employees", "work_system")
    op.drop_table("month_confirmations")
    op.drop_table("employee_documents")
