from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.sql import text

from .config import get_settings


class Base(DeclarativeBase):
    pass


def _enable_sqlite_foreign_keys(target_engine: Engine) -> None:
    if target_engine.dialect.name != "sqlite":
        return

    @event.listens_for(target_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def make_engine():
    settings = get_settings()
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    target_engine = create_engine(
        f"sqlite:///{settings.db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    _enable_sqlite_foreign_keys(target_engine)
    return target_engine


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def init_db() -> None:
    from .models import tables  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _apply_sqlite_migrations(engine)


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def _apply_sqlite_migrations(target_engine: Engine) -> None:
    if target_engine.dialect.name != "sqlite":
        return
    migrations: dict[str, dict[str, str]] = {
        "collection_runs": {
            "mode": "VARCHAR(20) DEFAULT 'fixture'",
            "region_code": "VARCHAR(20)",
            "region_name": "VARCHAR(200)",
            "request_json": "TEXT",
        },
        "collection_run_steps": {
            "saved_count": "INTEGER DEFAULT 0",
            "error_code": "VARCHAR(120)",
            "error_message": "TEXT",
            "completeness": "VARCHAR(20)",
        },
        "business_sources": {
            "collection_run_id": "INTEGER",
        },
        "business_keyword_matches": {
            "collection_run_id": "INTEGER",
        },
        "business_region_mappings": {
            "collection_run_id": "INTEGER",
        },
        "population_snapshots": {
            "population_structure_source_json": "TEXT",
            "exact_age_source_json": "TEXT",
        },
        "population_by_dong": {
            "population_structure_source_json": "TEXT",
            "exact_age_source_json": "TEXT",
        },
    }
    with target_engine.begin() as connection:
        for table_name, columns in migrations.items():
            existing = {
                row[1]
                for row in connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            if not existing:
                continue
            for column_name, definition in columns.items():
                if column_name not in existing:
                    connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"))
        connection.execute(
            text(
                """
                INSERT OR IGNORE INTO collection_run_businesses (
                    collection_run_id,
                    business_id,
                    source_role,
                    source_record_id,
                    matched_in_run,
                    deduplication_status,
                    created_at
                )
                SELECT
                    businesses.run_id,
                    businesses.id,
                    'legacy_backfill',
                    (
                        SELECT business_sources.source_record_id
                        FROM business_sources
                        WHERE business_sources.business_id = businesses.id
                        ORDER BY business_sources.id
                        LIMIT 1
                    ),
                    'true',
                    'existing_row',
                    COALESCE(businesses.created_at, CURRENT_TIMESTAMP)
                FROM businesses
                WHERE businesses.run_id IS NOT NULL
                """
            )
        )
        for table_name in (
            "business_sources",
            "business_keyword_matches",
            "business_region_mappings",
        ):
            existing = {
                row[1]
                for row in connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            if "collection_run_id" in existing:
                connection.execute(
                    text(
                        f"""
                        UPDATE {table_name}
                        SET collection_run_id = (
                            SELECT businesses.run_id
                            FROM businesses
                            WHERE businesses.id = {table_name}.business_id
                        )
                        WHERE collection_run_id IS NULL
                        """
                    )
                )
        connection.execute(
            text(
                """
                INSERT OR REPLACE INTO application_settings (key, value_json, updated_at)
                VALUES ('database_schema_version', '"2026-06-14-exact-age-national-snapshot"', CURRENT_TIMESTAMP)
                """
            )
        )
