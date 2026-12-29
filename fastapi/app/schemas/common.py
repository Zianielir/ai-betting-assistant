from pydantic import BaseModel


class ErrorResponse(BaseModel):
    detail: str


class ValidationIssue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class ValidationResponse(BaseModel):
    detail: list[ValidationIssue]


VALIDATION_ERROR = {"model": ValidationResponse, "description": "Ошибка данных"}


class Page[T](BaseModel):
    total: int
    limit: int
    offset: int
    items: list[T]
