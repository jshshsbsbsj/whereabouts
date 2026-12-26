"""Engine/session factory, SQLite pragmas, and schema migrations.

SQLite is configured for a single local user with one inference
worker thread writing while the API reads:

- ``journal_mode=WAL`` so readers never block the writer,
- ``busy_timeout=5000`` so brief lock contention retries instead
  of erroring,
- ``foreign_keys=ON`` so cascade deletes actually happen,
- ``synchronous=NORMAL`` (safe with WAL, much faster than FULL).

Migrations are an ordered in-code list. Version 1 creates the full
schema; future versions append ``(version, name, callable)`` steps
that receive a connection, and ``init_db`` applies any step newer
than the ``schema_version`` recorded in ``schema_meta``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Union

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.logging import get_logger, log_event
from app.core.paths import DataPaths
from app.db.models import Base, SchemaMeta

import logging

logger = get_logger(__name__)

SCHEMA_VERSION = 1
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


#: Ordered migration steps: (version, name, apply). Append-only.
MIGRATIONS: list[tuple[int, str, MigrationFn]] = [
    (1, "initial_schema", _migrate_v1),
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
