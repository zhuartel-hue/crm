"""Opis WZ/PZ (deliveries.title): kolumna "Opis" na listach WZ/PZ, jak tytul oferty (wlasciciel 2026-12-02).

Uzupelnienie dla dokumentow z Firmao: import zapisal w uwagach "nazwa\\nopis" z Firmao, wiec pierwsza
niepusta linia uwag to nazwa WZ z Firmao (np. "2026.10.26 Szafy RACK"). Uwagi zostaja bez zmian (PDF ten sam).
Dokumenty wystawione w Sygnavo nie sa ruszane.

Revision ID: 0130
Revises: 0129
"""
import sqlalchemy as sa
from alembic import op

revision = "0130"
down_revision = "0129"
branch_labels = None
depends_on = None


def first_line(notes: str | None) -> str:
    for line in (notes or "").splitlines():
        if line.strip():
            return line.strip()[:300]
    return ""


def upgrade() -> None:
    op.add_column("deliveries", sa.Column("title", sa.String(300), nullable=False, server_default=""))
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, notes FROM deliveries WHERE source_ref LIKE 'firmao:%' "
                                "AND notes IS NOT NULL AND notes <> ''")).all()
    upd = sa.text("UPDATE deliveries SET title = :t WHERE id = :i")
    for i, notes in rows:
        t = first_line(notes)
        if t:
            conn.execute(upd, {"t": t, "i": i})


def downgrade() -> None:
    op.drop_column("deliveries", "title")
