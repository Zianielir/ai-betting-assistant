from collections.abc import Iterator
from pathlib import Path
from secrets import token_urlsafe

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.core.config import Settings
from app.db.session import make_session_factory
from app.main import create_app
from app.ml.inference import Predictor
from app.ml.train import train

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def artifacts_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("artifacts")
    train(ROOT.parent / "ML_data/data/master_clubs.parquet", directory)
    return directory


@pytest.fixture(scope="session")
def predictor(artifacts_dir: Path) -> Predictor:
    return Predictor.load(artifacts_dir)


@pytest.fixture
def settings(artifacts_dir: Path) -> Settings:
    return Settings(
        _env_file=None,
        postgres_password=SecretStr(token_urlsafe()),
        jwt_secret=SecretStr(token_urlsafe(32)),
        admin_username="admin",
        admin_password=SecretStr(token_urlsafe(16)),
        artifacts_dir=artifacts_dir,
        access_token_expire_minutes=60,
    )


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    url = f"sqlite:///{tmp_path}/test.db"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    factory = make_session_factory(url)
    try:
        yield factory
    finally:
        factory.kw["bind"].dispose()


@pytest.fixture
def client(
    settings: Settings, session_factory: sessionmaker[Session], predictor: Predictor
) -> Iterator[TestClient]:
    with TestClient(create_app(settings, session_factory, predictor)) as test_client:
        yield test_client


def login(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post("/auth/login", data={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def admin_headers(client: TestClient, settings: Settings) -> dict[str, str]:
    return login(client, settings.admin_username, settings.admin_password.get_secret_value())


@pytest.fixture
def user_headers(client: TestClient) -> dict[str, str]:
    password = token_urlsafe(16)
    response = client.post("/auth/register", json={"username": "analyst", "password": password})
    assert response.status_code == 201
    return login(client, "analyst", password)
