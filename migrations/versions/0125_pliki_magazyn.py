"""Pliki w magazynie (Hetzner Object Storage): storage_key w tabelach z plikami, kolumna data moze byc pusta.

Tylko dodanie kolumn i zdjecie NOT NULL z `data` (plik przeniesiony do magazynu ma data = NULL).
Kolumna `data` zostaje: pliki sprzed przeniesienia i srodowiska bez magazynu dalej trzymaja plik w bazie.
product_photos dostaje `size` (rozmiar zdjecia) do licznika zajetosci; uzupelniane z istniejacych danych.
organisations dostaje pola miejsca na dane (app/quota.py): storage_extra_gb, storage_extra_until, storage_used,
storage_checked_at, storage_alert.

Odwracalna: downgrade usuwa nowe kolumny i przywraca NOT NULL. Przed downgrade trzeba wrocic pliki do bazy
(python -m app.pliki do-bazy), inaczej NOT NULL sie nie uda (i dobrze, bo pliki bylyby tylko w magazynie).

Revision ID: 0125
Revises: 0124
"""

import sqlalchemy as sa
from alembic import op

revision = "0125"
down_revision = "0124"
branch_labels = None
depends_on = None

TABLES = ("mail_attachments", "contract_files", "contractor_files", "purchase_files", "product_photos")
WAS_NOT_NULL = ("contract_files", "contractor_files", "purchase_files", "product_photos")


def upgrade() -> None:
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.add_column(sa.Column("storage_key", sa.String(120), nullable=False, server_default=""))
            if t in WAS_NOT_NULL:
                b.alter_column("data", existing_type=sa.LargeBinary(), nullable=True)
    with op.batch_alter_table("product_photos") as b:
        b.add_column(sa.Column("size", sa.Integer(), nullable=False, server_default="0"))
    op.execute("UPDATE product_photos SET size = length(data) WHERE data IS NOT NULL")
    with op.batch_alter_table("organisations") as b:
        b.add_column(sa.Column("storage_extra_gb", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("storage_extra_until", sa.Date(), nullable=True))
        b.add_column(sa.Column("storage_used", sa.BigInteger(), nullable=False, server_default="0"))
        b.add_column(sa.Column("storage_checked_at", sa.DateTime(), nullable=True))
        b.add_column(sa.Column("storage_alert", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("organisations") as b:
        for c in ("storage_alert", "storage_checked_at", "storage_used", "storage_extra_until", "storage_extra_gb"):
            b.drop_column(c)
    with op.batch_alter_table("product_photos") as b:
        b.drop_column("size")
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.drop_column("storage_key")
            if t in WAS_NOT_NULL:
                b.alter_column("data", existing_type=sa.LargeBinary(), nullable=False)
