import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from dotenv import load_dotenv
from google import genai
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Field, Session, SQLModel, create_engine, select

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
logger = logging.getLogger(__name__)
MAX_CONVERSATIONS = 5
SESSION_DURATION = timedelta(days=7)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True, max_length=32)
    password_hash: str


class UserSession(SQLModel, table=True):
    token_hash: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    expires_at: datetime


class Conversation(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    title: str = Field(default="Chat nuevo", max_length=80)
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now, index=True)


class ChatMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversation.id", index=True)
    role: str = Field(max_length=10)
    content: str
    created_at: datetime = Field(default_factory=utc_now)


class Credentials(SQLModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=128)


class ChatInput(SQLModel):
    content: str = Field(min_length=1, max_length=5000)


def make_engine(url: str):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)


def configure_database():
    database_url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
    if database_url and database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url and database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    if database_url and database_url.startswith("postgresql"):
        postgres_engine = make_engine(database_url)
        try:
            with postgres_engine.connect() as connection:
                connection.exec_driver_sql("SELECT 1")
            SQLModel.metadata.create_all(postgres_engine)
            logger.info("Base de datos PostgreSQL conectada.")
            return postgres_engine
        except SQLAlchemyError as error:
            postgres_engine.dispose()
            logger.warning(
                "No se pudo conectar a PostgreSQL (%s); se usará SQLite.",
                type(error).__name__,
            )

    sqlite_url = f"sqlite:///{BASE_DIR / 'chat_history.db'}"
    sqlite_engine = make_engine(sqlite_url)
    SQLModel.metadata.create_all(sqlite_engine)
    logger.info("Usando base de datos SQLite.")
    return sqlite_engine


engine = configure_database()
app = FastAPI()
client = genai.Client()


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    hashed = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=64
    )
    return f"{salt.hex()}:{hashed.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, hash_hex = stored_hash.split(":")
        salt = bytes.fromhex(salt_hex)
        expected_hash = bytes.fromhex(hash_hex)
        if not salt or not expected_hash:
            return False
        actual_hash = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=2**14,
            r=8,
            p=1,
            dklen=len(expected_hash),
        )
    except ValueError:
        return False
    return hmac.compare_digest(actual_hash, expected_hash)


def start_session(user: User, db: Session, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
            user_id=user.id,
            expires_at=utc_now() + SESSION_DURATION,
        )
    )
    db.commit()
    response.set_cookie(
        "chat_session",
        token,
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        samesite="lax",
        max_age=int(SESSION_DURATION.total_seconds()),
        path="/",
    )


def get_current_user(
    request: Request, db: Session = Depends(get_session)
) -> User:
    token = request.cookies.get("chat_session")
    if not token:
        raise HTTPException(status_code=401, detail="Inicia sesión para continuar.")
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    user_session = db.get(UserSession, token_hash)
    if user_session is None:
        raise HTTPException(status_code=401, detail="La sesión no es válida.")

    expiry = user_session.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry <= utc_now():
        db.delete(user_session)
        db.commit()
        raise HTTPException(status_code=401, detail="La sesión ha caducado.")

    user = db.get(User, user_session.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="La sesión no es válida.")
    return user


def require_conversation(conversation_id: int, user: User, db: Session) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="No se encontró esa conversación.")
    return conversation


def save_exchange(
    db: Session, conversation: Conversation, prompt: str, answer: str
) -> None:
    now = utc_now()
    db.add(ChatMessage(conversation_id=conversation.id, role="user", content=prompt))
    db.add(
        ChatMessage(
            conversation_id=conversation.id,
            role="assistant",
            content=answer,
        )
    )
    if conversation.title == "Chat nuevo":
        conversation.title = prompt[:77] + ("..." if len(prompt) > 77 else "")
    conversation.updated_at = now
    db.add(conversation)


def trim_conversations(db: Session, user_id: int) -> None:
    conversations = db.exec(
        select(Conversation)
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.created_at, Conversation.id)
    ).all()
    for old_conversation in conversations[:-MAX_CONVERSATIONS]:
        messages = db.exec(
            select(ChatMessage).where(
                ChatMessage.conversation_id == old_conversation.id
            )
        ).all()
        for message in messages:
            db.delete(message)
        db.delete(old_conversation)


