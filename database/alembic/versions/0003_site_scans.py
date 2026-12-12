"""Add project mode, document source fields, and site_scans.

Revision ID: 0003_site_scans
Revises: 0002_report_signoff
Create Date: 2026-04-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_site_scans"
down_revision: str | None = "0002_report_signoff"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("mode", sa.String(20), nullable=False, server_default="contract"),
    )
    op.add_column("documents", sa.Column("source_url", sa.String(2000), nullable=True))
    op.add_column(
        "documents",
        sa.Column("doc_kind", sa.String(20), nullable=False, server_default="contract"),
    )
    op.create_table(
        "site_scans",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("tenant_id", sa.String(32), nullable=False, index=True),
        sa.Column("project_id", sa.String(32), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("review_id", sa.String(32), nullable=True),
        sa.Column("seed_url", sa.String(2000), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("pages_json", JSON, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("score_breakdown", JSON, nullable=True),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("error_message", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index("ix_site_scans_project_id", "site_scans", ["project_id"])
    op.create_index("ix_site_scans_review_id", "site_scans", ["review_id"])


def downgrade() -> None:
    op.drop_index("ix_site_scans_review_id", table_name="site_scans")
    op.drop_index("ix_site_scans_project_id", table_name="site_scans")
    op.drop_table("site_scans")
    op.drop_column("documents", "doc_kind")
    op.drop_column("documents", "source_url")
    op.drop_column("projects", "mode")
