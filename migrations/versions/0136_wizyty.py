"""Modul Wizyty i grafik (gabinety, salony): osoby i gabinety z grafiku, wizyty, uslugi na wizycie, czas uslugi.

Wlasciciel 2026-12-04: pierwszy modul dla salonow kosmetycznych i gabinetow. Modul jest wlaczany recznie
w Panelu Sygnavo (Margot i ARI go nie widza). Tylko nowe tabele i jedna kolumna z wartoscia domyslna.

UWAGA przy laczeniu paczek: 0135 jest zajete na innej galezi (odczyt kosztow AI); jesli 0135 trafi do paczki
przed ta migracja, ustaw down_revision = "0135".

Revision ID: 0136
Revises: 0134
"""
import sqlalchemy as sa
from alembic import op

revision = "0136"
down_revision = "0134"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("products") as b:
        b.add_column(sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "resources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_resources_company"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("color", sa.String(9), nullable=False),
        sa.Column("hours", sa.Text(), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_resources_company_id", "resources", ["company_id"])
    op.create_table(
        "appointments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_appointments_company"), nullable=False),
        sa.Column("contractor_id", sa.Integer(), sa.ForeignKey("contractors.id", ondelete="SET NULL",
                                                               name="fk_appointments_contractor"), nullable=True),
        sa.Column("staff_id", sa.Integer(), sa.ForeignKey("resources.id", ondelete="SET NULL",
                                                          name="fk_appointments_staff"), nullable=True),
        sa.Column("room_id", sa.Integer(), sa.ForeignKey("resources.id", ondelete="SET NULL",
                                                         name="fk_appointments_room"), nullable=True),
        sa.Column("start_at", sa.DateTime(), nullable=False),
        sa.Column("end_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("invoices.id", ondelete="SET NULL",
                                                            name="fk_appointments_invoice"), nullable=True),
        sa.Column("created_by", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_appointments_company_id", "appointments", ["company_id"])
    op.create_index("ix_appointments_company_start", "appointments", ["company_id", "start_at"])
    op.create_index("ix_appointments_contractor_id", "appointments", ["contractor_id"])
    op.create_index("ix_appointments_staff_id", "appointments", ["staff_id"])
    op.create_index("ix_appointments_room_id", "appointments", ["room_id"])
    op.create_table(
        "appointment_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("appointment_id", sa.Integer(), sa.ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("price_gross", sa.Numeric(14, 2), nullable=True),
        sa.Column("vat_rate", sa.String(3), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
    )
    op.create_index("ix_appointment_items_appointment_id", "appointment_items", ["appointment_id"])


def downgrade() -> None:
    op.drop_table("appointment_items")
    op.drop_table("appointments")
    op.drop_table("resources")
    with op.batch_alter_table("products") as b:
        b.drop_column("duration_minutes")
