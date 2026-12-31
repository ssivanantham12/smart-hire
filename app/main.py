import hashlib
import hmac
import json
import math
import binascii
import mimetypes
import os
import re
import secrets
import time
import uuid
import zipfile
from io import BytesIO
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import BaseModel
from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, cast, create_engine, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
load_dotenv(BASE_DIR.parent / ".env")
DATABASE_URL = os.getenv("DATABASE_URL", "mysql+pymysql://root:yourpassword@localhost:3306/smarthire")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "./uploads")).expanduser().resolve()
JWT_SECRET = os.getenv("JWT_SECRET", "")
TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "8"))
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024
APP_PORT = int(os.getenv("APP_PORT", "8000"))
SESSION_HEARTBEAT_INTERVAL_SECONDS = 30
ACTIVE_SESSION_TIMEOUT_SECONDS = 90
ADMIN_SETUP_LOCK = Lock()
ALLOWED_EXTENSIONS = {".pdf", ".jpeg", ".jpg", ".png", ".docx"}
STATUSES = {"select", "hold", "reject", "future"}
MIN_PASSWORD_LENGTH = 4
if not 1 <= APP_PORT <= 65535:
    raise RuntimeError("APP_PORT must be between 1 and 65535.")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
security = HTTPBearer(auto_error=False)


class Base(DeclarativeBase):
    pass


class Candidate(Base):
    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("identity_number", name="uq_candidates_identity_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    identity_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    role: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    current_location: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    preferred_location: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    preferred_location_2: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    preferred_location_3: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    experience: Mapped[float] = mapped_column(Float, nullable=False)
    notice_period: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    current_salary: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    expected_salary: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    education: Mapped[str] = mapped_column(String(240), nullable=False)
    skills: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(100), nullable=False, default="select", index=True)
    profile_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    remarks: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    feedback: Mapped[str] = mapped_column(Text, nullable=False, default="")
    file_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    file_mime: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=datetime.now, onupdate=datetime.now)


class HRAccount(Base):
    __tablename__ = "hr_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=datetime.now, onupdate=datetime.now)


class HRLoginSession(Base):
    __tablename__ = "hr_login_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("hr_accounts.id"), nullable=False, index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(), nullable=False, index=True, default=datetime.now)


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("hr_accounts.id"), nullable=True, index=True)
    candidate_id: Mapped[str | None] = mapped_column(ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=datetime.now, index=True)


class LoginRequest(BaseModel):
    email: str
    password: str


class HRAccountCreateRequest(BaseModel):
    display_name: str
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    display_name: str
    email: str


class HRAccountUpdateRequest(BaseModel):
    display_name: str
    email: str
    new_password: str | None = None


class PasswordUpdateRequest(BaseModel):
    current_password: str
    new_password: str


class AccountDeleteRequest(BaseModel):
    current_password: str


class BulkStatusRequest(BaseModel):
    candidate_ids: list[str]
    status: str


