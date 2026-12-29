from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import NullPool

from alembic import command


def test_migrations_round_trip() -> None:
    config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
    # Для SQLite в памяти все шаги выполняем через одно соединение.
    with create_engine("sqlite://", poolclass=NullPool).begin() as connection:
        config.attributes["connection"] = connection
        assert not inspect(connection).get_table_names()

        command.upgrade(config, "head")
        command.check(config)

        command.downgrade(config, "base")
        assert inspect(connection).get_table_names() == ["alembic_version"]

        command.upgrade(config, "head")
        command.check(config)
