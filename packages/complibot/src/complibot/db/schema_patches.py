"""Idempotent DDL for local create_all DBs that predate newer columns.

Postgres demo/deploy uses Alembic. These patches remain for older local files
and create_all paths that may miss additive columns between restarts.
"""

from sqlalchemy import text
from sqlalchemy.engine import Connection


def _sqlite_has_column(sync_conn: Connection, table: str, column: str) -> bool:
    rows = sync_conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return any(row[1] == column for row in rows)


def _sqlite_table_exists(sync_conn: Connection, table: str) -> bool:
    row = sync_conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
        {"name": table},
    ).fetchone()
    return row is not None


def apply_schema_patches(sync_conn: Connection) -> None:
    dialect = sync_conn.dialect.name
    if dialect == "postgresql":
        sync_conn.execute(
            text("ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255)")
        )
        sync_conn.execute(
            text(
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS mode VARCHAR(20) "
                "DEFAULT 'contract'"
            )
        )
        sync_conn.execute(
            text("ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_url VARCHAR(2000)")
        )
        sync_conn.execute(
            text(
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS doc_kind VARCHAR(20) "
                "DEFAULT 'contract'"
            )
        )
        sync_conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS site_scans (
                    id VARCHAR(32) PRIMARY KEY,
                    tenant_id VARCHAR(32) NOT NULL,
                    project_id VARCHAR(32) NOT NULL REFERENCES projects(id),
                    review_id VARCHAR(32),
                    seed_url VARCHAR(2000) NOT NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'queued',
                    pages_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                    score INTEGER,
                    score_breakdown JSONB,
                    error_code VARCHAR(80),
                    error_message VARCHAR(500),
                    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        sync_conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_site_scans_tenant_id ON site_scans (tenant_id)")
        )
        sync_conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_site_scans_project_id ON site_scans (project_id)"
            )
        )
        sync_conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_site_scans_review_id ON site_scans (review_id)")
        )
        return

    if dialect == "sqlite":
        if _sqlite_table_exists(sync_conn, "users") and not _sqlite_has_column(
            sync_conn, "users", "password_hash"
        ):
            sync_conn.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)"))
        if _sqlite_table_exists(sync_conn, "projects") and not _sqlite_has_column(
            sync_conn, "projects", "mode"
        ):
            sync_conn.execute(
                text("ALTER TABLE projects ADD COLUMN mode VARCHAR(20) DEFAULT 'contract'")
            )
        if _sqlite_table_exists(sync_conn, "documents"):
            if not _sqlite_has_column(sync_conn, "documents", "source_url"):
                sync_conn.execute(
                    text("ALTER TABLE documents ADD COLUMN source_url VARCHAR(2000)")
                )
            if not _sqlite_has_column(sync_conn, "documents", "doc_kind"):
                sync_conn.execute(
                    text(
                        "ALTER TABLE documents ADD COLUMN doc_kind VARCHAR(20) "
                        "DEFAULT 'contract'"
                    )
                )
        if not _sqlite_table_exists(sync_conn, "site_scans"):
            sync_conn.execute(
                text(
                    """
                    CREATE TABLE site_scans (
                        id VARCHAR(32) PRIMARY KEY,
                        tenant_id VARCHAR(32) NOT NULL,
                        project_id VARCHAR(32) NOT NULL REFERENCES projects(id),
                        review_id VARCHAR(32),
                        seed_url VARCHAR(2000) NOT NULL,
                        status VARCHAR(20) NOT NULL DEFAULT 'queued',
                        pages_json JSON NOT NULL DEFAULT '[]',
                        score INTEGER,
                        score_breakdown JSON,
                        error_code VARCHAR(80),
                        error_message VARCHAR(500),
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
            )
            sync_conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_site_scans_tenant_id ON site_scans (tenant_id)")
            )
            sync_conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_site_scans_project_id "
                    "ON site_scans (project_id)"
                )
            )
            sync_conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_site_scans_review_id "
                    "ON site_scans (review_id)"
                )
            )
