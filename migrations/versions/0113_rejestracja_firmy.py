"""Samodzielna rejestracja nowej firmy: zgloszenia (signups), licznik limitow (rate_hits) i okres probny
organizacji. Tylko dodawanie; migracja odwracalna.

Revision ID: 0113
Revises: 0112 (platnosci online) albo 0111, jesli 0112 nie jest jeszcze w tej galezi
"""
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0113"
# Galaz z platnosciami (0112) i ta powstawaly rownolegle: idziemy po 0112, gdy jest w kodzie.
down_revision = "0112" if any(Path(__file__).parent.glob("0112_*.py")) else "0111"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("organisations") as b:
        b.add_column(sa.Column("trial_ends_at", sa.DateTime, nullable=True))
        b.add_column(sa.Column("chosen_plan", sa.String(30), nullable=False, server_default=""))
        b.add_column(sa.Column("billing_period", sa.String(10), nullable=False, server_default=""))
        b.add_column(sa.Column("terms_accepted_at", sa.DateTime, nullable=True))
        b.add_column(sa.Column("terms_version", sa.String(40), nullable=False, server_default=""))
        b.add_column(sa.Column("terms_accepted_by", sa.String(200), nullable=False, server_default=""))
        b.add_column(sa.Column("trial_reminded", sa.String(20), nullable=False, server_default=""))
    op.create_table(
        "signups",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.String(200), nullable=False),
        sa.Column("nonce", sa.String(64), nullable=False, unique=True),
        sa.Column("data_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("password_hash", sa.String(200), nullable=False),
        sa.Column("mail_pending", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("confirmed_at", sa.DateTime, nullable=True),
        sa.Column("organisation_id", sa.Integer, sa.ForeignKey("organisations.id"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("ix_signups_email", "signups", ["email"])
    op.create_table(
        "rate_hits",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_rate_hits_key_at", "rate_hits", ["key", "at"])


def downgrade() -> None:
    op.drop_index("ix_rate_hits_key_at", "rate_hits")
    op.drop_table("rate_hits")
    op.drop_index("ix_signups_email", "signups")
    op.drop_table("signups")
    with op.batch_alter_table("organisations") as b:
        for col in ("trial_reminded", "terms_accepted_by", "terms_version", "terms_accepted_at", "billing_period", "chosen_plan", "trial_ends_at"):
            b.drop_column(col)
