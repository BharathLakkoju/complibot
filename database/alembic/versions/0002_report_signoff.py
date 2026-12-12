"""Add report payload and sign-off columns.

Revision ID: 0002_report_signoff
Revises: 0001_baseline
Create Date: 2026-04-11
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_report_signoff"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.add_column("report_versions", sa.Column("payload", JSON, nullable=True))
    op.add_column("report_versions", sa.Column("signer_id", sa.String(32), nullable=True))
    op.add_column(
        "report_versions",
        sa.Column("attested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "report_versions",
        sa.Column("attestation_statement", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("report_versions", "attestation_statement")
    op.drop_column("report_versions", "attested_at")
    op.drop_column("report_versions", "signer_id")
    op.drop_column("report_versions", "payload")
