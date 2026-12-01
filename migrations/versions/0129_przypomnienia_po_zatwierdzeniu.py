"""Przypomnienia o koncu okresu probnego (3 dni i 1 dzien) czekaja na zatwierdzenie operatora (decyzja
wlasciciela 2026-12-01). Domyslny wzor ma to w kodzie; tu tylko wzory juz zapisane w bazie. Bez zmian schematu.

Revision ID: 0129
Revises: 0128
"""
from alembic import op

revision = "0129"
down_revision = "0128"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE sygnavo_templates SET approve = true WHERE key IN ('przyp3', 'przyp1')")


def downgrade() -> None:
    pass  # dane: poprzedniego ustawienia nie da sie odtworzyc, a schemat sie nie zmienil
