# Прогноз стартовых составов АПЛ

Сервис на FastAPI использует логистическую регрессию для прогноза стартовых составов обеих команд за сутки до матча. Доступны матчи сезона 2024/25.

## Запуск

Понадобятся Python 3 и Docker с Compose. Выполните команды из корня репозитория.

```bash
cd fastapi
python3 init_env.py
docker compose up --build -d
```

Скрипт `init_env.py` создаёт `.env` со случайными паролями и ключом JWT. Docker Compose запускает FastAPI и PostgreSQL.

## Swagger UI

Откройте [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Для доступа к личной истории зарегистрируйтесь через `POST /auth/register` и введите логин и пароль в **Authorize**.

## Пример запроса curl

Прогноз для матча «Брентфорд» — «Вест Хэм» доступен без авторизации.

```bash
curl -fsS -X POST http://127.0.0.1:8000/forward \
  -H 'Content-Type: application/json' \
  -d '{"season":"2024-25","fixture_id":53}'
```

В ответе для каждого игрока указаны вероятность выхода в основе (`start_probability`) и попадание в прогнозируемый состав (`predicted_starter`).
