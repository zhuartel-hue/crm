"""Modul Pracownicy (wlasciciel 2026-12-04 18:43, etap 1): kartoteka pracownika, wymiar urlopu na rok, wnioski
i nieobecnosci z zalacznikami, ewidencja czasu pracy z historia poprawek, prosby o poprawke, zamkniete miesiace.
Tylko nowe tabele; cofniecie usuwa je w odwrotnej kolejnosci.

UWAGA przy laczeniu paczek: jesli inna galaz zajmie 0138, przenumeruj te migracje i ustaw down_revision.

Revision ID: 0138
Revises: 0137
"""
import sqlalchemy as sa
from alembic import op

revision = "0138"
down_revision = "0137"
branch_labels = None
depends_on = None


def _co(name):
    return sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name=name), nullable=False)


def _emp(name):
    return sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE", name=name),
                     nullable=False)


def upgrade() -> None:
    op.create_table(
        "employees",
        sa.Column("id", sa.Integer(), primary_key=True),
        _co("fk_employees_company"),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_employees_user"),
                  nullable=True),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(200), nullable=False, server_default=""),
        sa.Column("phone", sa.String(40), nullable=False, server_default=""),
        sa.Column("address", sa.Text(), nullable=False, server_default=""),
        sa.Column("position", sa.String(120), nullable=False, server_default=""),
        sa.Column("contract_kind", sa.String(20), nullable=False, server_default="praca"),
        sa.Column("contract_from", sa.Date(), nullable=True),
        sa.Column("contract_to", sa.Date(), nullable=True),
        sa.Column("fte", sa.Numeric(4, 2), nullable=False, server_default="1.00"),
        sa.Column("daily_minutes", sa.Integer(), nullable=False, server_default="480"),
        sa.Column("prior_months", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("no_hours", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_employees_company_id", "employees", ["company_id"])
    op.create_index("ix_employees_user_id", "employees", ["user_id"])
    op.create_table(
        "employee_leave_years",
        sa.Column("id", sa.Integer(), primary_key=True),
        _co("fk_leave_years_company"),
        _emp("fk_leave_years_employee"),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("carryover", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("auto", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("employee_id", "year", name="uq_employee_leave_year"),
    )
    op.create_index("ix_employee_leave_years_company_id", "employee_leave_years", ["company_id"])
    op.create_index("ix_employee_leave_years_employee_id", "employee_leave_years", ["employee_id"])
    op.create_table(
        "absences",
        sa.Column("id", sa.Integer(), primary_key=True),
        _co("fk_absences_company"),
        _emp("fk_absences_employee"),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("hours", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False, server_default=""),
        sa.Column("answer", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("decided_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_absences_company_id", "absences", ["company_id"])
    op.create_index("ix_absences_employee_id", "absences", ["employee_id"])
    op.create_index("ix_absences_company_from", "absences", ["company_id", "date_from"])
    op.create_table(
        "absence_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        _co("fk_absence_files_company"),
        sa.Column("absence_id", sa.Integer(), sa.ForeignKey("absences.id", ondelete="CASCADE",
                                                            name="fk_absence_files_absence"), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=True),
        sa.Column("storage_key", sa.String(120), nullable=False, server_default=""),
        sa.Column("added_by", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_absence_files_company_id", "absence_files", ["company_id"])
    op.create_index("ix_absence_files_absence_id", "absence_files", ["absence_id"])
    op.create_table(
        "time_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        _co("fk_time_entries_company"),
        _emp("fk_time_entries_employee"),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("start_at", sa.DateTime(), nullable=False),
        sa.Column("end_at", sa.DateTime(), nullable=True),
        sa.Column("break_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note", sa.String(300), nullable=False, server_default=""),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("created_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_time_entries_company_id", "time_entries", ["company_id"])
    op.create_index("ix_time_entries_employee_id", "time_entries", ["employee_id"])
    op.create_index("ix_time_entries_employee_day", "time_entries", ["employee_id", "day"])
    op.create_table(
        "time_entry_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        _co("fk_time_changes_company"),
        sa.Column("entry_id", sa.Integer(), sa.ForeignKey("time_entries.id", ondelete="CASCADE",
                                                          name="fk_time_changes_entry"), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("by", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("before", sa.Text(), nullable=False),
        sa.Column("after", sa.Text(), nullable=False),
    )
    op.create_index("ix_time_entry_changes_company_id", "time_entry_changes", ["company_id"])
    op.create_index("ix_time_entry_changes_entry_id", "time_entry_changes", ["entry_id"])
    op.create_table(
        "time_corrections",
        sa.Column("id", sa.Integer(), primary_key=True),
        _co("fk_time_corrections_company"),
        _emp("fk_time_corrections_employee"),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("done_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("done_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_time_corrections_company_id", "time_corrections", ["company_id"])
    op.create_index("ix_time_corrections_employee_id", "time_corrections", ["employee_id"])
    op.create_table(
        "work_months",
        sa.Column("id", sa.Integer(), primary_key=True),
        _co("fk_work_months_company"),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("closed_by", sa.String(100), nullable=False, server_default=""),
        sa.UniqueConstraint("company_id", "year", "month", name="uq_work_month"),
    )
    op.create_index("ix_work_months_company_id", "work_months", ["company_id"])


def downgrade() -> None:
    for t in ("work_months", "time_corrections", "time_entry_changes", "time_entries", "absence_files", "absences",
              "employee_leave_years", "employees"):
        op.drop_table(t)