def _b64url(raw: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _create_token(account: HRAccount, session_id: str) -> str:
    now = int(time.time())
    header = _b64url(b'{"alg":"HS256","typ":"JWT"}')
    payload = _b64url(json.dumps({"sub": account.id, "ver": account.token_version, "sid": session_id, "iat": now, "exp": now + TOKEN_TTL_HOURS * 3600}).encode())
    unsigned = f"{header}.{payload}"
    signature = _b64url(hmac.new(JWT_SECRET.encode(), unsigned.encode(), hashlib.sha256).digest())
    return f"{unsigned}.{signature}"


def _decode_token(token: str) -> tuple[str, int, str | None]:
    import base64
    try:
        header, payload, signature = token.split(".")
        unsigned = f"{header}.{payload}"
        expected = _b64url(hmac.new(JWT_SECRET.encode(), unsigned.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(claims["exp"]) < int(time.time()) or not isinstance(claims["sub"], str):
            raise ValueError("expired")
        session_id = claims.get("sid")
        if session_id is not None and not isinstance(session_id, str):
            raise ValueError("session")
        return claims["sub"], int(claims["ver"]), session_id
    except (ValueError, KeyError, TypeError, OverflowError, binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=401, detail="Your session has expired. Please sign in again.") from exc


def _hash_password(password: str) -> str:
    iterations = 600_000
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iteration_text, salt_hex, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iteration_text)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _account_dict(account: HRAccount) -> dict:
    return {"id": account.id, "name": account.display_name, "email": account.email, "is_admin": account.is_admin}


def _start_login_session(db: Session, account: HRAccount) -> str:
    session_id = str(uuid.uuid4())
    db.add(HRLoginSession(id=session_id, account_id=account.id, last_seen_at=datetime.now()))
    return session_id


def _log_activity(db: Session, account: HRAccount, event_type: str, summary: str, candidate_id: str | None = None) -> None:
    db.add(ActivityLog(actor_id=account.id, candidate_id=candidate_id, event_type=event_type, summary=summary))


def get_db():
    with SessionLocal() as db:
        yield db


def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
    db: Annotated[Session, Depends(get_db)],
) -> HRAccount:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    account_id, token_version, session_id = _decode_token(credentials.credentials)
    account = db.get(HRAccount, account_id)
    if account is None or account.token_version != token_version:
        raise HTTPException(status_code=401, detail="Your session has expired. Please sign in again.")
    request.state.hr_session_id = session_id or hashlib.sha256(credentials.credentials.encode()).hexdigest()
    return account


def admin_user(account: Annotated[HRAccount, Depends(current_user)]) -> HRAccount:
    if not account.is_admin:
        raise HTTPException(status_code=403, detail="Only an HR administrator can manage HR accounts.")
    return account


def _validate_profile(
    full_name: str, email: str, phone: str, role: str, current_location: str,
    experience: float, education: str, status: str, profile_date: str,
) -> date:
    required = (full_name.strip(), email.strip(), phone.strip(), role.strip(), current_location.strip(), education.strip())
    if not all(required):
        raise HTTPException(status_code=422, detail="Complete all required candidate fields.")
    if len(email.strip()) > 255 or len(phone.strip()) > 50 or len(role.strip()) > 100 or len(current_location.strip()) > 100:
        raise HTTPException(status_code=422, detail="Email, phone, job role, or location exceeds its maximum length.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    if not re.fullmatch(r"[0-9]{10}", phone.strip()):
        raise HTTPException(status_code=422, detail="Invalid phone number. Enter exactly 10 digits.")
    if not math.isfinite(experience) or experience < 0 or experience > 80:
        raise HTTPException(status_code=422, detail="Experience must be between 0 and 80 years.")
    if status not in STATUSES:
        raise HTTPException(status_code=422, detail="Choose a valid profile status.")
    try:
        return date.fromisoformat(profile_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Enter a valid profile date.") from exc


async def _read_attachment(file: UploadFile | None) -> tuple[bytes | None, str | None, str | None, str | None, int | None]:
    if file is None or not file.filename:
        return None, None, None, None, None
    filename = Path(file.filename.replace("\\", "/")).name
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Attach a PDF, JPEG, PNG, or DOCX file.")
    if len(filename) > 255 or filename in {"", ".", ".."}:
        raise HTTPException(status_code=422, detail="The resume filename is too long or invalid.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"Files must be {MAX_UPLOAD_BYTES // (1024 * 1024)} MB or smaller.")
    if not content:
        raise HTTPException(status_code=422, detail="The selected file is empty.")
    valid_content = {
        ".pdf": content.startswith(b"%PDF-"),
        ".jpg": content.startswith(b"\xff\xd8\xff"),
        ".jpeg": content.startswith(b"\xff\xd8\xff"),
        ".png": content.startswith(b"\x89PNG\r\n\x1a\n"),
    }
    if extension in valid_content and not valid_content[extension]:
        raise HTTPException(status_code=415, detail="The file contents do not match the selected format.")
    if extension == ".docx":
        try:
            with zipfile.ZipFile(BytesIO(content)) as document:
                if "[Content_Types].xml" not in document.namelist() or "word/document.xml" not in document.namelist():
                    raise ValueError("Not a DOCX document")
        except (zipfile.BadZipFile, ValueError) as exc:
            raise HTTPException(status_code=415, detail="The file contents do not match the selected format.") from exc
    file_type = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".pdf": "PDF", ".docx": "DOCX"}[extension]
    mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return content, filename, file_type, mime_type, len(content)


def _upload_path(filename: str) -> Path:
    target = (UPLOAD_DIR / filename).resolve()
    if not target.is_relative_to(UPLOAD_DIR.resolve()):
        raise HTTPException(status_code=400, detail="Invalid resume file path.")
    return target


def _save_file(content: bytes, extension: str) -> str:
    filename = f"{uuid.uuid4()}{extension}"
    target = _upload_path(filename)
    try:
        with target.open("xb") as saved_file:
            saved_file.write(content)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="The resume file could not be saved.") from exc
    return filename


def _delete_file(filename: str | None) -> None:
    if not filename:
        return
    target = _upload_path(filename)
    try:
        target.unlink(missing_ok=True)
    except OSError as exc:
        import logging
        logging.getLogger(__name__).exception("Unable to remove resume file %s", target)
        raise HTTPException(status_code=500, detail="The old resume file could not be removed.") from exc


def _candidate_dict(candidate: Candidate) -> dict:
    return {
        "id": candidate.id, "full_name": candidate.full_name, "email": candidate.email,
        "phone": candidate.phone, "identity_number": candidate.identity_number,
        "role": candidate.role, "current_location": candidate.current_location,
        "preferred_location": candidate.preferred_location,
        "preferred_location_2": candidate.preferred_location_2,
        "preferred_location_3": candidate.preferred_location_3,
        "experience": candidate.experience,
        "notice_period": candidate.notice_period, "current_salary": candidate.current_salary,
        "expected_salary": candidate.expected_salary, "education": candidate.education,
        "skills": ", ".join(candidate.skills or []), "status": candidate.status, "profile_date": candidate.profile_date.isoformat(),
        "remarks": candidate.remarks, "feedback": candidate.feedback, "file_name": candidate.file_name,
        "file_type": candidate.file_type, "file_mime": candidate.file_mime, "file_size": candidate.file_size, "has_file": bool(candidate.file_path),
    }


def _form_values(
    full_name: str, email: str, phone: str, role: str, current_location: str,
    preferred_location: str, preferred_location_2: str, preferred_location_3: str, identity_number: str,
    experience: float, notice_period: str, current_salary: str, expected_salary: str,
    education: str, skills: str, status: str, profile_date: str, remarks: str, feedback: str,
) -> dict:
    return {
        "full_name": full_name.strip(), "email": email.strip().lower(), "phone": phone.strip(),
        "identity_number": _normalize_identity_number(identity_number),
        "role": role.strip(), "current_location": current_location.strip(),
        "preferred_location": preferred_location.strip(),
        "preferred_location_2": preferred_location_2.strip(),
        "preferred_location_3": preferred_location_3.strip(),
        "experience": experience,
        "notice_period": notice_period.strip(), "current_salary": current_salary.strip(),
        "expected_salary": expected_salary.strip(), "education": education.strip(),
        "skills": [skill.strip() for skill in skills.split(",") if skill.strip()], "status": status, "profile_date": profile_date,
        "remarks": remarks.strip(), "feedback": feedback.strip(),
    }


def _validate_optional_lengths(values: dict) -> None:
    limits = {
        "full_name": 160, "identity_number": 32, "preferred_location": 160, "preferred_location_2": 160,
        "preferred_location_3": 160, "notice_period": 100,
        "current_salary": 100, "expected_salary": 100, "education": 240,
        "remarks": 500, "feedback": 3000,
    }
    if any(values[field] is not None and len(values[field]) > limit for field, limit in limits.items()):
        raise HTTPException(status_code=422, detail="One or more candidate fields exceed their maximum length.")
    if sum(len(skill) for skill in values["skills"]) > 1200:
        raise HTTPException(status_code=422, detail="Skills exceed the maximum length.")


def _normalize_identity_number(identity_number: str) -> str | None:
    normalized = re.sub(r"[\s-]+", "", identity_number).upper()
    return normalized or None


def _ensure_identity_number_unique(db: Session, identity_number: str | None, exclude_candidate_id: str | None = None) -> None:
    if not identity_number:
        return
    query = select(Candidate.id).where(Candidate.identity_number == identity_number)
    if exclude_candidate_id:
        query = query.where(Candidate.id != exclude_candidate_id)
    if db.scalar(query):
        raise HTTPException(status_code=409, detail="That PAN/Aadhaar number is already assigned to another candidate.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if len(JWT_SECRET.encode("utf-8")) < 32:
        raise RuntimeError("Set a JWT_SECRET of at least 32 characters before starting WondrHire.")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="WondrHire API", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.get("/health")
def health():
    return {"status": "ok"}


def _authenticate_account(payload: LoginRequest, db: Session, expected_admin: bool | None = None) -> dict:
    email = payload.email.strip().lower()
    password = payload.password
    account = db.scalar(select(HRAccount).where(func.lower(HRAccount.email) == email))
    if (
        account is None
        or (expected_admin is not None and account.is_admin != expected_admin)
        or not _verify_password(password, account.password_hash)
    ):
        raise HTTPException(status_code=401, detail="Email or password is incorrect, or the account type does not match.")
    session_id = _start_login_session(db, account)
    db.commit()
    return {"access_token": _create_token(account, session_id), "token_type": "bearer", **_account_dict(account)}


@app.get("/api/auth/admin/status")
def admin_setup_status(db: Annotated[Session, Depends(get_db)]):
    admin_exists = db.scalar(select(HRAccount.id).where(HRAccount.is_admin.is_(True)).limit(1)) is not None
    return {"setup_required": not admin_exists}


@app.post("/api/auth/admin/setup", status_code=201)
def setup_admin_account(payload: HRAccountCreateRequest, db: Annotated[Session, Depends(get_db)]):
    with ADMIN_SETUP_LOCK:
        if db.scalar(select(HRAccount.id).where(HRAccount.is_admin.is_(True)).limit(1)):
            raise HTTPException(status_code=409, detail="The administrator account has already been set up.")
        account = _new_hr_account(db, payload, is_admin=True)
        db.flush()
        _log_activity(db, account, "account.admin_setup", "Created the administrator account.")
        session_id = _start_login_session(db, account)
        db.commit()
        db.refresh(account)
    return {"access_token": _create_token(account, session_id), "token_type": "bearer", **_account_dict(account)}


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)]):
    return _authenticate_account(payload, db)


@app.post("/api/auth/hr/login")
def hr_login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)]):
    return _authenticate_account(payload, db, expected_admin=False)


