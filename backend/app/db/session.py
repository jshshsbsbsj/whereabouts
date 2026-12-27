"""Engine/session factory, SQLite pragmas, and schema migrations.

SQLite is configured for a single local user with one inference
worker thread writing while the API reads:

- ``journal_mode=WAL`` so readers never block the writer,
- ``busy_timeout=5000`` so brief lock contention retries instead
  of erroring,
- ``foreign_keys=ON`` so cascade deletes actually happen,
- ``synchronous=NORMAL`` (safe with WAL, much faster than FULL).

Migrations are an ordered in-code list. Version 1 creates the full
schema; version 2 additively upgrades a v1 database in place (places,
video/semantic columns, scene embeddings — guarded ``ALTER TABLE``
steps, no data rewritten); future versions append
``(version, name, callable)`` steps, and ``init_db`` applies any step
newer than the ``schema_version`` recorded in ``schema_meta``. On a
fresh database the v1 step's ``create_all`` already builds the current
(v2) schema from the models, so the v2 step then runs as a guarded
no-op — every step is idempotent.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Union

from sqlalchemy import Engine, create_engine, event, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.logging import get_logger, log_event
from app.core.paths import DataPaths
from app.db.models import Base, SchemaMeta

import logging

logger = get_logger(__name__)

SCHEMA_VERSION = 2
_SCHEMA_VERSION_KEY = "schema_version"

DataSource = Union[DataPaths, Path, str]

# Process-wide defaults, set by init_db(); session_scope() uses these
# when called without an explicit factory (the common API path).
_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _resolve_paths(source: DataSource | None) -> DataPaths:
    if source is None:
        from app.core.config import get_settings

        return DataPaths(get_settings().data_dir)
    if isinstance(source, DataPaths):
        return source
    return DataPaths(Path(source))


def make_engine(source: DataSource | None = None) -> Engine:
    """Create a SQLite engine for ``source`` (data dir or DataPaths).

    Pass ``":memory:"`` for an ephemeral in-memory database (tests).
    """
    if isinstance(source, str) and source == ":memory:":
        url = "sqlite:///:memory:"
    else:
        paths = _resolve_paths(source)
        paths.root.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{paths.db_path}"

    engine = create_engine(
        url,
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA synchronous=NORMAL")
        finally:
            cursor.close()

    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("database not initialized; call init_db() first")
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        raise RuntimeError("database not initialized; call init_db() first")
    return _session_factory


@contextmanager
def session_scope(
    factory: sessionmaker[Session] | Engine | None = None,
) -> Iterator[Session]:
    """Transactional session scope: commit on success, rollback on error.

    With no argument it uses the factory installed by :func:`init_db`;
    an explicit ``sessionmaker`` or ``Engine`` may be passed (tests,
    the processing coordinator).
    """
    if factory is None:
        session_factory = get_session_factory()
    elif isinstance(factory, Engine):
        session_factory = make_session_factory(factory)
    else:
        session_factory = factory

    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# -- migrations ---------------------------------------------------------

MigrationFn = Callable[[Engine], None]


def _migrate_v1(engine: Engine) -> None:
    """Schema v1: create all tables (idempotent for existing DBs)."""
    Base.metadata.create_all(engine)




# -- schema v2 (additive) ------------------------------------------------
#
# Column DDL for ALTER TABLE ... ADD COLUMN. Defaults satisfy the
# CHECK constraints for pre-existing rows, and the place_id foreign key
# defaults to NULL, which is what SQLite requires when adding a
# REFERENCES column to a populated table.
_V2_ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "scenes": {
        "media_type": (
            "VARCHAR(16) NOT NULL DEFAULT 'image' "
            "CHECK (media_type IN ('image','video'))"
        ),
        "place_id": "VARCHAR(36) REFERENCES places(id) ON DELETE SET NULL",
        "duration_ms": "INTEGER",
        "video_relpath": "VARCHAR(512)",
        "frame_count": "INTEGER NOT NULL DEFAULT 0",
    },
    "detections": {
        "frame_timestamp_ms": "INTEGER",
        "embedding": "BLOB",
        "source": (
            "VARCHAR(16) NOT NULL DEFAULT 'detector' "
            "CHECK (source IN ('detector','open_vocab'))"
        ),
    },
}

_V2_INDEXES: tuple[tuple[str, str, str], ...] = (
    ("ix_scenes_place_id", "scenes", "place_id"),
    ("ix_scenes_media_type", "scenes", "media_type"),
    ("ix_detections_frame_timestamp_ms", "detections", "frame_timestamp_ms"),
)


def _migrate_v2(engine: Engine) -> None:
    """Schema v2: places + video/semantic columns, additive only.

    Upgrades an existing v1 database in place: creates the new
    ``places``/``scene_embeddings`` tables, adds any missing columns
    to ``scenes``/``detections`` (each guarded by a column-existence
    check, so re-running is a no-op), and creates the v2 indexes.
    Existing rows keep their data; new columns take their defaults
    (``media_type='image'``, ``source='detector'``, ``frame_count=0``,
    everything else NULL).
    """
    # New tables first: scenes.place_id references places(id).
    for table_name in ("places", "scene_embeddings"):
        Base.metadata.tables[table_name].create(engine, checkfirst=True)

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as connection:
        for table_name, columns in _V2_ADDED_COLUMNS.items():
            if table_name not in existing_tables:
                # Fresh/partial DB: create_all (v1 step / init_db's
                # final pass) builds the table with v2 columns.
                continue
            present = {col["name"] for col in inspector.get_columns(table_name)}
            for column_name, ddl in columns.items():
                if column_name not in present:
                    connection.execute(
                        text(
                            f"ALTER TABLE {table_name} "
                            f"ADD COLUMN {column_name} {ddl}"
                        )
                    )
        for index_name, table_name, column_name in _V2_INDEXES:
            if table_name in existing_tables:
                connection.execute(
                    text(
                        f"CREATE INDEX IF NOT EXISTS {index_name} "
                        f"ON {table_name} ({column_name})"
                    )
                )


#: Ordered migration steps: (version, name, apply). Append-only.
MIGRATIONS: list[tuple[int, str, MigrationFn]] = [
    (1, "initial_schema", _migrate_v1),
    (2, "places_video_semantic", _migrate_v2),
]


def _read_schema_version(engine: Engine) -> int:
    # schema_meta may not exist yet on a brand-new database file.
    Base.metadata.tables["schema_meta"].create(engine, checkfirst=True)
    factory = make_session_factory(engine)
    with factory() as session:
        row = session.scalar(select(SchemaMeta).where(SchemaMeta.key == _SCHEMA_VERSION_KEY))
        if row is None:
            return 0
        try:
            return int(row.value)
        except ValueError:
            return 0


def _write_schema_version(engine: Engine, version: int) -> None:
    factory = make_session_factory(engine)
    with factory() as session:
        row = session.get(SchemaMeta, _SCHEMA_VERSION_KEY)
        if row is None:
            session.add(SchemaMeta(key=_SCHEMA_VERSION_KEY, value=str(version)))
        else:
            row.value = str(version)
        session.commit()


def init_db(source: DataSource | None = None, engine: Engine | None = None) -> Engine:
    """Ensure directories, create/upgrade the schema, install globals.

    Returns the engine. Safe to call on every startup: already-applied
    migrations are skipped based on the recorded schema version.
    """
    global _engine, _session_factory

    if engine is None:
        paths = _resolve_paths(source)
        paths.ensure()
        engine = make_engine(paths)
    else:
        # Caller supplied an engine (e.g. in-memory tests); still make
        # sure the data layout exists when a source was given.
        if source is not None and source != ":memory:":
            _resolve_paths(source).ensure()

    current = _read_schema_version(engine)
    if current > SCHEMA_VERSION:
        raise RuntimeError(
            f"database schema version {current} is newer than this app "
            f"supports ({SCHEMA_VERSION}); refusing to open it"
        )

    for version, name, apply_migration in MIGRATIONS:
        if version > current:
            apply_migration(engine)
            _write_schema_version(engine, version)
            log_event(logger, logging.INFO, "migration_applied", version=version, name=name)
            current = version

    # Belt and braces: create any table added without a version bump
    # during development; harmless once migrations are disciplined.
    Base.metadata.create_all(engine)

    _engine = engine
    _session_factory = make_session_factory(engine)
    log_event(logger, logging.INFO, "database_ready", schema_version=current)
    return engine
