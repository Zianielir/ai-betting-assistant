from datetime import timedelta

from sqlalchemy.orm import Session

from app import repositories
from app.db.models import PlayerPrediction, Prediction
from app.ml.inference import MODEL_VERSION, Predictor
from app.schemas.common import Page
from app.schemas.predictions import (
    FixtureKey,
    FixtureResponse,
    PlayerResponse,
    PredictionResponse,
    TeamResponse,
)


def list_fixtures(
    predictor: Predictor, season: str | None, team: str | None, limit: int, offset: int
) -> Page[FixtureResponse]:
    name = team.strip().casefold() if team else ""
    matches = [
        match
        for match in predictor.fixtures
        if (season is None or match.season == season)
        and (name in match.home_team.casefold() or name in match.away_team.casefold())
    ]
    return Page(
        total=len(matches),
        limit=limit,
        offset=offset,
        items=[FixtureResponse.model_validate(m) for m in matches[offset : offset + limit]],
    )


def as_response(record: Prediction) -> PredictionResponse:
    def team(name: str) -> TeamResponse:
        return TeamResponse(
            team_name=name,
            players=[
                PlayerResponse.model_validate(player)
                for player in record.players
                if player.team_name == name
            ],
        )

    return PredictionResponse(
        prediction_id=record.id,
        model_version=record.model_version,
        created_at=record.created_at,
        season=record.season,
        fixture_id=record.fixture_id,
        kickoff_utc=record.kickoff_utc,
        prediction_time_utc=record.kickoff_utc - timedelta(hours=24),
        home_team=record.home_team,
        away_team=record.away_team,
        teams=(team(record.home_team), team(record.away_team)),
    )


def predict_and_save(
    session: Session, predictor: Predictor, key: FixtureKey, user_id: int | None
) -> PredictionResponse | None:
    match = next(
        (
            m
            for m in predictor.fixtures
            if m.season == key.season and m.fixture_id == key.fixture_id
        ),
        None,
    )
    if match is None:
        return None

    players = predictor.predict(key.season, key.fixture_id)
    prediction = Prediction(
        user_id=user_id,
        season=match.season,
        fixture_id=match.fixture_id,
        model_version=MODEL_VERSION,
        kickoff_utc=match.kickoff_utc,
        home_team=match.home_team,
        away_team=match.away_team,
        players=[
            PlayerPrediction(
                team_name=player.team_name,
                player_code=player.player_code,
                player_name=player.player_name,
                position=player.position,
                start_probability=player.start_probability,
                predicted_starter=player.predicted_starter,
            )
            for player in players
        ],
    )
    return as_response(repositories.save_prediction(session, prediction))


def get_history(
    session: Session, user_id: int | None, limit: int, offset: int
) -> Page[PredictionResponse]:
    total, predictions = repositories.list_predictions(
        session, user_id=user_id, limit=limit, offset=offset
    )
    return Page(
        total=total,
        limit=limit,
        offset=offset,
        items=[as_response(record) for record in predictions],
    )
