# Идейка

Лабораторная работа 4, **вариант 2: дискреционная модель доступа**.
Стек: React + TypeScript + Vite, FastAPI, PostgreSQL, SQLAlchemy, Alembic.
Интерфейс минималистичный, без изображений и графиков.

## Запуск

Нужны Docker и Docker Compose v2. Из папки проекта:

```sh
docker compose up --build
```

Откройте **http://localhost:8080/register**. При первом запуске скачиваются образы и зависимости.
Файл `.env` уже содержит учебные настройки; `.env.example` — их образец.
Миграции применяются автоматически. База изначально пустая.
`docker compose down` останавливает приложение и сохраняет данные; добавление `-v` удалит базу.

## Демонстрация варианта 2

1. Зарегистрируйте `alice`, `bob`, `charlie`, например с паролем `StrongPass9!`.
2. Войдите как `alice`, создайте идею и запомните её номер `#N`.
3. Нажмите «Доступ», выдайте `bob` чтение и изменение.
4. Войдите как `bob`: можно менять текст и ставить/снимать «Прокнула?», удалять нельзя.
5. Войдите как `charlie`, введите N в блоке «Проверить доступ»: получите отказ **403**.
6. Владелец может изменить права или нажать «Отозвать»: следующие запросы получателя будут запрещены.

Для смены пользователя используйте «Выйти». Вкладки одного профиля используют общую сессию.

## Данные и права

Идея содержит **«идейка»** (`text`: непустой текст до 5000 символов) и
**«прокнула?»** (`worked`: boolean, по умолчанию false).
`id`, `owner_id`, `created_at` — служебные поля. Создатель всегда становится владельцем.

Таблицы: `users`, `ideas`, `resource_permissions`.
В `resource_permissions` хранятся `user_id`, `resource_id`, `can_read`, `can_update`, `can_delete`.
Владелец имеет все права и только он может выдавать их другим пользователям.
Права проверяются на backend перед каждым чтением, изменением и удалением.
Они независимы: право удаления или изменения не раскрывает текст без права чтения.
Все флаги false означают отзыв доступа. Удаление идеи удаляет связанные разрешения.

## Безопасность: что сделано

- Логин: 3–32 символа, латинские буквы, цифры, `.`, `_`, `-`; регистр учитывается.
- Пароль: 8–128 символов, заглавная и строчная латинские буквы, цифра и ASCII-спецсимвол.
- Пароль хранится только как Argon2id-хэш со случайной солью; параметры настраиваются.
- Уникальный индекс логина защищает от дублирования. Пароль не попадает в логи и ответы ошибок.
- Вход использует подписанную cookie с `HttpOnly`, `SameSite=Strict` и сроком действия.
- Проверяются источник изменяющих запросов и права на сервере. ORM параметризует SQL-запросы.
- События регистрации, дубликата, валидации и доступа логируются как JSON уровня INFO;
  ошибки сервера — ERROR. Просмотр: `docker compose logs backend`.

В `.env` находятся публичные учебные значения. Перед публикацией замените `SECRET_KEY` и пароль
PostgreSQL вместе с `DATABASE_URL`; для HTTPS задайте `APP_ENV=production` и нужный `ALLOWED_ORIGIN`.

## Конфигурация

| Переменные | Назначение |
| --- | --- |
| `DATABASE_URL`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Подключение и создание PostgreSQL |
| `HASH_SCHEME` | `argon2id` |
| `SECRET_KEY`, `SESSION_TTL_SECONDS` | Ключ подписи и срок сессии |
| `APP_ENV`, `PORT` | Режим приложения и порт backend |
| `FRONTEND_PORT`, `ALLOWED_ORIGIN` | Порт frontend и точный адрес сайта |
| `ARGON2_TIME_COST`, `ARGON2_MEMORY_COST`, `ARGON2_PARALLELISM` | Параметры Argon2id |

## API

Все пути начинаются с `/api`; кроме регистрации, входа и health, данные защищены cookie-сессией.

