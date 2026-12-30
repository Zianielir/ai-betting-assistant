import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import PlayerPrediction, RequestLog
from app.ml.inference import MODEL_VERSION
from app.services.stats import get_stats

MATCH = {"season": "2024-25", "fixture_id": 53}


def test_info_health_and_version(client: TestClient) -> None:
    info = client.get("/info")
    assert info.status_code == 200
    assert info.json()["available_seasons"] == ["2024-25"]
    assert info.json()["model_version"] == MODEL_VERSION
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database_ready": True, "model_ready": True}
    model = client.get("/models").json()[0]
    assert model["version"] == MODEL_VERSION
    assert len(model["features"]) == 17
    assert model["training_season"] == "2023-24"
    assert model["validation"]["hit_at_11"] == pytest.approx(6845 / 8360)


def test_swagger_and_security(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    flows = schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]["flows"]
    assert flows["password"]["tokenUrl"] == "auth/login"
    paths = schema["paths"]
    assert paths["/history"]["delete"]["security"] == [{"OAuth2PasswordBearer": []}]
    assert set(paths["/history"]["delete"]["responses"]) == {"200", "401", "403"}
    assert {} in paths["/forward"]["post"]["security"]
    assert set(paths["/forward"]["post"]["responses"]) == {"200", "401", "404", "422"}
    for path, method in (
        ("/forward", "post"),
        ("/history", "get"),
        ("/fixtures", "get"),
        ("/auth/register", "post"),
        ("/auth/login", "post"),
    ):
        error = paths[path][method]["responses"]["422"]["content"]["application/json"]
        assert error["schema"]["$ref"] == "#/components/schemas/ValidationResponse"


def test_fixtures(client: TestClient) -> None:
    assert client.get("/fixtures").json()["total"] == 380
    page = client.get("/fixtures", params={"team": "west ham", "limit": 4, "offset": 3}).json()
    assert page["total"] == 38
    assert len(page["items"]) == 4
    for match in page["items"]:
        assert "West Ham" in (match["home_team"], match["away_team"])
    assert client.get("/fixtures?limit=0").status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"season": "2024/25", "fixture_id": 53},
        {**MATCH, "fixture_id": 0},
        {**MATCH, "fixture_id": True},
        {**MATCH, "starts": 1},
    ],
)
def test_invalid_match(client: TestClient, payload: dict[str, object]) -> None:
    response = client.post("/forward", json=payload)
    assert response.status_code == 422
    assert set(response.json()["detail"][0]) == {"loc", "msg", "type"}


def test_unknown_match_and_invalid_bearer(client: TestClient) -> None:
    assert client.post("/forward", json={**MATCH, "fixture_id": 900}).status_code == 404
    assert client.post("/forward", json={**MATCH, "season": "2025-26"}).status_code == 404
    response = client.post("/forward", json=MATCH, headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401


def test_forward_personal_history_and_deletion(
    client: TestClient,
    user_headers: dict[str, str],
    admin_headers: dict[str, str],
    session_factory: sessionmaker[Session],
) -> None:
    anon = client.post("/forward", json=MATCH)
    assert anon.status_code == 200
    assert client.get("/history").status_code == 401
    assert client.get("/history", headers=user_headers).json()["total"] == 0

    response = client.post("/forward", json=MATCH, headers=user_headers)
    assert response.status_code == 200
    result = response.json()
    assert result["prediction_id"] != anon.json()["prediction_id"]
    assert result["kickoff_utc"] == "2024-09-28T14:00:00Z"
    assert result["prediction_time_utc"] == "2024-09-27T14:00:00Z"
    assert [team["team_name"] for team in result["teams"]] == ["Brentford", "West Ham"]
    for team in result["teams"]:
        starters = [p for p in team["players"] if p["predicted_starter"]]
        assert len(starters) == 11
        assert sum(p["position"] == "GK" for p in starters) == 1
        assert all(0 <= p["start_probability"] <= 1 for p in team["players"])

    assert client.get("/history", headers=user_headers).json()["items"] == [result]
    page = client.get("/history?limit=1&offset=1", headers=admin_headers).json()
    assert page["total"] == 2
    assert page["items"] == [anon.json()]
    assert client.delete("/history", headers=user_headers).status_code == 403
    assert client.delete("/history", headers=admin_headers).json() == {"deleted": 2}
    assert client.get("/history", headers=admin_headers).json()["total"] == 0
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(PlayerPrediction)) == 0
    assert client.get("/stats").json()["successful_predictions"] == 2


def test_request_stats(client: TestClient) -> None:
    assert client.get("/stats").json() == {
        "total_requests": 0,
        "successful_predictions": 0,
        "errors": 0,
        "latency_ms": None,
    }
    client.get("/docs")
    client.get("/openapi.json")
    client.post("/forward", json=MATCH)
    client.post("/forward", json={})
    client.get("/history")
    stats = client.get("/stats").json()
    assert stats["total_requests"] == 4
    assert stats["successful_predictions"] == 1
    assert stats["errors"] == 2
    latency = stats["latency_ms"]
    assert 0 < latency["p50"] <= latency["p90"] <= latency["p95"] <= latency["p99"]


def test_quantiles(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        for duration in (10, 20, 30, 40, 50):
            session.add(
                RequestLog(path="/info", method="GET", status_code=200, duration_ms=duration)
            )
        stats = get_stats(session)
    assert stats.latency_ms is not None
    assert stats.latency_ms.model_dump() == pytest.approx(
        {"mean": 30, "p50": 30, "p90": 46, "p95": 48, "p99": 49.6}
    )


def test_unavailable_database(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    def unavailable(*args: object, **kwargs: object) -> None:
        raise SQLAlchemyError("database unavailable")

    monkeypatch.setattr(Session, "scalar", unavailable)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "model_ready": True,
        "database_ready": False,
    }
