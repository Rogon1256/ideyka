import json
import logging
from datetime import datetime, timezone

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from sqlalchemy import exists, or_, select, text as sql_text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import get_db, settings
from .models import Idea, Permission, User
from .schemas import GrantIn, IdeaIn, IdeaPatch, LoginIn, RegisterIn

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


def rights(db, idea, user):
    if idea.owner_id == user.id:
        return {"can_read": True, "can_update": True, "can_delete": True}
    p = db.get(Permission, (user.id, idea.id))
    return {name: bool(p and getattr(p, name)) for name in ("can_read", "can_update", "can_delete")}


def load_idea(db, idea_id):
    idea = db.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(404, "Идея не найдена.")
    return idea


def authorize(db, idea_id, user, action):
    idea = load_idea(db, idea_id)
    if not rights(db, idea, user)[action]:
        log.info("access_denied", extra={"safe_fields": {"user_id": user.id, "resource_id": idea_id, "action": action}})
        raise HTTPException(403, "Нет права на это действие с идеей.")
    return idea


def owned(db, idea_id, user):
    idea = load_idea(db, idea_id)
    if idea.owner_id != user.id:
        raise HTTPException(403, "Только владелец может управлять доступом.")
    return idea


def serialize(db, idea, user):
    permissions = rights(db, idea, user)
    return {"id": idea.id, "owner_id": idea.owner_id,
            "owner_login": db.get(User, idea.owner_id).login,
            "is_owner": idea.owner_id == user.id, "permissions": permissions,
            "text": idea.text if permissions["can_read"] else None,
            "worked": idea.worked if permissions["can_read"] else None}


@app.get("/api/ideas")
def list_ideas(user: User = Depends(current_user), db: Session = Depends(get_db)):
    permitted = exists().where(Permission.resource_id == Idea.id, Permission.user_id == user.id,
                              or_(Permission.can_read, Permission.can_update, Permission.can_delete))
    ideas = db.scalars(select(Idea).where(or_(Idea.owner_id == user.id, permitted)).order_by(Idea.id.desc()))
    return [serialize(db, idea, user) for idea in ideas]


@app.post("/api/ideas", status_code=201)
def create_idea(data: IdeaIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    idea = Idea(owner_id=user.id, **data.model_dump())
    db.add(idea)
    db.commit()
    return serialize(db, idea, user)


@app.get("/api/ideas/{idea_id}")
def read_idea(idea_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return serialize(db, authorize(db, idea_id, user, "can_read"), user)


@app.patch("/api/ideas/{idea_id}", status_code=204)
def update_idea(idea_id: int, data: IdeaPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    idea = authorize(db, idea_id, user, "can_update")
    for name, value in data.model_dump(exclude_unset=True).items():
        setattr(idea, name, value)
    db.commit()


@app.delete("/api/ideas/{idea_id}", status_code=204)
def delete_idea(idea_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(authorize(db, idea_id, user, "can_delete"))
    db.commit()


@app.get("/api/ideas/{idea_id}/permissions")
def list_permissions(idea_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    owned(db, idea_id, user)
    rows = db.execute(select(Permission, User.login).join(User, User.id == Permission.user_id)
                      .where(Permission.resource_id == idea_id).order_by(User.login)).all()
    return [{"user_id": p.user_id, "login": login,
             **{k: getattr(p, k) for k in ("can_read", "can_update", "can_delete")}} for p, login in rows]


@app.put("/api/ideas/{idea_id}/permissions")
def grant(idea_id: int, data: GrantIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Lock owner resource to serialize simultaneous grants for the same key.
    idea = db.scalar(select(Idea).where(Idea.id == idea_id).with_for_update())
    if idea is None:
        raise HTTPException(404, "Идея не найдена.")
    if idea.owner_id != user.id:
        raise HTTPException(403, "Только владелец может управлять доступом.")
    target = db.scalar(select(User).where(User.login == data.login))
    if target is None:
        raise HTTPException(404, "Пользователь с таким логином не найден.")
    if target.id == user.id:
        raise HTTPException(422, "У владельца уже есть все права.")
    p = db.get(Permission, (target.id, idea_id))
    values = data.model_dump(exclude={"login"})
    if not any(values.values()):
        if p:
            db.delete(p)
    else:
        if p is None:
            p = Permission(user_id=target.id, resource_id=idea_id)
            db.add(p)
        for name, value in values.items():
            setattr(p, name, value)
    db.commit()
    log.info("permissions_changed", extra={"safe_fields": {"owner_id": user.id, "user_id": target.id, "resource_id": idea_id}})
    return {"message": "Права сохранены."}


@app.delete("/api/ideas/{idea_id}/permissions/{user_id}", status_code=204)
def revoke(idea_id: int, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    owned(db, idea_id, user)
    p = db.get(Permission, (user_id, idea_id))
    if p:
        db.delete(p)
        db.commit()