| Метод и путь | Действие |
| --- | --- |
| `POST /register`, `POST /login`, `POST /logout` | Регистрация, вход, выход |
| `GET /me`, `GET /health` | Текущий пользователь, проверка сервера и БД |
| `GET /ideas`, `POST /ideas` | Доступные идеи, создание идеи |
| `GET /ideas/{id}` | Чтение |
| `PATCH /ideas/{id}` | Изменение `text` и/или `worked` |
| `DELETE /ideas/{id}` | Удаление |
| `GET /ideas/{id}/permissions` | Список выданных прав |
| `PUT /ideas/{id}/permissions` | Выдать/заменить права по логину |
| `DELETE /ideas/{id}/permissions/{user_id}` | Отозвать права |

Успех: 201 при регистрации/создании, 204 при изменении/удалении/выходе, иначе 200.
Ошибки: 401 — нужен вход, 403 — нет права, 404 — не найдено, 409 — логин занят, 422 — валидация.

### Примеры curl (Bash / zsh)

```sh
BASE=http://localhost:8080/api
curl -i "$BASE/register" -H 'Content-Type: application/json' -d '{"login":"alice","password":"StrongPass9!"}'
curl -i "$BASE/register" -H 'Content-Type: application/json' -d '{"login":"bob","password":"StrongPass9!"}'
curl -i -c alice.cookies "$BASE/login" -H 'Content-Type: application/json' -d '{"login":"alice","password":"StrongPass9!"}'
curl -i -b alice.cookies "$BASE/ideas" -H 'Content-Type: application/json' -d '{"text":"Попробовать новую идею","worked":false}'
# Возьмите id идеи из ответа и подставьте вместо 1.
IDEA_ID=1
curl -i -b alice.cookies -X PUT "$BASE/ideas/$IDEA_ID/permissions" -H 'Content-Type: application/json' -d '{"login":"bob","can_read":true,"can_update":true,"can_delete":false}'
curl -i -c bob.cookies "$BASE/login" -H 'Content-Type: application/json' -d '{"login":"bob","password":"StrongPass9!"}'
curl -i -b bob.cookies "$BASE/ideas/$IDEA_ID"
curl -i -b bob.cookies -X PATCH "$BASE/ideas/$IDEA_ID" -H 'Content-Type: application/json' -d '{"text":"Идея сработала","worked":true}'
# 403: bob не получал право удаления.
curl -i -b bob.cookies -X DELETE "$BASE/ideas/$IDEA_ID"
```

## Автотесты

Оставлены **8 тестов pytest**: регистрация и хэш, занятый логин, слабый пароль,
доступ редактора и оба положения флажка, отказ без прав, режим чтения,
управление правами только владельцем и отзыв, независимое право удаления.

При работающем Docker Compose один раз создайте отдельную тестовую базу:

```sh
docker compose exec db sh -c 'createdb -U "$POSTGRES_USER" "${POSTGRES_DB}_test"'
docker compose exec backend python -m pytest -q
```

Повторно достаточно второй команды. Тесты сами выбирают базу с именем рабочей БД + `_test`.
Для каждого теста создаются чистые таблицы, после теста они удаляются. Рабочая БД не изменяется.
Другую тестовую PostgreSQL-базу можно указать через `TEST_DATABASE_URL`; её имя должно
оканчиваться на `_test`. Дополнительных frontend-тестов и тестового Compose-файла нет.

## Структура

```text
backend/
  app/
    main.py       # API, вход, проверки прав и логи
    database.py   # Конфигурация и подключение к БД
    models.py     # Три таблицы SQLAlchemy
    schemas.py    # Валидация входных данных
  alembic/        # Миграция таблиц
  test_app.py     # Восемь автотестов
  Dockerfile, requirements.txt, alembic.ini
frontend/
  src/           # React-интерфейс, вызовы API и CSS
  Dockerfile, nginx.conf.template, конфигурация Vite/TypeScript
.env, .env.example, docker-compose.yml
```

Миграции: `docker compose exec backend alembic current` и `docker compose exec backend alembic check`.
