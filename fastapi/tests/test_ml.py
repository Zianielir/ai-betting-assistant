from pathlib import Path

import pandas as pd
import pytest

from app.ml.inference import Predictor


def test_notebook_metrics(predictor: Predictor) -> None:
    dataset = Path(__file__).resolve().parents[2] / "ML_data/data/master_clubs.parquet"
    actual = pd.read_parquet(
        dataset,
        columns=["fixture_id", "player_code", "starts"],
        filters=[
            ("category", "=", "league"),
            ("season", "=", "2024-25"),
            ("candidate_24h", "=", True),
        ],
    )
    starts = actual.set_index(["fixture_id", "player_code"]).starts.to_dict()
    assert len(starts) == 22_407
    assert len(predictor.fixtures) == 380

    hits = 0
    squared_error = 0.0
    for match in predictor.fixtures:
        assert match.season == "2024-25"
        players = predictor.predict(match.season, match.fixture_id)
        for team in (match.home_team, match.away_team):
            lineup = [p for p in players if p.team_name == team and p.predicted_starter]
            assert len(lineup) == 11
            assert sum(p.position == "GK" for p in lineup) == 1
        for player in players:
            target = starts.pop((match.fixture_id, player.player_code))
            squared_error += (target - player.start_probability) ** 2
            hits += target * player.predicted_starter
    assert not starts
    assert predictor.metrics.correct_starters == hits == 6_845
    assert predictor.metrics.total_starters == 8_360
    assert predictor.metrics.brier_score == pytest.approx(squared_error / len(actual))
    assert predictor.metrics.brier_score == pytest.approx(0.09770, abs=0.000005)


def test_unknown_match(predictor: Predictor) -> None:
    with pytest.raises(KeyError):
        predictor.predict("2024-25", 9999)


def test_current_result_is_not_a_feature(artifacts_dir: Path, tmp_path: Path) -> None:
    """Изменение протокола матча не должно менять его предматчевые признаки."""
    from app.ml.features import TRAIN, VALID, build_features
    from app.ml.inference import FEATURES

    dataset = Path(__file__).resolve().parents[2] / "ML_data/data/master_clubs.parquet"
    games = pd.read_parquet(
        dataset,
        filters=[("category", "=", "league"), ("season", "in", [TRAIN, VALID])],
    )
    match = games.season.eq(VALID) & games.fixture_id.eq(53)
    games.loc[match, "starts"] = 1 - games.loc[match, "starts"]
    games.loc[match, "minutes"] = 0
    modified = tmp_path / "changed.parquet"
    games.to_parquet(modified, index=False)

    original = pd.read_parquet(artifacts_dir / "fixtures.parquet")
    rebuilt, _ = build_features(modified)
    before = original.loc[original.fixture_id.eq(53)].set_index("player_code")[FEATURES]
    after = rebuilt.loc[rebuilt.season.eq(VALID) & rebuilt.fixture_id.eq(53)]
    assert not before.empty
    pd.testing.assert_frame_equal(before, after.set_index("player_code")[FEATURES])
