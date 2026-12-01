"""Kilka kont bankowych firmy: jedno domyslne, wybor konta na dokumencie.

Nowa tabela company_bank_accounts (pierwszy wiersz kazdej firmy = dotychczasowe konto z Ustawien, domyslne).
Faktury i oferty dostaja kopie numeru konta i nazwy banku z chwili wystawienia (bank_account, bank_name;
"" = konto domyslne firmy, jak dotad). Wystawione faktury i istniejace oferty dostaja teraz numer, ktory juz
na nich byl (konto firmy), wiec po zmianie konta domyslnego nie zmienia sie ani PDF, ani KSeF.
Umowa cykliczna: bank_account_id (NULL = konto domyslne). Kolumny companies.bank_account/bank_name zostaja
(lustro konta domyslnego). Tylko dodawanie; migracja odwracalna.

Revision ID: 0128
Revises: 0127
"""
import sqlalchemy as sa
from alembic import op

revision = "0128"
down_revision = "0127"
branch_labels = None
depends_on = None

DOCS = ("invoices", "offers")


def upgrade() -> None:
    op.create_table(
        "company_bank_accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("label", sa.String(100), nullable=False, server_default=""),
        sa.Column("bank_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("account", sa.String(40), nullable=False, server_default=""),
        sa.Column("is_default", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("ix_company_bank_accounts_company_id", "company_bank_accounts", ["company_id"])
    for table in DOCS:
        with op.batch_alter_table(table) as b:
            b.add_column(sa.Column("bank_account", sa.String(40), nullable=False, server_default=""))
            b.add_column(sa.Column("bank_name", sa.String(100), nullable=False, server_default=""))
    with op.batch_alter_table("recurring_invoices") as b:
        b.add_column(sa.Column("bank_account_id", sa.Integer, nullable=True))
        b.create_foreign_key("fk_recurring_invoices_bank_account", "company_bank_accounts", ["bank_account_id"],
                             ["id"], ondelete="SET NULL")
    conn = op.get_bind()
    conn.execute(sa.text(
        "INSERT INTO company_bank_accounts (company_id, label, bank_name, account, is_default, position) "
        "SELECT id, '', COALESCE(bank_name, ''), bank_account, :t, 0 FROM companies "
        "WHERE COALESCE(TRIM(bank_account), '') <> ''"), {"t": True})
    acc = "(SELECT c.bank_account FROM companies c WHERE c.id = {t}.company_id)"
    name = "(SELECT COALESCE(c.bank_name, '') FROM companies c WHERE c.id = {t}.company_id)"
    conn.execute(sa.text(f"UPDATE invoices SET bank_account = COALESCE({acc.format(t='invoices')}, ''), "
                         f"bank_name = COALESCE({name.format(t='invoices')}, '') WHERE status = 'issued'"))
    conn.execute(sa.text(f"UPDATE offers SET bank_account = COALESCE({acc.format(t='offers')}, ''), "
                         f"bank_name = COALESCE({name.format(t='offers')}, '')"))


def downgrade() -> None:
    with op.batch_alter_table("recurring_invoices") as b:
        b.drop_constraint("fk_recurring_invoices_bank_account", type_="foreignkey")
        b.drop_column("bank_account_id")
    for table in reversed(DOCS):
        with op.batch_alter_table(table) as b:
            b.drop_column("bank_name")
            b.drop_column("bank_account")
    op.drop_index("ix_company_bank_accounts_company_id", "company_bank_accounts")
    op.drop_table("company_bank_accounts")
