import json
import logging
from datetime import datetime, timezone

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from sqlalchemy import select, text as sql_text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import get_db, settings
from .models import User
from .schemas import LoginIn, RegisterIn

app = FastAPI(title="Идейка — дискреционный доступ", version="1.0.0")


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {"time": datetime.now(timezone.utc).isoformat(), "level": record.levelname,
                   "event": record.getMessage()}
        payload.update(getattr(record, "safe_fields", {}))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging():
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("ideyka")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


log = configure_logging()

hasher = PasswordHasher(time_cost=settings.argon2_time_cost,
                        memory_cost=settings.argon2_memory_cost,
                        parallelism=settings.argon2_parallelism, type=Type.ID)
signer = URLSafeTimedSerializer(settings.secret_key.get_secret_value(), salt="ideyka-session-v1")
DUMMY_HASH = hasher.hash("DummyPassword9!")
COOKIE = "ideyka_session"


def verify(password, encoded):
    try:
        return hasher.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def current_user(request: Request, db: Session = Depends(get_db)):
    try:
        payload = signer.loads(request.cookies.get(COOKIE, ""), max_age=settings.session_ttl_seconds)
        user = db.get(User, int(payload["uid"]))
    except (BadSignature, SignatureExpired, ValueError, TypeError, KeyError):
        user = None
    if user is None:
        raise HTTPException(401, "Войдите в аккаунт.")
    return user


@app.middleware("http")
async def request_policy(request: Request, call_next):
    # Browser mutations must come from this site; CLI requests may omit Origin.
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin != settings.allowed_origin:
        return JSONResponse({"detail": "Недопустимый источник запроса."}, status_code=403)
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Межсайтовый запрос отклонён."}, status_code=403)
    try:
        response = await call_next(request)
    except Exception:
        # Never include exception strings, SQL parameters, bodies or cookies in logs.
        log.error("request_failed", extra={"safe_fields": {"method": request.method}})
        return JSONResponse({"detail": "Внутренняя ошибка сервера."}, status_code=500)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Pydantic's raw errors contain input values: explicitly whitelist safe fields.
    errors = []
    for err in exc.errors():
        field = ".".join(str(p) for p in err["loc"] if p != "body") or "body"
        if field == "password":
            message = "Пароль: 8–128 символов, заглавная и строчная латинские буквы, цифра и спецсимвол."
        elif field == "login":
            message = "Логин: 3–32 символа; латинские буквы, цифры, точка, _ и -."
        elif field == "text":
            message = "Идейка: от 1 до 5000 непробельных символов."
        else:
            message = "Некорректное значение поля."
        errors.append({"field": field, "message": message})
    log.info("validation_failed", extra={"safe_fields": {"fields": [e["field"] for e in errors]}})
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(sql_text("SELECT 1"))
    return {"status": "ok"}


@app.post("/api/register", status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    user = User(login=data.login, password_hash=hasher.hash(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        log.info("registration_duplicate")
        raise HTTPException(409, "Этот логин уже занят.")
    log.info("registration_success", extra={"safe_fields": {"user_id": user.id}})
    return {"message": "Пользователь создан. Теперь войдите в аккаунт."}


@app.post("/api/login")
def login(data: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.login == data.login))
    valid = verify(data.password, user.password_hash if user else DUMMY_HASH)
    if not valid or user is None:
        raise HTTPException(401, "Неверный логин или пароль.")
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hasher.hash(data.password)
        db.commit()
    response.set_cookie(COOKIE, signer.dumps({"uid": user.id}), httponly=True,
                        secure=settings.app_env == "production", samesite="strict",
                        max_age=settings.session_ttl_seconds, path="/")
    return {"id": user.id, "login": user.login}


@app.post("/api/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict",
                           secure=settings.app_env == "production")


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "login": user.login}