@app.post("/api/auth/admin/login")
def admin_login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)]):
    return _authenticate_account(payload, db, expected_admin=True)


def _new_hr_account(db: Session, payload: HRAccountCreateRequest, is_admin: bool = False) -> HRAccount:
    display_name = payload.display_name.strip()
    email = payload.email.strip().lower()
    if not display_name or len(display_name) > 100:
        raise HTTPException(status_code=422, detail="Name must contain 1–100 characters.")
    if len(email) > 255 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="Enter a valid Gmail/email address.")
    if len(payload.password) < MIN_PASSWORD_LENGTH or len(payload.password) > 1024:
        raise HTTPException(status_code=422, detail=f"Password must contain at least {MIN_PASSWORD_LENGTH} characters.")
    if db.scalar(select(HRAccount.id).where(func.lower(HRAccount.email) == email)):
        raise HTTPException(status_code=409, detail="That email address already has an HR account.")
    new_account = HRAccount(
        display_name=display_name,
        email=email,
        password_hash=_hash_password(payload.password),
        is_admin=is_admin,
    )
    db.add(new_account)
    return new_account


@app.post("/api/auth/register", status_code=201)
def register_hr_account(
    payload: HRAccountCreateRequest,
    db: Annotated[Session, Depends(get_db)],
):
    if not db.scalar(select(HRAccount.id).where(HRAccount.is_admin.is_(True)).limit(1)):
        raise HTTPException(status_code=409, detail="Set up the administrator account before HR users register.")
    new_account = _new_hr_account(db, payload)
    db.flush()
    _log_activity(db, new_account, "account.registered", f"Registered HR account for {new_account.display_name}.")
    session_id = _start_login_session(db, new_account)
    db.commit()
    db.refresh(new_account)
    return {"access_token": _create_token(new_account, session_id), "token_type": "bearer", **_account_dict(new_account)}


