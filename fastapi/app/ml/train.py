"""Обучение LogReg и подготовка предматчевых данных для сервиса."""

import argparse
from pathlib import Path

import joblib
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.ml.features import TRAIN, VALID, build_features
from app.ml.inference import FEATURES, MODEL_VERSION, Metrics, ModelArtifact, score_players


def train(dataset: Path, output: Path) -> None:
    features, targets = build_features(dataset)
    training = features.season.eq(TRAIN)
    validation = features.loc[features.season.eq(VALID)]

    binary = {"home", "first_match", "new_spell", "chance_missing", "rank_missing"}
    numeric = [field for field in FEATURES if field not in binary]
    normalize = make_pipeline(SimpleImputer(strategy="median"), StandardScaler())
    model = make_pipeline(
        ColumnTransformer([("numeric", normalize, numeric)], remainder="passthrough"),
        LogisticRegression(C=1, max_iter=1000, tol=1e-8),
    )
    model.fit(features.loc[training, FEATURES], targets.loc[training])
    predictions = score_players(model, validation)
    actual = targets.loc[predictions.index]
    metrics = Metrics(
        brier_score=float(brier_score_loss(actual, predictions.start_probability)),
        correct_starters=int(actual[predictions.predicted_starter].sum()),
        total_starters=int(predictions.predicted_starter.sum()),
    )
    print(
        f"{MODEL_VERSION}, {VALID}, Brier = {metrics.brier_score:.5f}, "
        f"Hit@11 = {metrics.correct_starters}/{metrics.total_starters}"
    )

    output.mkdir(parents=True, exist_ok=True)
    artifact = ModelArtifact(version=MODEL_VERSION, model=model, metrics=metrics)
    joblib.dump(artifact, output / "model.joblib")
    validation.to_parquet(output / "fixtures.parquet", index=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=Path("../ML_data/data/master_clubs.parquet")
    )
    parser.add_argument("--output", type=Path, default=Path("artifacts"))
    args = parser.parse_args()
    train(args.dataset, args.output)


if __name__ == "__main__":
    main()