@app.get("/")
def home() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html")


@app.get("/style.css")
def stylesheet() -> FileResponse:
    return FileResponse(BASE_DIR / "style.css", media_type="text/css")


@app.get("/script.js")
def javascript() -> FileResponse:
    return FileResponse(BASE_DIR / "script.js", media_type="application/javascript")


@app.post("/auth/register", status_code=201)
def register(
    credentials: Credentials,
    response: Response,
    db: Session = Depends(get_session),
) -> dict:
    username = credentials.username.lower()
    if not all(char.isascii() and (char.isalnum() or char == "_") for char in username):
        raise HTTPException(
            status_code=422,
            detail="El usuario solo puede contener letras, números y guion bajo.",
        )
    if db.exec(select(User).where(User.username == username)).first():
        raise HTTPException(status_code=409, detail="Ese nombre de usuario ya existe.")

    user = User(username=username, password_hash=hash_password(credentials.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    start_session(user, db, response)
    return {"username": user.username}


@app.post("/auth/login")
def login(
    credentials: Credentials,
    response: Response,
    db: Session = Depends(get_session),
) -> dict:
    user = db.exec(
        select(User).where(User.username == credentials.username.lower())
    ).first()
    if user is None or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos.")
    start_session(user, db, response)
    return {"username": user.username}


@app.get("/auth/me")
def current_user(user: User = Depends(get_current_user)) -> dict:
    return {"username": user.username}


@app.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_session),
) -> dict:
    token = request.cookies.get("chat_session")
    if token:
        user_session = db.get(
            UserSession, hashlib.sha256(token.encode("utf-8")).hexdigest()
        )
        if user_session:
            db.delete(user_session)
            db.commit()
    response.delete_cookie("chat_session", path="/")
    return {"ok": True}


@app.get("/conversations")
def list_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> list[dict]:
    conversations = db.exec(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    ).all()
    return [
        {
            "id": conversation.id,
            "title": conversation.title,
            "created_at": conversation.created_at,
        }
        for conversation in conversations
    ]


@app.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> dict:
    conversation = require_conversation(conversation_id, user, db)
    messages = db.exec(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.id)
    ).all()
    return {
        "id": conversation.id,
        "title": conversation.title,
        "messages": [
            {"role": message.role, "content": message.content}
            for message in messages
        ],
    }


@app.post("/conversations", status_code=201)
def start_conversation(
    chat_input: ChatInput,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> dict:
    prompt = chat_input.content.strip()
    if not prompt:
        raise HTTPException(status_code=422, detail="El mensaje no puede estar vacío.")
    inference = client.interactions.create(
        model="gemini-3.1-flash-lite",
        input=prompt,
    )
    answer = inference.output_text
    if not answer:
        raise HTTPException(status_code=502, detail="El bot devolvió una respuesta vacía.")

    conversation = Conversation(user_id=user.id)
    db.add(conversation)
    db.flush()
    save_exchange(db, conversation, prompt, answer)
    trim_conversations(db, user.id)
    db.commit()
    db.refresh(conversation)
    return {"id": conversation.id, "title": conversation.title, "answer": answer}


@app.post("/conversations/{conversation_id}/messages")
def continue_conversation(
    conversation_id: int,
    chat_input: ChatInput,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> dict:
    conversation = require_conversation(conversation_id, user, db)
    prompt = chat_input.content.strip()
    if not prompt:
        raise HTTPException(status_code=422, detail="El mensaje no puede estar vacío.")
    inference = client.interactions.create(
        model="gemini-3.1-flash-lite",
        input=prompt,
    )
    answer = inference.output_text
    if not answer:
        raise HTTPException(status_code=502, detail="El bot devolvió una respuesta vacía.")

    save_exchange(db, conversation, prompt, answer)
    db.commit()
    return {"id": conversation.id, "title": conversation.title, "answer": answer}
