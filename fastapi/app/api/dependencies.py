from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.ml.inference import Predictor


def get_config(request: Request) -> Settings:
    return request.app.state.settings


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_predictor(request: Request) -> Predictor:
    return request.app.state.predictor


Database = Annotated[Session, Depends(get_session, scope="function")]
Model = Annotated[Predictor, Depends(get_predictor)]
