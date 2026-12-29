"""Создать локальный .env со случайными паролями, сохранив существующий файл."""

from pathlib import Path
from secrets import token_urlsafe


def main() -> None:
    root = Path(__file__).resolve().parent
    template = (root / ".env.example").read_text(encoding="utf-8")
    for key in ("POSTGRES_PASSWORD", "JWT_SECRET", "ADMIN_PASSWORD"):
        template = template.replace(f"{key}=\n", f"{key}={token_urlsafe(32)}\n")
    target = root / ".env"
    try:
        target.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        print("Существующий .env оставлен без изменений.")
        return
    target.write_text(template, encoding="utf-8")
    print("Создан .env со случайными секретами. Не публикуйте его.")


if __name__ == "__main__":
    main()
