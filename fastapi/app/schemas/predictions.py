from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.ml.inference import Position

Season = Annotated[str, Field(pattern=r"^\d{4}-\d{2}$", examples=["2024-25"])]


class FixtureKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    season: Season = Field(description="Сезон АПЛ")
    fixture_id: int = Field(
        gt=0, strict=True, description="Номер матча FPL внутри сезона", examples=[53]
    )


class FixtureResponse(FixtureKey):
    model_config = ConfigDict(from_attributes=True)

    kickoff_utc: datetime
    home_team: str
    away_team: str


class PlayerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    player_code: int
    player_name: str
    position: Position
    start_probability: float = Field(ge=0, le=1, description="Вероятность старта игрока")
    predicted_starter: bool = Field(description="Игрок выбран в стартовый состав")


class TeamResponse(BaseModel):
    team_name: str
    players: list[PlayerResponse]


class PredictionResponse(FixtureResponse):
    prediction_id: int
    model_version: str
    created_at: datetime
    prediction_time_utc: datetime = Field(description="Срез данных за 24 часа до начала игры")
    teams: tuple[TeamResponse, TeamResponse] = Field(description="Сначала хозяева, затем гости")


class DeletedResponse(BaseModel):
    deleted: int = Field(ge=0, description="Количество удалённых прогнозов")
