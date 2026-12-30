"""Прогноз для обеих команд по предматчевым данным за 24 часа до игры."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Self

import joblib
import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline

MODEL_VERSION = "logreg-e5-v1"
FEATURES = [
    "position",
    "home",
    "position_competitors",
    "previous_role",
    "previous_minutes",
    "first_match",
    "new_spell",
    "fpl_status",
    "chance_playing",
    "chance_missing",
    "start_rate_5",
    "minutes_avg_5",
    "appearance_rate_5",
    "history_count_5",
    "price_rank",
    "rank_missing",
    "popularity_rank",
]
type Position = Literal["GK", "DEF", "MID", "FWD"]
POSITIONS: dict[int, Position] = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


@dataclass(frozen=True)
class Metrics:
    brier_score: float
    correct_starters: int
    total_starters: int


@dataclass(frozen=True)
class ModelArtifact:
    version: str
    model: Pipeline
    metrics: Metrics


@dataclass(frozen=True)
class Fixture:
    season: str
    fixture_id: int
    kickoff_utc: datetime
    home_team: str
    away_team: str


@dataclass(frozen=True)
class Player:
    team_name: str
    player_code: int
    player_name: str
    position: Position
    start_probability: float
    predicted_starter: bool


def score_players(model: Pipeline, candidates: pd.DataFrame) -> pd.DataFrame:
    probabilities = model.predict_proba(candidates[FEATURES])[:, 1]
    players = candidates.assign(
        start_probability=probabilities, keeper=candidates.position_code.eq(1)
    ).sort_values(["home", "start_probability", "player_code"], ascending=[False, False, True])
    # При равенстве вероятностей выбираем игрока с меньшим кодом.
    rank = players.groupby(["season", "fixture_id", "home", "keeper"]).cumcount()
    players["predicted_starter"] = rank < np.where(players.keeper, 1, 10)
    return players


class Predictor:
    def __init__(self, artifact: ModelArtifact, candidates: pd.DataFrame) -> None:
        self._model = artifact.model
        self.metrics = artifact.metrics
        self._matches: dict[tuple[str, int], pd.DataFrame] = {}
        self.fixtures: list[Fixture] = []
        for (season, fixture_id), squad in candidates.groupby(["season", "fixture_id"]):
            self._matches[season, fixture_id] = squad
            self.fixtures.append(
                Fixture(
                    season=season,
                    fixture_id=int(fixture_id),
                    kickoff_utc=squad.kickoff_utc.iloc[0].to_pydatetime(),
                    home_team=squad.loc[squad.home, "team_name"].iloc[0],
                    away_team=squad.loc[~squad.home, "team_name"].iloc[0],
                )
            )
        self.fixtures.sort(key=lambda match: match.kickoff_utc)

    @classmethod
    def load(cls, directory: Path) -> Self:
        # Загружаем только локальный артефакт, созданный при сборке сервиса.
        artifact = joblib.load(directory / "model.joblib")
        if not isinstance(artifact, ModelArtifact) or artifact.version != MODEL_VERSION:
            raise ValueError("Несовместимая версия модели. Повторите python -m app.ml.train")
        candidates = pd.read_parquet(directory / "fixtures.parquet")
        return cls(artifact, candidates)

    def predict(self, season: str, fixture_id: int) -> list[Player]:
        squad = self._matches[season, fixture_id]
        players = score_players(self._model, squad)
        return [
            Player(
                team_name=row.team_name,
                player_code=int(row.player_code),
                player_name=row.player_name,
                position=POSITIONS[row.position_code],
                start_probability=float(row.start_probability),
                predicted_starter=bool(row.predicted_starter),
            )
            for row in players.itertuples(index=False)
        ]
