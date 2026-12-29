from pwdlib import PasswordHash
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import User
from app.repositories import get_user, save_user
from app.schemas.auth import Credentials

passwords = PasswordHash.recommended()


class UsernameTakenError(Exception):
    """Логин уже занят."""


def register_user(session: Session, credentials: Credentials) -> User:
    user = User(
        username=credentials.username,
        password_hash=passwords.hash(credentials.password.get_secret_value()),
        is_admin=False,
    )
    try:
        return save_user(session, user)
    except IntegrityError as exc:
        session.rollback()
        if get_user(session, credentials.username) is None:
            raise
        raise UsernameTakenError from exc


def authenticate(session: Session, credentials: Credentials) -> User | None:
    user = get_user(session, credentials.username)
    password = credentials.password.get_secret_value()
    if user is None:
        # Сохраняем стоимость проверки пароля и для неизвестного логина.
        passwords.hash(password)
        return None
    return user if passwords.verify(password, user.password_hash) else None


def ensure_admin(session: Session, settings: Settings) -> None:
    """Создаём администратора при первом запуске, сохраняя выданные ранее роли."""
    user = get_user(session, settings.admin_username)
    if user is not None:
        if not user.is_admin:
            raise RuntimeError("Логин администратора занят обычным пользователем")
        return
    save_user(
        session,
        User(
            username=settings.admin_username,
            password_hash=passwords.hash(settings.admin_password.get_secret_value()),
            is_admin=True,
        ),
    )