@app.get("/api/hr-accounts")
def list_hr_accounts(
    _: Annotated[HRAccount, Depends(admin_user)],
    db: Annotated[Session, Depends(get_db)],
):
    accounts = db.scalars(
        select(HRAccount).where(HRAccount.is_admin.is_(False)).order_by(HRAccount.display_name)
    ).all()
    return [_account_dict(account) for account in accounts]


@app.get("/api/hr-accounts/active")
def list_active_hr_accounts(
    _: Annotated[HRAccount, Depends(admin_user)],
    db: Annotated[Session, Depends(get_db)],
):
    active_since = datetime.now() - timedelta(seconds=ACTIVE_SESSION_TIMEOUT_SECONDS)
    users = db.execute(
        select(HRAccount.id, HRAccount.display_name)
        .join(HRLoginSession, HRLoginSession.account_id == HRAccount.id)
        .where(HRLoginSession.last_seen_at >= active_since, HRAccount.is_admin.is_(False))
        .distinct()
        .order_by(HRAccount.display_name)
    ).all()
    return {"count": len(users), "users": [{"name": name} for _, name in users]}


@app.put("/api/hr-accounts/{account_id}")
def update_hr_account(
    account_id: str,
    payload: HRAccountUpdateRequest,
    account: Annotated[HRAccount, Depends(admin_user)],
    db: Annotated[Session, Depends(get_db)],
):
    hr_account = db.get(HRAccount, account_id)
    if hr_account is None or hr_account.is_admin:
        raise HTTPException(status_code=404, detail="HR account not found.")
    display_name = payload.display_name.strip()
    email = payload.email.strip().lower()
    if not display_name or len(display_name) > 100:
        raise HTTPException(status_code=422, detail="Name must contain 1–100 characters.")
    if len(email) > 255 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="Enter a valid Gmail/email address.")
    existing = db.scalar(select(HRAccount.id).where(func.lower(HRAccount.email) == email, HRAccount.id != hr_account.id))
    if existing:
        raise HTTPException(status_code=409, detail="That email address is already in use.")
    hr_account.display_name = display_name
    hr_account.email = email
    if payload.new_password:
        if len(payload.new_password) < MIN_PASSWORD_LENGTH or len(payload.new_password) > 1024:
            raise HTTPException(status_code=422, detail=f"New password must contain at least {MIN_PASSWORD_LENGTH} characters.")
        hr_account.password_hash = _hash_password(payload.new_password)
        hr_account.token_version += 1
        db.execute(delete(HRLoginSession).where(HRLoginSession.account_id == hr_account.id))
    _log_activity(db, account, "account.updated", f"Updated HR account for {hr_account.display_name}.")
    db.commit()
    db.refresh(hr_account)
    return _account_dict(hr_account)


