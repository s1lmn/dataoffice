"""Single-tenant persistence. All write transactions are serialized in the single ASGI process."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa
from argon2 import PasswordHasher

VERSION = "1.0"
ROOT = Path(os.environ.get("DATAOFFICE_HOME", ".state")).resolve()
DATABASE = os.getenv("DATABASE_URL") or f"sqlite:///{ROOT / 'demo.db'}"
DEMO = os.getenv("DEMO", "1") == "1"
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
ROLES = ("admin", "operator", "viewer")
engine = sa.create_engine(DATABASE, pool_pre_ping=True, hide_parameters=True)
_lock = threading.RLock()
meta = sa.MetaData()
C, S, Int, J = sa.Column, sa.String, sa.Integer, sa.JSON
D = sa.Numeric(18, 2)


def utc():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def uid():
    return uuid4().hex


def digest(data):
    if not isinstance(data, bytes):
        data = json.dumps(
            data, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")
        ).encode()
    return hashlib.sha256(data).hexdigest()


def table(name, *fields):
    return sa.Table(name, meta, C("id", S, primary_key=True), *fields)


def fk(name, ref, **kw):
    return C(name, S, sa.ForeignKey(f"{ref}.id"), nullable=False, **kw)


revision = table("schema_revision", C("created", S), C("mode", S))
users = table("app_user", C("password", S))
sessions = table("auth_session", fk("role", "app_user"), C("expires", sa.Float))
audit = table("audit", C("actor", S), C("event", S), C("target", S), C("at", S))
files = table("file_blob", C("name", S), C("ext", S), C("size", Int), C("created", S))
profiles = table(
    "mapping_profile",
    C("name", S),
    C("version", Int),
    C("config", J),
    C("created", S),
    sa.UniqueConstraint("name", "version"),
)
batches = table(
    "import_batch",
    fk("file_id", "file_blob"),
    C("profile", J),
    C("rules", S),
    C("kind", S),
    C("state", S),
    C("good", Int),
    C("bad", Int),
    C("created", S),
)
rows = table(
    "source_row", fk("batch", "import_batch", index=True), C("sheet", S), C("line", Int), C("raw", J)
)
records = table(
    "normalized_record",
    fk("source", "source_row", unique=True),
    C("kind", S, index=True),
    C("code", S),
    C("day", S),
    C("currency", S),
    C("amount", D),
    C("cost", D),
    C("fee", D),
    C("product", S),
    C("party", S),
    C("reference", S),
    C("direction", S),
    sa.UniqueConstraint("kind", "code"),
)
issues = table(
    "quality_issue", fk("source", "source_row", unique=True), C("errors", J), C("resolved", sa.Boolean)
)
docs = table(
    "document",
    fk("file_id", "file_blob", unique=True),
    C("pages", Int),
    C("engine", S),
    C("fields", J),
    C("confirmed", sa.Boolean),
    C("version", Int),
)
reviews = table(
    "review_action",
    C("target", S, index=True),
    C("actor", S),
    C("before", J),
    C("after", J),
    C("reason", S),
    C("at", S),
)
matches = table(
    "match_candidate",
    fk("order_id", "normalized_record", unique=True),
    C("tx_ids", J),
    C("state", S),
    C("reason", S),
    C("paid", D),
    C("refunds", D),
    C("version", Int),
)
# Evidence reviewed at the last human decision. Added without rewriting old snapshots.
basis = table("decision_basis", fk("order_id", "normalized_record", unique=True), C("seen", J))
allocs = table(
    "allocation",
    fk("tx_id", "normalized_record", unique=True),
    fk("match_id", "match_candidate", index=True),
    C("amount", D),
    sa.CheckConstraint("amount > 0"),
)
reports = table("report_snapshot", C("options", J), C("result", J), C("inputs", J), C("created", S))
jobs = table(
    "job",
    C("kind", S),
    C("params", J),
    C("actor", S),
    C("state", S),
    C("progress", Int),
    C("result", J),
    C("error", S),
    C("created", S),
    C("attempts", Int),
    C("next_run", sa.Float),
)
simulator = table("simulated_sheet", C("cells", J))


if engine.dialect.name == "sqlite":

    @sa.event.listens_for(engine, "connect")
    def pragmas(dbapi, _):
        dbapi.execute("PRAGMA foreign_keys = ON")
        dbapi.execute("PRAGMA busy_timeout = 10000")
        dbapi.execute("PRAGMA journal_mode = WAL")


@contextmanager
def tx():
    """One writer; always use this context for state changes, not for expensive parsing."""
    with _lock, engine.begin() as c:
        yield c


def log(c, actor, event, target=""):
    c.execute(audit.insert().values(id=uid(), actor=actor, event=event, target=target, at=utc()))


def history(c, target, actor, before, after, reason):
    c.execute(
        reviews.insert().values(
            id=uid(), actor=actor, target=target, before=before, after=after, reason=reason, at=utc()
        )
    )
    log(c, actor, "review", target)


def one(c, entity, key):
    item = c.execute(sa.select(entity).where(entity.c.id == key)).mappings().first()
    if item is None:
        raise LookupError("Запись не найдена")
    return dict(item)


def many(c, stmt):
    return [dict(row) for row in c.execute(stmt).mappings()]


def exists(c, entity, key):
    return c.scalar(sa.select(entity.c.id).where(entity.c.id == key)) is not None


def migrate():
    for name in ("blobs", "preview", "exports", "inbox", "fixtures"):
        (ROOT / name).mkdir(parents=True, exist_ok=True, mode=0o700)
    with tx() as c:
        meta.create_all(c)
        mode = "demo" if DEMO else "local"
        if not exists(c, revision, "001"):
            c.execute(revision.insert().values(id="001", created=utc(), mode=mode))
        if one(c, revision, "001")["mode"] != mode:
            raise RuntimeError("Use a separate data directory and database for DEMO=0")
        for role in ROLES:
            if not exists(c, users, role):
                password = os.getenv(f"{role.upper()}_PASSWORD", "demo-" + role if DEMO else "")
                if not DEMO and (len(password) < 14 or password.startswith("demo-")):
                    raise RuntimeError(f"Set a strong {role.upper()}_PASSWORD")
                c.execute(users.insert().values(id=role, password=PASSWORDS.hash(password)))
        c.execute(jobs.update().where(jobs.c.state == "running").values(state="queued"))
