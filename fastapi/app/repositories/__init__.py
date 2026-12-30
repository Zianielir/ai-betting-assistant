"""Операции с пользователями, прогнозами и журналом HTTP-запросов."""

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Prediction, RequestLog, User


def get_user(session: Session, username: str) -> User | None:
    return session.scalar(select(User).where(User.username == username))


def save_user(session: Session, user: User) -> User:
    session.add(user)
    session.commit()
    return user


def save_prediction(session: Session, prediction: Prediction) -> Prediction:
    session.add(prediction)
    session.commit()
    return prediction


def list_predictions(
    session: Session, *, user_id: int | None, limit: int, offset: int
) -> tuple[int, list[Prediction]]:
    """При user_id=None возвращаем общую историю для администратора."""
    records = select(Prediction)
    count = select(func.count()).select_from(Prediction)
    if user_id is not None:
        records = records.where(Prediction.user_id == user_id)
        count = count.where(Prediction.user_id == user_id)
    page = (
        records.options(selectinload(Prediction.players))
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return session.execute(count).scalar_one(), list(session.scalars(page))


def clear_history(session: Session) -> int:
    """Удаляем прогнозы вместе с игроками, сохраняя журнал вызовов."""
    deleted = session.connection().execute(delete(Prediction)).rowcount
    session.commit()
    # Массовое удаление с каскадом в БД обходит объекты, уже загруженные в сессию.
    session.expire_all()
    return deleted


def log_request(session: Session, record: RequestLog) -> None:
    session.add(record)
    session.commit()


def get_request_metrics(session: Session) -> list[tuple[str, int, float]]:
    query = select(RequestLog.path, RequestLog.status_code, RequestLog.duration_ms)
    return [(path, status, duration) for path, status, duration in session.execute(query)]
