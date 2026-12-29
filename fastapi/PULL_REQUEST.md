# Чекпойнт 4. Прогноз стартовых составов АПЛ через FastAPI

## Что реализовано

- Прогнозы обеих команд за сутки до матча на архиве сезона 2024/25. Обучение LogReg воспроизводится из датасета чекпойнта 3.
- Десять операций API, типизированные схемы Pydantic v2 и Swagger UI.
- PostgreSQL, SQLAlchemy ORM, миграции Alembic, персональная история и очистка по JWT администратора.
- Статистика вызовов и квантили времени ответа, Docker Compose, тесты TestClient, Ruff и mypy.

## Проверка

1. Из корня репозитория перейти в `fastapi/`, выполнить `python3 init_env.py` и `docker compose up --build`.
2. В [Swagger UI](http://127.0.0.1:8000/docs) открыть `GET /health`. Зарегистрироваться, войти через Authorize и вызвать `POST /forward` с `{"season":"2024-25","fixture_id":53}`.
3. Убедиться, что для каждой команды выбрано по 11 игроков. Проверить запись в `GET /history` и время ответа в `GET /stats`.
4. Проверить, что `DELETE /history` без JWT возвращает 401, с токеном обычного пользователя — 403.
5. Выполнить пример запроса curl из [README сервиса](README.md).

## Команда

- Роман Бедов ([@fruitfulclown](https://github.com/fruitfulclown)) 
- Матвей Решетнев ([@Zianielir](https://github.com/Zianielir)) 
