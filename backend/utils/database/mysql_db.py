from sqlalchemy import create_engine, text, event
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

import config
from utils.log_util import get_logger


logger = get_logger("mysql_db")


# ========= ORM base class =========
Base = declarative_base()


# ========= Engine and session =========
# Connection layer sets collation_connection=utf8mb4_unicode_ci (matches the columns, tables unchanged)
engine = create_engine(
    config.DATABASE_URL,
    poolclass=QueuePool,
    pool_size=10,
    max_overflow=20,
    pool_recycle=3600,
    pool_pre_ping=True,
    echo=False,
    connect_args={"init_command": "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci"},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Session-level sort buffer (bytes); only allocated when a query needs sorting
SORT_BUFFER_SIZE_BYTES = 8 * 1024 * 1024


@event.listens_for(engine, "connect")
def _set_collation_on_connect(dbapi_conn, _connection_record) -> None:
    """Force collation_connection on every new connection to match the columns (tables unchanged)."""
    try:
        cur = dbapi_conn.cursor()
        cur.execute("SET collation_connection = 'utf8mb4_unicode_ci'")
        cur.close()
    except Exception:
        pass
    # Larger sort buffer: a single polygon (JSON) row of the object table can reach 100KB+;
    #                      the server default of 256KB raises 1038 Out of sort memory and the object list of the whole image returns 500
    try:
        cur = dbapi_conn.cursor()
        cur.execute("SET SESSION sort_buffer_size = %d" % SORT_BUFFER_SIZE_BYTES)
        cur.close()
    except Exception:
        pass



@event.listens_for(SessionLocal, "do_orm_execute")
def _hide_removed_images(execute_state) -> None:
    """ORM queries on Image exclude archived rows (removed_at not null) by default

    When archived images need to be read (restore, archive list), add
    .execution_options(include_removed=True) to the query. Raw SQL (text) is not affected.
    """
    if not execute_state.is_select:
        return
    if execute_state.execution_options.get("include_removed", False):
        return
    from sqlalchemy.orm import with_loader_criteria
    from models.mysql.image import Image

    execute_state.statement = execute_state.statement.options(
        with_loader_criteria(Image, lambda cls: cls.removed_at.is_(None), include_aliases=True)
    )


def ensure_database_exists() -> None:
    """At startup check whether the target database exists and create it if not"""
    root_engine = create_engine(config.DATABASE_ROOT_URL, pool_pre_ping=True)
    with root_engine.connect() as conn:
        sql = (
            f"CREATE DATABASE IF NOT EXISTS `{config.DB_NAME}` "
            f"DEFAULT CHARACTER SET {config.DB_CHARSET} "
            f"DEFAULT COLLATE utf8mb4_unicode_ci;"
        )
        conn.execute(text(sql))
        conn.commit()
    root_engine.dispose()
    logger.info("MySQL database %s is ready", config.DB_NAME)


def init_tables() -> None:
    """Create all missing tables from the ORM models (compatible with concurrent startup of multiple workers)"""
    from sqlalchemy import inspect
    from sqlalchemy.exc import OperationalError

    # Note: all model modules must be imported first so Base.metadata registers them
    from models import mysql as _models  # noqa: F401

    insp = inspect(engine)
    created = 0
    for table in Base.metadata.sorted_tables:
        if insp.has_table(table.name):
            continue
        try:
            table.create(bind=engine, checkfirst=True)
            created += 1
        except OperationalError as exc:
            # Multiple uvicorn workers starting at the same time may create tables concurrently
            errno = None
            orig = getattr(exc, "orig", None)
            if orig is not None and getattr(orig, "args", None):
                errno = orig.args[0]
            if errno == 1050:
                logger.info("Table %s already exists (concurrent startup), skipping", table.name)
                continue
            raise
    if created:
        logger.info("ORM schema sync complete, %d tables created", created)
    else:
        logger.info("ORM schema ready")


def get_db():
    """FastAPI dependency: get a Session per request and close it at the end

    Returns:
        Generator: yield Session
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
