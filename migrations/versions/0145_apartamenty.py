"""Modul Apartamenty (wlasciciel 2026-12-05): apartamenty, sezony cenowe, rezerwacje, sprzatanie i zdjecia ze sprzatania.

Tylko nowe tabele; cofniecie je usuwa.

Revision ID: 0145
Revises: 0144
"""
import sqlalchemy as sa
from alembic import op

revision = "0145"
down_revision = "0144"
branch_labels = None
depends_on = None


def _company(name):
    return sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name=name), nullable=False)


def upgrade() -> None:
    op.create_table(
        "apartments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _company("fk_apartments_company"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("address", sa.String(300), nullable=False, server_default=""),
        sa.Column("max_guests", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("beds", sa.String(120), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("color", sa.String(9), nullable=False, server_default="#2563eb"),
        sa.Column("cwton", sa.String(40), nullable=False, server_default=""),
        sa.Column("checkin_time", sa.String(5), nullable=False, server_default="15:00"),
        sa.Column("checkout_time", sa.String(5), nullable=False, server_default="11:00"),
        sa.Column("access_info", sa.Text(), nullable=False, server_default=""),
        sa.Column("owner_contractor_id", sa.Integer(), sa.ForeignKey("contractors.id", ondelete="SET NULL",
                                                                     name="fk_apartments_owner"), nullable=True),
        sa.Column("base_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("weekend_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("min_nights", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("cleaning_fee", sa.Numeric(14, 2), nullable=True),
        sa.Column("included_guests", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("extra_guest_fee", sa.Numeric(14, 2), nullable=True),
        sa.Column("long_stay_nights", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("long_stay_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("local_fee", sa.Numeric(14, 2), nullable=True),
        sa.Column("vat_rate", sa.String(5), nullable=False, server_default="8"),
        sa.Column("cleaner_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL",
                                                                 name="fk_apartments_cleaner"), nullable=True),
        sa.Column("checklist", sa.Text(), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_apartments_company_id", "apartments", ["company_id"])
    op.create_index("ix_apartments_owner_contractor_id", "apartments", ["owner_contractor_id"])
    op.create_index("ix_apartments_cleaner_user_id", "apartments", ["cleaner_user_id"])

    op.create_table(
        "apartment_seasons",
        sa.Column("id", sa.Integer(), primary_key=True),
        _company("fk_apartment_seasons_company"),
        sa.Column("apartment_id", sa.Integer(), sa.ForeignKey("apartments.id", ondelete="CASCADE",
                                                              name="fk_apartment_seasons_apartment"), nullable=True),
        sa.Column("name", sa.String(120), nullable=False, server_default=""),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("price", sa.Numeric(14, 2), nullable=False),
        sa.Column("min_nights", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_apartment_seasons_company_id", "apartment_seasons", ["company_id"])
    op.create_index("ix_apartment_seasons_apartment_id", "apartment_seasons", ["apartment_id"])

    op.create_table(
        "reservations",
        sa.Column("id", sa.Integer(), primary_key=True),
        _company("fk_reservations_company"),
        sa.Column("apartment_id", sa.Integer(), sa.ForeignKey("apartments.id", ondelete="CASCADE",
                                                              name="fk_reservations_apartment"), nullable=False),
        sa.Column("contractor_id", sa.Integer(), sa.ForeignKey("contractors.id", ondelete="SET NULL",
                                                               name="fk_reservations_contractor"), nullable=True),
        sa.Column("guests", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("source", sa.String(12), nullable=False, server_default="telefon"),
        sa.Column("price_total", sa.Numeric(14, 2), nullable=True),
        sa.Column("deposit", sa.Numeric(14, 2), nullable=True),
        sa.Column("paid", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("security_deposit", sa.Numeric(14, 2), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("proforma_id", sa.Integer(), sa.ForeignKey("invoices.id", ondelete="SET NULL",
                                                             name="fk_reservations_proforma"), nullable=True),
        sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("invoices.id", ondelete="SET NULL",
                                                            name="fk_reservations_invoice"), nullable=True),
        sa.Column("created_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_reservations_company_id", "reservations", ["company_id"])
    op.create_index("ix_reservations_apartment_id", "reservations", ["apartment_id"])
    op.create_index("ix_reservations_contractor_id", "reservations", ["contractor_id"])
    op.create_index("ix_reservations_company_dates", "reservations", ["company_id", "date_from", "date_to"])

    op.create_table(
        "cleaning_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        _company("fk_cleaning_tasks_company"),
        sa.Column("apartment_id", sa.Integer(), sa.ForeignKey("apartments.id", ondelete="CASCADE",
                                                              name="fk_cleaning_tasks_apartment"), nullable=False),
        sa.Column("reservation_id", sa.Integer(), sa.ForeignKey("reservations.id", ondelete="SET NULL",
                                                                name="fk_cleaning_tasks_reservation"), nullable=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("assignee_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL",
                                                                  name="fk_cleaning_tasks_assignee"), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="todo"),
        sa.Column("checked_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("problem", sa.Text(), nullable=False, server_default=""),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("done_at", sa.DateTime(), nullable=True),
        sa.Column("done_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("checked_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("reservation_id", name="uq_cleaning_tasks_reservation"),
    )
    op.create_index("ix_cleaning_tasks_company_id", "cleaning_tasks", ["company_id"])
    op.create_index("ix_cleaning_tasks_apartment_id", "cleaning_tasks", ["apartment_id"])
    op.create_index("ix_cleaning_tasks_assignee_user_id", "cleaning_tasks", ["assignee_user_id"])
    op.create_index("ix_cleaning_tasks_company_day", "cleaning_tasks", ["company_id", "day"])

    op.create_table(
        "cleaning_photos",
        sa.Column("id", sa.Integer(), primary_key=True),
        _company("fk_cleaning_photos_company"),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("cleaning_tasks.id", ondelete="CASCADE",
                                                         name="fk_cleaning_photos_task"), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False, server_default=""),
        sa.Column("content_type", sa.String(100), nullable=False, server_default="application/octet-stream"),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("data", sa.LargeBinary(), nullable=True),
        sa.Column("storage_key", sa.String(120), nullable=False, server_default=""),
        sa.Column("added_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_cleaning_photos_company_id", "cleaning_photos", ["company_id"])
    op.create_index("ix_cleaning_photos_task_id", "cleaning_photos", ["task_id"])


def downgrade() -> None:
    for t, idx in (("cleaning_photos", ("task_id", "company_id")),
                   ("cleaning_tasks", ("company_day", "assignee_user_id", "apartment_id", "company_id")),
                   ("reservations", ("company_dates", "contractor_id", "apartment_id", "company_id")),
                   ("apartment_seasons", ("apartment_id", "company_id")),
                   ("apartments", ("cleaner_user_id", "owner_contractor_id", "company_id"))):
        for i in idx:
            op.drop_index(f"ix_{t}_{i}", t)
        op.drop_table(t)
