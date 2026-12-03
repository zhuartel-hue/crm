"""Znacznik "mail mial zalacznik w Firmao" dla maili z historii Firmao (wlasciciel 2026-12-03: mail "CV" bez zalacznika).

Firmao przez API podaje tylko, ze mail mial zalacznik (attachment=true), bez plikow. Widok maila mowi wtedy wprost,
ze zalacznik zostal w Firmao, zamiast nic nie pokazywac. Uzupelnia go ponowny import (app.firmao_mails, idempotentny).

Revision ID: 0134
Revises: 0133
"""
import sqlalchemy as sa
from alembic import op

revision = "0134"
down_revision = "0133"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mail_messages") as b:
        b.add_column(sa.Column("firmao_attachment", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("mail_messages") as b:
        b.drop_column("firmao_attachment")