@app.delete("/api/hr-accounts/{account_id}")
def delete_hr_account(
    account_id: str,
    account: Annotated[HRAccount, Depends(admin_user)],
    db: Annotated[Session, Depends(get_db)],
):
    hr_account = db.get(HRAccount, account_id)
    if hr_account is None or hr_account.is_admin:
        raise HTTPException(status_code=404, detail="HR account not found.")
    deleted_name = hr_account.display_name
    db.execute(update(ActivityLog).where(ActivityLog.actor_id == hr_account.id).values(actor_id=None))
    db.execute(delete(HRLoginSession).where(HRLoginSession.account_id == hr_account.id))
    db.delete(hr_account)
    _log_activity(db, account, "account.deleted", f"Deleted HR account: {deleted_name}.")
    db.commit()
    return {"status": "deleted"}


@app.post("/api/account/session/heartbeat")
def heartbeat_login_session(
    request: Request,
    account: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    session_id = request.state.hr_session_id
    login_session = db.get(HRLoginSession, session_id)
    if login_session is None:
        login_session = HRLoginSession(id=session_id, account_id=account.id, last_seen_at=datetime.now())
        db.add(login_session)
    elif login_session.account_id != account.id:
        raise HTTPException(status_code=401, detail="Your session has expired. Please sign in again.")
    else:
        login_session.last_seen_at = datetime.now()
    db.commit()
    return {"status": "ok"}


@app.post("/api/account/session/logout")
def end_login_session(
    request: Request,
    _: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    db.execute(delete(HRLoginSession).where(HRLoginSession.id == request.state.hr_session_id))
    db.commit()
    return {"status": "ok"}


@app.get("/api/account/profile")
def get_account_profile(account: Annotated[HRAccount, Depends(current_user)]):
    return _account_dict(account)


@app.put("/api/account/profile")
def update_account_profile(
    payload: ProfileUpdateRequest,
    account: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    display_name = payload.display_name.strip()
    email = payload.email.strip().lower()
    if not display_name or len(display_name) > 100:
        raise HTTPException(status_code=422, detail="Display name must contain 1–100 characters.")
    if len(email) > 255 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    existing = db.scalar(select(HRAccount.id).where(func.lower(HRAccount.email) == email, HRAccount.id != account.id))
    if existing:
        raise HTTPException(status_code=409, detail="That email address is already in use.")
    account.display_name = display_name
    account.email = email
    _log_activity(db, account, "account.profile", "Updated HR account profile.")
    db.commit()
    db.refresh(account)
    return _account_dict(account)


@app.put("/api/account/password")
def update_account_password(
    payload: PasswordUpdateRequest,
    account: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if not _verify_password(payload.current_password, account.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if len(payload.new_password) < MIN_PASSWORD_LENGTH or len(payload.new_password) > 1024:
        raise HTTPException(status_code=422, detail=f"New password must contain at least {MIN_PASSWORD_LENGTH} characters.")
    if hmac.compare_digest(payload.current_password, payload.new_password):
        raise HTTPException(status_code=422, detail="Choose a password different from the current password.")
    account.password_hash = _hash_password(payload.new_password)
    account.token_version += 1
    db.execute(delete(HRLoginSession).where(HRLoginSession.account_id == account.id))
    session_id = _start_login_session(db, account)
    _log_activity(db, account, "account.password", "Changed HR account password.")
    db.commit()
    db.refresh(account)
    return {"access_token": _create_token(account, session_id), "token_type": "bearer"}


@app.delete("/api/account")
def delete_account(
    payload: AccountDeleteRequest,
    account: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if not _verify_password(payload.current_password, account.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if account.is_admin and not db.scalar(
        select(HRAccount.id).where(HRAccount.is_admin.is_(True), HRAccount.id != account.id).limit(1)
    ):
        raise HTTPException(status_code=409, detail="The only administrator account cannot be deleted.")

    account_name = account.display_name
    db.execute(update(ActivityLog).where(ActivityLog.actor_id == account.id).values(actor_id=None))
    db.add(ActivityLog(
        actor_id=None,
        event_type="account.deleted",
        summary=f"Deleted HR account: {account_name}.",
    ))
    db.execute(delete(HRLoginSession).where(HRLoginSession.account_id == account.id))
    db.delete(account)
    db.commit()
    return {"status": "deleted"}


@app.get("/api/activity")
def list_activity(
    _: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=100),
):
    records = db.execute(
        select(ActivityLog, HRAccount.display_name, HRAccount.email)
        .outerjoin(HRAccount, HRAccount.id == ActivityLog.actor_id)
        .order_by(ActivityLog.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": record.id, "event_type": record.event_type, "summary": record.summary,
            "created_at": record.created_at.isoformat(), "actor_name": actor_name or "Deleted HR account", "actor_email": actor_email or "",
        }
        for record, actor_name, actor_email in records
    ]


@app.get("/api/resumes/{candidate_id}/activity")
def list_candidate_activity(
    candidate_id: str,
    _: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=100),
):
    if db.get(Candidate, candidate_id) is None:
        raise HTTPException(status_code=404, detail="Candidate profile not found.")
    records = db.execute(
        select(ActivityLog, HRAccount.display_name, HRAccount.email)
        .outerjoin(HRAccount, HRAccount.id == ActivityLog.actor_id)
        .where(ActivityLog.candidate_id == candidate_id)
        .order_by(ActivityLog.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": record.id, "event_type": record.event_type, "summary": record.summary,
            "created_at": record.created_at.isoformat(), "actor_name": actor_name or "Deleted HR account", "actor_email": actor_email or "",
        }
        for record, actor_name, actor_email in records
    ]


@app.get("/api/resumes")
def list_candidates(
    _: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
    q: str = "", location: str = "", preferred_location: str = "", identity_number: str = "", role: str = "",
    exp_min: float | None = None, exp_max: float | None = None,
    status: str = "", date_filter: date | None = Query(default=None, alias="date"),
    month: str = "",
):
    query = select(Candidate)
    if q.strip():
        pattern = f"%{q.strip()}%"
        query = query.where(or_(
            func.lower(Candidate.full_name).like(pattern.lower()),
            func.lower(Candidate.email).like(pattern.lower()),
            func.lower(Candidate.education).like(pattern.lower()),
            func.lower(Candidate.preferred_location).like(pattern.lower()),
            func.lower(Candidate.preferred_location_2).like(pattern.lower()),
            func.lower(Candidate.preferred_location_3).like(pattern.lower()),
            func.lower(Candidate.identity_number).like(pattern.lower()),
            func.lower(Candidate.remarks).like(pattern.lower()),
            func.lower(Candidate.feedback).like(pattern.lower()),
            func.lower(cast(Candidate.skills, String)).like(pattern.lower()),
            func.lower(Candidate.phone).like(pattern.lower()),
            func.lower(Candidate.role).like(pattern.lower()),
        ))
    if location:
        query = query.where(Candidate.current_location == location)
    if preferred_location:
        query = query.where(or_(
            Candidate.preferred_location == preferred_location,
            Candidate.preferred_location_2 == preferred_location,
            Candidate.preferred_location_3 == preferred_location,
        ))
    normalized_identity_number = _normalize_identity_number(identity_number)
    if normalized_identity_number:
        query = query.where(Candidate.identity_number == normalized_identity_number)
    if role:
        query = query.where(Candidate.role == role)
    if exp_min is not None:
        query = query.where(Candidate.experience >= exp_min)
    if exp_max is not None:
        query = query.where(Candidate.experience < exp_max)
    if status in STATUSES:
        query = query.where(Candidate.status == status)
    if date_filter:
        query = query.where(Candidate.profile_date == date_filter)
    if re.fullmatch(r"\d{4}-\d{2}", month):
        year, month_num = map(int, month.split("-"))
        if not 1 <= month_num <= 12:
            raise HTTPException(status_code=422, detail="Enter a valid month.")
        start = date(year, month_num, 1)
        end = date(year + (month_num == 12), 1 if month_num == 12 else month_num + 1, 1)
        query = query.where(Candidate.profile_date >= start, Candidate.profile_date < end)
    rows = db.scalars(query.order_by(Candidate.profile_date.desc(), Candidate.created_at.desc())).all()
    return [_candidate_dict(candidate) for candidate in rows]


@app.get("/api/resumes/export")
def export_candidates(
    account: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
    q: str = "", location: str = "", preferred_location: str = "", identity_number: str = "", role: str = "",
    exp_min: float | None = None, exp_max: float | None = None,
    status: str = "", date_filter: date | None = Query(default=None, alias="date"),
    month: str = "",
):
    candidates = list_candidates(
        account, db, q=q, location=location, preferred_location=preferred_location,
        identity_number=identity_number,
        role=role, exp_min=exp_min, exp_max=exp_max, status=status,
        date_filter=date_filter, month=month,
    )
    columns = [
        ("Name", "full_name"), ("Email", "email"), ("Phone", "phone"), ("Job role", "role"),
        ("Current location", "current_location"), ("Preferred location 1", "preferred_location"),
        ("Preferred location 2", "preferred_location_2"), ("Preferred location 3", "preferred_location_3"),
        ("Experience", "experience"), ("Notice period", "notice_period"), ("Current salary", "current_salary"),
        ("Expected salary", "expected_salary"), ("Education", "education"), ("Skills", "skills"),
        ("Status", "status"), ("Profile date", "profile_date"), ("Remarks", "remarks"), ("Feedback", "feedback"),
    ]
    status_styles = {
        "select": ("10B981", "FFFFFF"),
        "hold": ("F59E0B", "422006"),
        "reject": ("F43F5E", "FFFFFF"),
        "future": ("38BDF8", "082F49"),
    }
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Candidates"
    sheet.append([label for label, _ in columns])
    for cell in sheet[1]:
        cell.fill = PatternFill(fill_type="solid", fgColor="172033")
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(vertical="center")
    status_column = next(index for index, (label, _) in enumerate(columns, start=1) if label == "Status")
    status_labels = {"select": "Select", "hold": "Hold", "reject": "Reject", "future": "Consider in Future"}
    for candidate in candidates:
        row_values = []
        for _, field in columns:
            value = candidate.get(field)
            if field == "profile_date" and value:
                value = date.fromisoformat(value)
            elif field == "status":
                value = status_labels.get(value, value)
            row_values.append(value)
        sheet.append(row_values)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        status_value = candidate.get("status")
        if status_value in status_styles:
            fill_color, font_color = status_styles[status_value]
            status_cell = sheet.cell(row=sheet.max_row, column=status_column)
            status_cell.fill = PatternFill(fill_type="solid", fgColor=fill_color)
            status_cell.font = Font(color=font_color, bold=True)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column_cells in sheet.columns:
        column_letter = column_cells[0].column_letter
        max_width = max(len(str(cell.value or "")) for cell in column_cells)
        sheet.column_dimensions[column_letter].width = min(max(max_width + 2, 14), 40)
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="smarthire-candidates.xlsx"'},
    )


def _normalized_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return digits[-10:] if len(digits) >= 10 else ""


@app.get("/api/resumes/duplicate")
def find_duplicate(
    _: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
    email: str = "",
    phone: str = "",
    exclude_id: str = "",
):
    normalized_email = email.strip().lower()
    normalized_phone = _normalized_phone(phone)
    if not normalized_email and not normalized_phone:
        return None
    if normalized_email:
        candidates = db.scalars(select(Candidate).where(func.lower(Candidate.email) == normalized_email).order_by(Candidate.created_at.desc())).all()
        for candidate in candidates:
            if candidate.id != exclude_id:
                return _candidate_dict(candidate)
    if normalized_phone:
        candidates = db.scalars(select(Candidate).order_by(Candidate.created_at.desc())).all()
        for candidate in candidates:
            if candidate.id != exclude_id and _normalized_phone(candidate.phone) == normalized_phone:
                return _candidate_dict(candidate)
    return None


@app.post("/api/resumes")
async def create_candidate(
    account: Annotated[HRAccount, Depends(current_user)], db: Annotated[Session, Depends(get_db)],
    full_name: Annotated[str, Form()], email: Annotated[str, Form()], phone: Annotated[str, Form()],
    role: Annotated[str, Form()], current_location: Annotated[str, Form()],
    identity_number: Annotated[str, Form()] = "",
    preferred_location: Annotated[str, Form()] = "", experience: Annotated[float, Form()] = 0,
    preferred_location_2: Annotated[str, Form()] = "", preferred_location_3: Annotated[str, Form()] = "",
    notice_period: Annotated[str, Form()] = "", current_salary: Annotated[str, Form()] = "",
    expected_salary: Annotated[str, Form()] = "", education: Annotated[str, Form()] = "",
    skills: Annotated[str, Form()] = "", status: Annotated[str, Form()] = "select",
    profile_date: Annotated[str, Form()] = "", remarks: Annotated[str, Form()] = "",
    feedback: Annotated[str, Form()] = "", file: UploadFile | None = File(default=None),
):
    parsed_date = _validate_profile(full_name, email, phone, role, current_location, experience, education, status, profile_date)
    content, filename, file_type, file_mime, file_size = await _read_attachment(file)
    values = _form_values(full_name, email, phone, role, current_location, preferred_location, preferred_location_2, preferred_location_3, identity_number, experience, notice_period, current_salary, expected_salary, education, skills, status, parsed_date.isoformat(), remarks, feedback)
    _validate_optional_lengths(values)
    _ensure_identity_number_unique(db, values["identity_number"])
    saved_filename = None
    try:
        if filename and content is not None:
            saved_filename = _save_file(content, Path(filename).suffix.lower())
        values["profile_date"] = parsed_date
        candidate = Candidate(**values, file_path=saved_filename, file_name=filename, file_type=file_type, file_mime=file_mime, file_size=file_size)
        db.add(candidate)
        db.flush()
        _log_activity(db, account, "candidate.created", f"Added candidate profile: {candidate.full_name}.", candidate.id)
        db.commit()
        db.refresh(candidate)
        return _candidate_dict(candidate)
    except IntegrityError as exc:
        db.rollback()
        _delete_file(saved_filename)
        raise HTTPException(status_code=409, detail="That PAN/Aadhaar number is already assigned to another candidate.") from exc
    except Exception:
        db.rollback()
        _delete_file(saved_filename)
        raise


@app.put("/api/resumes/{candidate_id}")
async def update_candidate(
    candidate_id: str, account: Annotated[HRAccount, Depends(current_user)], db: Annotated[Session, Depends(get_db)],
    full_name: Annotated[str, Form()], email: Annotated[str, Form()], phone: Annotated[str, Form()],
    role: Annotated[str, Form()], current_location: Annotated[str, Form()],
    identity_number: Annotated[str, Form()] = "",
    preferred_location: Annotated[str, Form()] = "", experience: Annotated[float, Form()] = 0,
    preferred_location_2: Annotated[str, Form()] = "", preferred_location_3: Annotated[str, Form()] = "",
    notice_period: Annotated[str, Form()] = "", current_salary: Annotated[str, Form()] = "",
    expected_salary: Annotated[str, Form()] = "", education: Annotated[str, Form()] = "",
    skills: Annotated[str, Form()] = "", status: Annotated[str, Form()] = "select",
    profile_date: Annotated[str, Form()] = "", remarks: Annotated[str, Form()] = "",
    feedback: Annotated[str, Form()] = "", file: UploadFile | None = File(default=None),
    remove_file: Annotated[bool, Form()] = False,
):
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate profile not found.")
    parsed_date = _validate_profile(full_name, email, phone, role, current_location, experience, education, status, profile_date)
    content, filename, file_type, file_mime, file_size = await _read_attachment(file)
    values = _form_values(full_name, email, phone, role, current_location, preferred_location, preferred_location_2, preferred_location_3, identity_number, experience, notice_period, current_salary, expected_salary, education, skills, status, parsed_date.isoformat(), remarks, feedback)
    _validate_optional_lengths(values)
    _ensure_identity_number_unique(db, values["identity_number"], candidate_id)
    old_path = candidate.file_path
    new_path = None
    try:
        if filename and content is not None:
            new_path = _save_file(content, Path(filename).suffix.lower())
        for field, value in values.items():
            if field == "profile_date":
                value = parsed_date
            setattr(candidate, field, value)
        if new_path:
            candidate.file_path, candidate.file_name, candidate.file_type, candidate.file_mime, candidate.file_size = new_path, filename, file_type, file_mime, file_size
        elif remove_file:
            candidate.file_path = candidate.file_name = candidate.file_type = candidate.file_mime = None
            candidate.file_size = None
        _log_activity(db, account, "candidate.updated", f"Updated candidate profile: {candidate.full_name}.", candidate.id)
        db.commit()
        db.refresh(candidate)
    except IntegrityError as exc:
        db.rollback()
        _delete_file(new_path)
        raise HTTPException(status_code=409, detail="That PAN/Aadhaar number is already assigned to another candidate.") from exc
    except Exception:
        db.rollback()
        _delete_file(new_path)
        raise
    if (new_path or remove_file) and old_path:
        _delete_file(old_path)
    return _candidate_dict(candidate)


@app.post("/api/resumes/bulk-status")
def bulk_update_status(
    payload: BulkStatusRequest,
    account: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    candidate_ids = list(dict.fromkeys(payload.candidate_ids))
    if not candidate_ids or len(candidate_ids) > 200:
        raise HTTPException(status_code=422, detail="Select between 1 and 200 candidate profiles.")
    if payload.status not in STATUSES:
        raise HTTPException(status_code=422, detail="Choose a valid profile status.")
    candidates = db.scalars(select(Candidate).where(Candidate.id.in_(candidate_ids))).all()
    if len(candidates) != len(candidate_ids):
        raise HTTPException(status_code=404, detail="One or more selected candidate profiles could not be found.")
    for candidate in candidates:
        candidate.status = payload.status
        _log_activity(
            db, account, "candidate.status",
            f"Changed status to {payload.status} for {candidate.full_name}.",
            candidate.id,
        )
    db.commit()
    return {"updated": len(candidates), "status": payload.status}


@app.delete("/api/resumes/{candidate_id}")
def delete_candidate(
    candidate_id: str,
    account: Annotated[HRAccount, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate profile not found.")
    file_path = candidate.file_path
    candidate_name = candidate.full_name
    try:
        db.execute(
            update(ActivityLog)
            .where(ActivityLog.candidate_id == candidate.id)
            .values(candidate_id=None)
        )
        _log_activity(db, account, "candidate.deleted", f"Deleted candidate profile: {candidate_name}.")
        db.delete(candidate)
        db.commit()
    except Exception:
        db.rollback()
        raise
    try:
        _delete_file(file_path)
    except HTTPException as exc:
        raise HTTPException(
            status_code=500,
            detail="Candidate profile was deleted, but its attached resume could not be removed.",
        ) from exc
    return {"deleted": True, "id": candidate_id}


@app.get("/api/resumes/{candidate_id}/file")
def get_candidate_file(
    candidate_id: str, _: Annotated[HRAccount, Depends(current_user)], db: Annotated[Session, Depends(get_db)],
    download: bool = False,
):
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate profile not found.")
    if not candidate.file_path:
        raise HTTPException(status_code=404, detail="No resume file is attached.")
    target = _upload_path(candidate.file_path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="The attached resume file is missing.")
    return FileResponse(
        target,
        media_type=candidate.file_mime or "application/octet-stream",
        filename=candidate.file_name or "resume",
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "private, no-store"},
    )


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/{asset:path}", include_in_schema=False)
def static_assets(asset: str):
    target = (STATIC_DIR / asset).resolve()
    if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
        raise HTTPException(status_code=404, detail="Not found.")
    return FileResponse(target, headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=APP_PORT)
