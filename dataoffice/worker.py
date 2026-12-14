"""Durable local job queue. One worker per workspace; expensive parsers have their own limits."""

import os
import random
import threading
import time

import sqlalchemy as sa
from sqlalchemy.exc import OperationalError

from . import db, documents, exports, fixtures, ledger, tabular
from .tabular import Invalid, Profile


def submit(kind, params, actor, *, key=None):
    with db.tx() as c:
        if key and db.exists(c, db.jobs, key):
            return db.one(c, db.jobs, key)
        if (
            c.scalar(
                sa.select(sa.func.count())
                .select_from(db.jobs)
                .where(db.jobs.c.state.in_(["queued", "running"]))
            )
            >= 100
        ):
            raise Invalid("Очередь заполнена")
        item = dict(
            id=key or db.uid(),
            kind=kind,
            params=params,
            actor=actor,
            state="queued",
            progress=0,
            result={},
            error=None,
            created=db.utc(),
            attempts=0,
            next_run=0,
        )
        c.execute(db.jobs.insert().values(**item))
        db.log(c, actor, "queued:" + kind, item["id"])
    return item


def update(job_id, **values):
    with db.tx() as c:
        c.execute(db.jobs.update().where(db.jobs.c.id == job_id).values(**values))


def cancel(key, actor):
    with db.tx() as c:
        job = db.one(c, db.jobs, key)
        if job["state"] != "queued" or job["kind"] == "seed":
            raise Invalid("Отмена возможна только в очереди до начала обработки")
        if actor != "admin" and actor != job["actor"]:
            raise Invalid("Нельзя отменить чужое задание")
        c.execute(db.jobs.update().where(db.jobs.c.id == key).values(state="cancelled"))
        db.log(c, actor, "cancelled", key)
    return {"state": "cancelled"}


def seed(job_id):
    if not db.DEMO:
        raise Invalid("Демо отключено")
    root = db.ROOT / "fixtures"
    fixtures.generate(root)
    update(job_id, progress=10)
    for n in range(1, 21):
        path = root / (f"vendor_{n:02}." + ("xlsx" if n % 2 == 0 else "csv"))
        blob = tabular.save_blob(path.name, path.read_bytes(), "demo")
        tabular.run_table(blob, Profile(), "demo")
        update(job_id, progress=10 + 3 * n)
    for name in ("orders", "bank"):
        path = root / f"{name}.csv"
        blob = tabular.save_blob(path.name, path.read_bytes(), "demo")
        tabular.run_table(blob, Profile(kind=name), "demo")
    for kind, name in [("catalog", "Прайс поставщика"), ("bank", "Банк"), ("orders", "Заказы")]:
        tabular.save_profile(name, Profile(kind=kind), "demo")
    result = ledger.report(ledger.Options(tax_pct="6"), "demo")
    update(job_id, progress=85)
    for group in ("text", "scan", "hard"):
        for path in sorted(root.glob(group + "_*.pdf")):
            blob = tabular.save_blob(path.name, path.read_bytes(), "demo")
            submit("recognize", {"file": blob["id"]}, "demo", key="doc-" + blob["id"])
    return result


def process(job):
    actor, kind, params = job["actor"], job["kind"], job["params"]
    if kind == "seed":
        return seed(job["id"])
    if kind in ("normalize", "recognize"):
        with db.engine.connect() as c:
            blob = db.one(c, db.files, params["file"])
        if kind == "normalize":
            return tabular.run_table(blob, Profile(**params["profile"]), actor)
        return documents.recognize(blob, actor)
    if kind == "reconcile":
        return ledger.reconcile(actor)
    if kind == "report":
        return ledger.report(ledger.Options(**params), actor)
    if kind == "registry":
        return exports.registry(actor)
    if kind == "export":
        with db.engine.connect() as c:
            snapshot = db.one(c, db.reports, params["report"])
        return exports.export(snapshot, params["format"], actor)
    raise Invalid("Неизвестное задание")


def tick():
    with db.tx() as c:
        task = (
            c.execute(
                sa.select(db.jobs)
                .where(db.jobs.c.state == "queued", db.jobs.c.next_run <= time.time())
                .order_by((db.jobs.c.actor == "demo"), db.jobs.c.created, db.jobs.c.id)
                .limit(1)
            )
            .mappings()
            .first()
        )
        if not task:
            return False
        key, attempt = task["id"], task["attempts"] + 1
        c.execute(
            db.jobs.update()
            .where(db.jobs.c.id == key)
            .values(state="running", attempts=attempt, progress=10, error=None)
        )
    try:
        result = process(task)
    except Exception as exc:
        retry = isinstance(exc, (OperationalError, OSError)) and attempt < 3
        message = str(exc) if isinstance(exc, Invalid) else f"Ошибка обработки ({type(exc).__name__})"
        update(
            key,
            state="queued" if retry else "failed",
            error=message,
            next_run=time.time() + 2**attempt + random.random() if retry else 0,
        )
        with db.tx() as c:
            db.log(c, task["actor"], "retry" if retry else "failed", key)
    else:
        update(key, state="done", result=result, progress=100)
    return True


def scan_inbox():
    """Opt-in watch folder. Inputs are never removed or followed through symlinks."""
    folder = db.ROOT / "inbox"
    if folder.is_symlink():
        return
    with db.engine.connect() as c:
        profiles = db.many(c, sa.select(db.profiles).order_by(db.profiles.c.version))
    latest = {row["name"]: row for row in profiles}
    with os.scandir(folder) as items:
        for entry in items:
            name = entry.name.split("__", 1)[0]
            if (
                name not in latest
                or not entry.is_file(follow_symlinks=False)
                or entry.stat(follow_symlinks=False).st_mtime > time.time() - 2
            ):
                continue
            try:
                with os.fdopen(os.open(entry.path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as handle:
                    data = handle.read(tabular.MAX_BYTES + 1)
                blob = tabular.save_blob(entry.name, data, "scheduler")
                params = dict(file=blob["id"], profile=latest[name]["config"])
                submit("normalize", params, "scheduler", key=db.digest(["watch", params]))
            except (OSError, Invalid):
                with db.tx() as c:
                    target = db.digest(entry.name)
                    if not c.scalar(sa.select(db.audit.c.id).where(db.audit.c.target == target)):
                        db.log(c, "scheduler", "inbox_rejected", target)


class Worker:
    def __init__(self):
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True, name="dataoffice-worker")

    def loop(self):
        period, next_scan = int(os.getenv("WATCH_SECONDS", "0")), 0
        while not self.stop.is_set():
            try:
                if period >= 10 and time.monotonic() >= next_scan:
                    next_scan = time.monotonic() + period
                    scan_inbox()
                if not tick():
                    self.stop.wait(0.35)
            except (OperationalError, OSError):
                self.stop.wait(2)

    def start(self):
        if db.DEMO and os.getenv("AUTO_SEED", "1") == "1":
            submit("seed", {}, "demo", key="seed-v1")
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=55)
