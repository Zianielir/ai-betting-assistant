"""Признаки E5 из ML_data/notebooks/02_baseline_models.ipynb."""

from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

TRAIN = "2023-24"
VALID = "2024-25"
SIDE = ["season", "fixture_id", "team_code"]
CLUB = ["season", "team_code"]
RESULT_DELAY = timedelta(hours=3)


def recent_matches(games: pd.DataFrame, rows: pd.DataFrame) -> pd.DataFrame:
    """До пяти прошлых игр нынешнего клуба с момента перехода или возврата."""
    key = [*CLUB, "game_no", "player_code"]
    facts = ["kickoff_utc", "match_date", "starts", "came_on", "in_pl_squad", "minutes"]
    past = games.loc[games.candidate_24h | games.in_pl_squad, key + facts].copy()
    past["played"] = past.starts + past.came_on
    query = rows[key + ["fpl_prediction_time", "move_effective"]].rename_axis("row").reset_index()
    history = []
    for lag in range(1, 6):
        prior = query.assign(game_no=query.game_no - lag).merge(past, on=key, validate="1:1")
        known = prior.kickoff_utc + RESULT_DELAY < prior.fpl_prediction_time
        eligible = prior.move_effective.isna() | prior.match_date.ge(prior.move_effective)
        history.append(prior.loc[known & eligible].assign(lag=lag))
    return pd.concat(history, ignore_index=True)


def relative_rank(rows: pd.DataFrame, field: str) -> pd.Series:
    group = rows.groupby([*SIDE, "position_code"])[field]
    count = group.transform("count")
    rank = (group.rank(method="average") - 1) / (count - 1).where(count > 1)
    return rank.mask(count.eq(1) & rows[field].notna(), 0.5)


def encode_categories(rows: pd.DataFrame, features: pd.DataFrame) -> None:
    """Заменяем категории частотой стартов по уже известным результатам обучения."""
    train = rows.loc[rows.season.eq(TRAIN)]
    targets = train.starts.to_numpy(dtype=int)
    # Строки идут по времени матча. Результат доступен через три часа после начала.
    end = train.kickoff_utc + RESULT_DELAY
    n = end.searchsorted(rows.fpl_prediction_time, side="left")
    first = train.loc[train.fpl_prediction_time.eq(train.fpl_prediction_time.min())]
    initial = 11 * len(first[SIDE].drop_duplicates()) / len(first)
    total = np.r_[0, np.cumsum(targets)]
    prior = np.where(n > 0, total[n] / np.maximum(n, 1), initial)
    # Сглаживание как в ноутбуке, вес общей частоты равен 20 наблюдениям.
    for field in ("position", "previous_role", "fpl_status"):
        values = features[field]
        rates = prior.copy()
        for value in values.iloc[: len(train)].unique():
            idx = np.flatnonzero(values.eq(value).to_numpy(dtype=bool))
            known = idx[idx < len(train)]
            count = np.searchsorted(known, n[idx], side="left")
            starts = np.r_[0, np.cumsum(targets[known])]
            rates[idx] = (starts[count] + 20 * prior[idx]) / (count + 20)
        features[field] = rates


def build_features(dataset: Path) -> tuple[pd.DataFrame, pd.Series]:
    games = pd.read_parquet(
        dataset,
        filters=[("category", "=", "league"), ("season", "in", [TRAIN, VALID])],
    ).sort_values(["kickoff_utc", "team_code", "player_code"])
    calendar = games[[*SIDE, "kickoff_utc"]].drop_duplicates()
    calendar["game_no"] = calendar.groupby(CLUB).cumcount() + 1
    previous = calendar.groupby(CLUB).kickoff_utc.shift()
    calendar["previous_date"] = (
        previous.dt.tz_convert("Europe/London").dt.tz_localize(None).dt.normalize()
    )
    games = games.merge(calendar[[*SIDE, "game_no", "previous_date"]], on=SIDE, validate="m:1")
    rows = games.loc[games.candidate_24h].reset_index(drop=True)
    history = recent_matches(games, rows)
    last = history.loc[history.lag.eq(1)].set_index("row").reindex(rows.index)

    # Итоги текущей игры оставляем отдельно от признаков и метаданных для API.
    metadata = ["season", "fixture_id", "kickoff_utc", "team_name", "player_code", "player_name"]
    features = rows[[*metadata, "position_code", "home"]].copy()
    features["position"] = rows.position_code
    features["first_match"] = rows.game_no.eq(1)
    features["new_spell"] = rows.move_effective.gt(rows.previous_date)
    features["previous_role"] = np.select(
        [
            features.first_match,
            features.new_spell,
            last.starts.eq(1).fillna(False),
            last.came_on.eq(1).fillna(False),
            last.in_pl_squad.fillna(False),
            last.starts.notna(),
        ],
        [
            "Первая игра",
            "После перехода",
            "Основа",
            "Вышел на замену",
            "Остался в запасе",
            "Вне заявки",
        ],
        default="Нет подтверждения",
    )
    competition = rows.groupby([*SIDE, "position_code"]).player_code.transform("size")
    features["position_competitors"] = competition - 1
    features["previous_minutes"] = last.minutes
    features["fpl_status"] = rows.fpl_status.fillna("Нет снимка")
    features["chance_playing"] = rows.fpl_chance_playing / 100
    features["chance_missing"] = rows.fpl_chance_playing.isna()
    recent = history.groupby("row").agg(
        start_rate_5=("starts", "mean"),
        appearance_rate_5=("played", "mean"),
        minutes_avg_5=("minutes", "mean"),
        history_count_5=("starts", "size"),
    )
    features = features.join(recent)
    features["history_count_5"] = features.history_count_5.fillna(0).astype(int)
    features["price_rank"] = relative_rank(rows, "price")
    features["popularity_rank"] = relative_rank(rows, "popularity")
    features["rank_missing"] = rows.price.isna()
    encode_categories(rows, features)
    return features, rows.starts.astype(int)
