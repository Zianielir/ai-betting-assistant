import logging

import numpy as np
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import RequestLog
from app.repositories import get_request_metrics, log_request
from app.schemas.service import Latency, StatsResponse

logger = logging.getLogger(__name__)


def record_request(factory: sessionmaker[Session], record: RequestLog) -> None:
    try:
        with factory() as session:
            log_request(session, record)
    except SQLAlchemyError:
        # При недоступной БД сохраняем исходный HTTP-статус, в том числе 503 /health.
        logger.warning("Не удалось записать статистику запроса")


def get_stats(session: Session) -> StatsResponse:
    rows = get_request_metrics(session)
    latency = None
    if rows:
        times = [duration for _, _, duration in rows]
        p50, p90, p95, p99 = np.quantile(times, [0.50, 0.90, 0.95, 0.99])
        latency = Latency(mean=float(np.mean(times)), p50=p50, p90=p90, p95=p95, p99=p99)
    return StatsResponse(
        total_requests=len(rows),
        successful_predictions=sum(
            path == "/forward" and 200 <= status < 300 for path, status, _ in rows
        ),
        errors=sum(status >= 400 for _, status, _ in rows),
        latency_ms=latency,
    )
