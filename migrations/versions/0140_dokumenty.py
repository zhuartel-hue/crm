"""Modul Dokumenty (wlasciciel 2026-12-05, wariant 3: w cenie od planu Firma, dodatek 19 zl w nizszych planach):
foldery i pliki firmy. Dwie nowe tabele; cofniecie je usuwa.

Revision ID: 0140
Revises: 0139
"""
import sqlalchemy as sa
from alembic import op

revision = "0140"
down_revision = "0139"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "doc_folders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_doc_folders_company"),
                  nullable=False),
        sa.Column("parent_id", sa.Integer(),
                  sa.ForeignKey("doc_folders.id", ondelete="CASCADE", name="fk_doc_folders_parent"), nullable=True),
        sa.Column("name", sa.String(120), nullable=False, server_default=""),
        sa.Column("created_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_doc_folders_company_id", "doc_folders", ["company_id"])
    op.create_index("ix_doc_folders_parent_id", "doc_folders", ["parent_id"])
    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", name="fk_documents_company"),
                  nullable=False),
        sa.Column("folder_id", sa.Integer(),
                  sa.ForeignKey("doc_folders.id", ondelete="SET NULL", name="fk_documents_folder"), nullable=True),
        sa.Column("contractor_id", sa.Integer(),
                  sa.ForeignKey("contractors.id", ondelete="SET NULL", name="fk_documents_contractor"), nullable=True),
        sa.Column("recurring_id", sa.Integer(),
                  sa.ForeignKey("recurring_invoices.id", ondelete="SET NULL", name="fk_documents_recurring"),
                  nullable=True),
        sa.Column("title", sa.String(200), nullable=False, server_default=""),
        sa.Column("filename", sa.String(200), nullable=False, server_default=""),
        sa.Column("content_type", sa.String(100), nullable=False, server_default="application/octet-stream"),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("data", sa.LargeBinary(), nullable=True),
        sa.Column("storage_key", sa.String(120), nullable=False, server_default=""),
        sa.Column("added_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_by", sa.String(100), nullable=False, server_default=""),
    )
    for col in ("company_id", "folder_id", "contractor_id", "recurring_id", "deleted_at"):
        op.create_index(f"ix_documents_{col}", "documents", [col])


def downgrade() -> None:
    op.drop_table("documents")
    op.drop_table("doc_folders")
