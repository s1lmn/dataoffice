"""Same-origin FastAPI application. JSON and a statically exported Next.js workspace."""

import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import sqlalchemy as sa
from argon2.exceptions import VerificationError
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import db, documents, ledger, sheets, tabular, worker
from .tabular import Invalid

WEB = Path(__file__).resolve().parent.parent / "web" / "out"
COOKIE = "dataoffice_sid"
SECURE = os.getenv("SECURE_COOKIE") == "1"
HOUR = 3600
recent = defaultdict(deque)
rate_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app):
    db.migrate()
    queue = worker.Worker()
    app.state.queue = queue
    queue.start()
    try:
        yield
    finally:
        queue.close()


app = FastAPI(
    title="DataOffice",
    version=db.VERSION,
    lifespan=lifespan,
    description="Local reconciliation workspace. Login via POST /login with X-DataOffice: 1. "
    "Use returned csrf in X-CSRF-Token and retain the session cookie for mutations.",
    docs_url=None,
    redoc_url=None,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


def limited(key, cap):
    with rate_lock:
        bucket = recent[key]
        now = time.monotonic()
        while bucket and now - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= cap:
            return True
        bucket.append(now)
    return False


def error(status, detail):
    return JSONResponse({"detail": detail}, status_code=status)


@app.middleware("http")
async def boundaries(req: Request, call_next):
    addr = req.client.host if req.client else "local"
    if limited((addr, "requests"), 560) or (req.url.path == "/login" and limited((addr, "login"), 20)):
        response = error(429, "Слишком много запросов, повторите через минуту")
        response.headers["Retry-After"] = "60"
        return response
    if req.method not in ("GET", "HEAD"):
        size = req.headers.get("content-length", "")
        limit = tabular.MAX_BYTES + 32_768 if req.url.path == "/imports" else 65_536
        if (
            not size.isdigit()
            or len(size) > 10
            or int(size) > limit
            or "transfer-encoding" in req.headers
        ):
            return error(413, "Недопустимый размер запроса")
        origin = req.headers.get("origin")
        if origin and origin != f"{req.url.scheme}://{req.headers.get('host')}":
            return error(403, "Внешний источник запрещён")
        if req.url.path == "/login" and req.headers.get("x-dataoffice") != "1":
            return error(403, "Недопустимый запрос входа")
    response = await call_next(req)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    if not req.url.path.startswith("/_next/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Invalid)
async def invalid(req, exc):
    return error(422, str(exc))


@app.exception_handler(LookupError)
async def missing(req, exc):
    return error(404, "Запись не найдена")


@app.exception_handler(RequestValidationError)
async def validation(req, exc):
    return error(422, "Проверьте формат полей и обязательные значения")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    role: Literal["admin", "operator", "viewer"]
    password: str = Field(min_length=1, max_length=256)


def csrf(raw):
    return db.digest(["csrf", raw])


def access(*roles):
    def check(req: Request):
        raw = req.cookies.get(COOKIE, "")
        with db.engine.connect() as c:
            session = (
                c.execute(
                    sa.select(db.sessions).where(
                        db.sessions.c.id == db.digest(raw.encode()), db.sessions.c.expires > time.time()
                    )
                )
                .mappings()
                .first()
                if raw
                else None
            )
        if not session:
            raise HTTPException(401, "Сначала войдите в рабочую область")
        if roles and session["role"] not in roles:
            raise HTTPException(403, "У роли недостаточно прав")
        if req.method not in ("GET", "HEAD") and not secrets.compare_digest(
            csrf(raw), req.headers.get("x-csrf-token", "")
        ):
            raise HTTPException(403, "Неверная защита запроса, обновите страницу")
        return session["role"]

    return Depends(check)


Read = Annotated[str, access()]
Edit = Annotated[str, access("admin", "operator")]
Admin = Annotated[str, access("admin")]
Key = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]


@app.get("/health")
def health():
    return {"ok": app.state.queue.thread.is_alive(), "demo": db.DEMO, "version": db.VERSION}


@app.post("/login")
def login(data: Login, response: Response):
    with db.engine.connect() as c:
        password = db.one(c, db.users, data.role)["password"]
    try:
        db.PASSWORDS.verify(password, data.password)
    except VerificationError as exc:
        raise HTTPException(401, "Неверная роль или пароль") from exc
    raw = secrets.token_urlsafe(32)
    with db.tx() as c:
        c.execute(db.sessions.delete().where(db.sessions.c.expires <= time.time()))
        c.execute(
            db.sessions.insert().values(
                id=db.digest(raw.encode()), role=data.role, expires=time.time() + 8 * HOUR
            )
        )
        db.log(c, data.role, "login")
    response.set_cookie(COOKIE, raw, max_age=8 * HOUR, httponly=True, secure=SECURE, samesite="strict")
    return {"role": data.role, "csrf": csrf(raw), "demo": db.DEMO}


@app.get("/session")
def who(req: Request, role: Read):
    return {"role": role, "csrf": csrf(req.cookies[COOKIE]), "demo": db.DEMO}


@app.post("/logout")
def logout(req: Request, response: Response, role: Read):
    with db.tx() as c:
        c.execute(db.sessions.delete().where(db.sessions.c.id == db.digest(req.cookies[COOKIE].encode())))
        db.log(c, role, "logout")
    response.delete_cookie(COOKIE, httponly=True, secure=SECURE, samesite="strict")
    return {"ok": True}


def fetch(entity, key):
    with db.engine.connect() as c:
        return db.one(c, entity, key)


def enqueue(kind, params, role):
    job = worker.submit(kind, params, role)
    return {"job": job["id"], "state": job["state"]}


@app.get("/jobs/{key}")
def job_status(key: str, role: Read):
    job = fetch(db.jobs, key)
    job.pop("params")
    if role == "viewer":
        job.pop("result")
    return job


@app.post("/jobs/{key}/cancel")
def cancel_job(key: str, role: Edit):
    return worker.cancel(key, role)


@app.get("/workspace")
def overview(role: Read):
    with db.engine.connect() as c:
        kinds = dict(
            c.execute(sa.select(db.records.c.kind, sa.func.count()).group_by(db.records.c.kind)).all()
        )
        counts = dict(
            c.execute(sa.select(db.matches.c.state, sa.func.count()).group_by(db.matches.c.state)).all()
        )
        batch_rows = db.many(c, sa.select(db.batches).order_by(db.batches.c.created.desc()))
        files = db.many(c, sa.select(db.files).order_by(db.files.c.created.desc()))
        profiles = db.many(c, sa.select(db.profiles).order_by(db.profiles.c.created.desc()))
        docs = db.many(
            c,
            sa.select(db.docs.c.id, db.docs.c.engine, db.docs.c.confirmed, db.files.c.name)
            .join(db.files)
            .order_by(db.files.c.name),
        )
        jobs = db.many(
            c,
            sa.select(
                db.jobs.c.id,
                db.jobs.c.state,
                db.jobs.c.kind,
                db.jobs.c.error,
                db.jobs.c.progress,
                db.jobs.c.created,
                db.jobs.c.actor,
            )
            .order_by(db.jobs.c.created.desc())
            .limit(120),
        )
        reports = db.many(
            c,
            sa.select(
                db.reports.c.id,
                db.reports.c.created,
                db.reports.c.options,
                db.reports.c.result["summary"].label("summary"),
            )
            .order_by(db.reports.c.created.desc())
            .limit(25),
        )
        events = db.many(c, sa.select(db.audit).order_by(db.audit.c.at.desc()).limit(25))
        opts = {
            key: list(
                c.scalars(
                    sa.select(field)
                    .distinct()
                    .where(db.records.c.kind == "orders")
                    .order_by(field)
                    .limit(300)
                )
            )
            for key, field in [("products", db.records.c.product), ("parties", db.records.c.party)]
        }
    return dict(
        role=role,
        kinds=kinds,
        counts=counts,
        files=files,
        profiles=profiles,
        docs=docs,
        batches=batch_rows,
        jobs=jobs,
        reports=reports,
        events=events,
        options=opts,
        currencies=sorted(tabular.CURRENCIES),
        sheets="Adapter unverified" if sheets.enabled() else "Simulator",
        watch=int(os.getenv("WATCH_SECONDS", "0")),
        demo=db.DEMO,
    )


@app.post("/imports", status_code=201)
def upload(file: UploadFile, role: Edit):
    item = tabular.save_blob(file.filename, file.file.read(tabular.MAX_BYTES + 1), role)
    if item["ext"] in tabular.MEDIA:
        with db.engine.connect() as c:
            if db.exists(c, db.docs, item["id"]):
                return item | {"document": item["id"]}
        return item | enqueue("recognize", {"file": item["id"]}, role)
    return item


@app.delete("/imports/{key}")
def remove_unprocessed(key: Key, role: Admin):
    with db.tx() as c:
        db.one(c, db.files, key)
        busy = c.scalar(
            sa.select(db.jobs.c.id).where(
                db.jobs.c.state.in_(["queued", "running"]), db.jobs.c.params["file"].as_string() == key
            )
        )
        if (
            busy
            or db.exists(c, db.docs, key)
            or c.scalar(sa.select(db.batches.c.id).where(db.batches.c.file_id == key))
        ):
            raise Invalid("Нельзя удалить источник обработанных или ожидающих данных")
        c.execute(db.files.delete().where(db.files.c.id == key))
        db.log(c, role, "delete_unprocessed", key)
        (db.ROOT / "blobs" / key).unlink(missing_ok=True)
    return {"deleted": True}


class Mapping(Input):
    file: Key
    profile: tabular.Profile


@app.post("/mappings/preview")
def preview(data: Mapping, role: Edit):
    return tabular.preview(fetch(db.files, data.file), data.profile)


class NamedProfile(Input):
    name: ShortText
    profile: tabular.Profile


@app.post("/profiles")
def save_profile(data: NamedProfile, role: Edit):
    return tabular.save_profile(data.name, data.profile, role)


@app.post("/imports/{key}/run", status_code=202)
def run_import(key: Key, profile: tabular.Profile, role: Edit):
    if fetch(db.files, key)["ext"] not in tabular.TABLES:
        raise Invalid("Ожидается табличный файл")
    return enqueue("normalize", {"file": key, "profile": profile.model_dump()}, role)


@app.get("/issues")
def issue_list(
    role: Read,
    resolved: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(150, ge=1, le=300),
):
    with db.engine.connect() as c:
        return db.many(
            c,
            sa.select(
                db.issues,
                db.rows.c.line,
                db.rows.c.sheet,
                db.rows.c.raw,
                db.files.c.name,
                db.batches.c.kind,
            )
            .select_from(db.issues)
            .join(db.rows)
            .join(db.batches)
            .join(db.files)
            .where(db.issues.c.resolved == resolved)
            .order_by(db.files.c.name, db.rows.c.line)
            .offset(offset)
            .limit(limit),
        )


class Correction(Input):
    changes: dict[str, Annotated[str, StringConstraints(max_length=512, pattern=r"^[^\x00-\x1f]*$")]] = (
        Field(min_length=1, max_length=40)
    )


@app.post("/issues/{key}/correct")
def correct(key: Key, data: Correction, role: Edit):
    return tabular.correct_issue(key, data.changes, role)


def trail(c, key):
    return db.many(c, sa.select(db.reviews).where(db.reviews.c.target == key).order_by(db.reviews.c.at))


@app.get("/sources/{key}")
def source(key: Key, role: Read):
    with db.engine.connect() as c:
        row = db.one(c, db.rows, key)
        batch = db.one(c, db.batches, row["batch"])
        ready = db.one(c, db.records, key) if db.exists(c, db.records, key) else None
        return dict(
            row=row,
            batch=batch,
            file=db.one(c, db.files, batch["file_id"]),
            normalized=ready,
            reviews=trail(c, key),
        )


@app.get("/documents/{key}")
def get_document(key: Key, role: Read):
    with db.engine.connect() as c:
        return db.one(c, db.docs, key) | {
            "reviews": trail(c, key),
            "name": db.one(c, db.files, key)["name"],
        }


@app.get("/documents/{key}/pages/{page}")
def get_preview(key: Key, page: int, role: Read):
    if not 1 <= page <= fetch(db.docs, key)["pages"]:
        raise HTTPException(404)
    return FileResponse(db.ROOT / "preview" / key / f"{page}.png", media_type="image/png")


class Review(Input):
    version: int = Field(ge=1)
    values: dict[str, Annotated[str, StringConstraints(max_length=2048)]] = Field(max_length=6)
    confirm: bool = False
    reason: ShortText


@app.post("/documents/{key}/review")
def review(key: Key, data: Review, role: Edit):
    return documents.review(key, actor=role, **data.model_dump())


@app.post("/reconciliations", status_code=202)
def reconcile(role: Edit):
    return enqueue("reconcile", {}, role)


@app.get("/matches")
def matches(
    role: Read,
    state: str = "",
    query: str = Query("", max_length=64),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    stmt = sa.select(
        db.matches,
        db.records.c.code,
        db.records.c.day,
        db.records.c.party,
        db.records.c.currency,
        db.records.c.amount,
        db.records.c.product,
    ).join(db.records)
    if state == "confirmed":
        stmt = stmt.where(db.matches.c.state.in_(["matched", "manual"]))
    elif state:
        stmt = stmt.where(db.matches.c.state == state)
    if query:
        stmt = stmt.where(db.records.c.code.icontains(query, autoescape=True))
    with db.engine.connect() as c:
        return db.many(c, stmt.order_by(db.records.c.code).limit(limit).offset(offset))


@app.get("/matches/{key}")
def match(key: Key, role: Read):
    with db.engine.connect() as c:
        item = db.one(c, db.matches, key)
        free = db.many(
            c,
            sa.select(db.records)
            .outerjoin(db.allocs, db.records.c.id == db.allocs.c.tx_id)
            .where(db.records.c.kind == "bank", db.allocs.c.id.is_(None))
            .order_by(db.records.c.day)
            .limit(500),
        )
        return item | dict(
            order=db.one(c, db.records, key),
            free=free,
            reviews=trail(c, key),
            transactions=[db.one(c, db.records, i) for i in item["tx_ids"]],
        )


class Approval(Input):
    version: int = Field(ge=1)
    tx_ids: list[Key] = Field(max_length=100)
    reject: bool = False
    reason: ShortText


@app.post("/matches/{key}/approve")
def approve(key: Key, data: Approval, role: Admin):
    return ledger.approve(key, actor=role, **data.model_dump())


@app.post("/reports", status_code=202)
def generate_report(options: ledger.Options, role: Edit):
    return enqueue("report", options.model_dump(mode="json"), role)


@app.get("/reports/{key}")
def report(key: Key, role: Read):
    return fetch(db.reports, key)


@app.get("/reports/{key}/compare/{other}")
def compare(key: Key, other: Key, role: Read):
    return ledger.compare(fetch(db.reports, key), fetch(db.reports, other))


@app.get("/reports/{key}/changes/{other}")
def changes(
    key: Key, other: Key, role: Read, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)
):
    return ledger.changes(fetch(db.reports, key), fetch(db.reports, other), offset, limit)


class Export(Input):
    report: Key | None = None
    format: Literal["xlsx", "csv", "registry"]


@app.post("/exports", status_code=202)
def request_export(data: Export, role: Edit):
    if data.format == "registry":
        return enqueue("registry", {}, role)
    if not data.report:
        raise Invalid("Выберите снимок отчёта")
    fetch(db.reports, data.report)
    return enqueue("export", data.model_dump(), role)


@app.get("/exports/{name}")
def download(name: str, role: Edit):
    if not re.fullmatch(r"[0-9a-f]{64}\.(?:xlsx|csv)", name):
        raise HTTPException(404)
    path = db.ROOT / "exports" / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, filename=f"DataOffice-{name[:10]}{path.suffix}")


class Sheet(Input):
    report: Key


class Commit(Sheet):
    confirmation: str = Field(min_length=12, max_length=12)


@app.post("/sheets/preview")
def sheet_preview(data: Sheet, role: Edit):
    return sheets.preview(fetch(db.reports, data.report))


@app.post("/sheets/commit")
def sheet_commit(data: Commit, role: Admin):
    return sheets.commit(fetch(db.reports, data.report), data.confirmation, role)


if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="workspace")
