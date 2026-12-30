from typing import Literal

from pydantic import BaseModel, Field


class ServiceInfo(BaseModel):
    name: str
    description: str
    model: str
    model_version: str
    available_seasons: list[str]


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    database_ready: bool
    model_ready: bool


class ValidationMetrics(BaseModel):
    season: str
    brier_score: float
    hit_at_11: float
    correct_starters: int
    total_starters: int


class ModelInfo(BaseModel):
    version: str
    algorithm: str
    training_season: str
    features: list[str]
    regularization_c: float
    validation: ValidationMetrics


class Latency(BaseModel):
    mean: float
    p50: float
    p90: float
    p95: float
    p99: float


class StatsResponse(BaseModel):
    total_requests: int
    successful_predictions: int
    errors: int
    latency_ms: Latency | None = Field(
        description="Время обработки в мс. До первого запроса данных нет."
    )
