import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry, StaticPool


def _enable_foreign_keys(connection: sqlite3.Connection, _: ConnectionPoolEntry) -> None:
    # SQLite по умолчанию не применяет внешние ключи, в том числе ON DELETE CASCADE.
    connection.execute("PRAGMA foreign_keys=ON")


def make_session_factory(url: str) -> sessionmaker[Session]:
    parsed = make_url(url)
    sqlite = parsed.get_backend_name() == "sqlite"
    if sqlite and parsed.database in (None, "", ":memory:"):
        # TestClient и обработчики запросов должны работать с одной in-memory БД.
        engine = create_engine(
            parsed, connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    else:
        engine = create_engine(parsed, pool_pre_ping=True)
    if sqlite:
        event.listen(engine, "connect", _enable_foreign_keys)
    return sessionmaker(bind=engine, expire_on_commit=False)
