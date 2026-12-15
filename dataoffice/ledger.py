"""Reconcile only inside a currency. No money is moved: allocations are internal evidence."""

from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import db
from .tabular import CURRENCIES, Invalid, insert_many

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str = "RUB"
    start: date | None = None
    end: date | None = None
    product: str = Field("", max_length=512)
    party: str = Field("", max_length=512)
    tax_pct: Decimal = Field(Decimal(0), ge=0, le=100, decimal_places=2)
    fee_mode: Literal["recorded", "scenario"] = "recorded"
    acquiring_pct: Decimal = Field(Decimal(0), ge=0, le=100, decimal_places=2)

    @model_validator(mode="after")
    def validate_period(self):
        if self.start and self.end and self.start > self.end:
            raise ValueError("Начало периода позже окончания")
        if self.currency not in CURRENCIES:
            raise ValueError("Недопустимая валюта")
        return self


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def sums(entries):
    gross = sum((t["amount"] for t in entries if t["direction"] == "payment"), ZERO)
    refund = sum((t["amount"] for t in entries if t["direction"] == "refund"), ZERO)
    return gross, refund


def classify(order, entries):
    gross, refunded = sums(entries)
    if not entries:
        return "unmatched", "Нет операций с таким номером"
    if any(t["currency"] != order["currency"] for t in entries):
        return "ambiguous", "Разные валюты"
    if gross > order["amount"] or refunded > gross:
        return "ambiguous", "Переплата или возврат больше оплаты"
    for t in entries:
        delta = (date.fromisoformat(t["day"]) - date.fromisoformat(order["day"])).days
        if not 0 <= delta <= (90 if t["direction"] == "refund" else 7):
            return "ambiguous", "Дата вне окна сверки"
    if gross < order["amount"]:
        return "partial", "Не хватает оплаты"
    if refunded:
        return "matched", "Оплата с возвратом"
    return "matched", "Несколько платежей" if len(entries) > 1 else "Точное совпадение"


def allocations(match_id, entries):
    result = []
    for t in entries:
        # Allocate a whole transaction at most once. Splitting one payment across orders is refused.
        amount = t["amount"]
        if amount <= 0 or t["kind"] != "bank":
            raise Invalid("Недоступная сумма операции")
        result.append(dict(id=t["id"], tx_id=t["id"], match_id=match_id, amount=amount))
    return result


def register(c, kind):
    return db.many(c, sa.select(db.records).where(db.records.c.kind == kind).order_by(db.records.c.code))


HELD_STATES = ("manual", "rejected", "review")


def refresh_review(c, current, order, related, reserved, previous_ids):
    """Reopen frozen decisions, but never silently add new money to an approved order.

    Held allocations remain reserved. The reviewer sees their own previously assigned
    payments (even if their bank reference was wrong), plus currently available rows
    with this reference. A repeated rebuild must not add another history event.
    """
    if current["state"] != "review" and not any(t["id"] not in previous_ids for t in related):
        return
    entries = sorted([*reserved, *related], key=lambda t: t["code"])
    ids = [t["id"] for t in entries]
    if current["state"] == "review" and ids == current["tx_ids"]:
        return
    reason = "После решения изменились операции. Заказ исключён из нового отчёта до повторной проверки."
    mixed = any(t["currency"] != order["currency"] for t in entries)
    paid, refunds = sums(entries) if not mixed else (None, None)
    change = {"state": "review", "tx_ids": ids, "version": current["version"] + 1}
    c.execute(
        db.matches.update()
        .where(db.matches.c.id == order["id"])
        .values(**change, reason=reason, paid=paid, refunds=refunds)
    )
    db.history(c, order["id"], "system", {k: current[k] for k in change}, change, reason)


def rebuild(c):
    orders, bank = register(c, "orders"), register(c, "bank")
    prior = {row["id"]: row for row in db.many(c, sa.select(db.matches))}
    frozen = {k for k, row in prior.items() if row["state"] in HELD_STATES}
    seen = {key: set(ids) for key, ids in c.execute(sa.select(db.basis.c.id, db.basis.c.seen))}
    allocated = dict(
        c.execute(
            sa.select(db.allocs.c.tx_id, db.allocs.c.match_id)
            .join(db.matches)
            .where(db.matches.c.state.in_(HELD_STATES))
        ).all()
    )
    refs, reserved = defaultdict(list), defaultdict(list)
    for t in bank:
        if t["id"] in allocated:
            reserved[allocated[t["id"]]].append(t)
        else:
            refs[t["reference"]].append(t)
    auto = db.matches.c.state.notin_(HELD_STATES)
    c.execute(db.allocs.delete().where(db.allocs.c.match_id.in_(sa.select(db.matches.c.id).where(auto))))
    c.execute(db.matches.delete().where(auto))
    candidates, confirmed = [], []
    for order in orders:
        mid = order["id"]
        if mid in frozen:
            # Legacy decisions have no baseline; reopen if any free row is unaccounted for.
            refresh_review(c, prior[mid], order, refs[order["code"]], reserved[mid], seen.get(mid, set()))
            continue
        entries = refs[order["code"]]
        state, reason = classify(order, entries)
        gross, refunded = sums(entries)
        previous = prior.get(mid, {})
        ids = [t["id"] for t in entries]
        version = previous.get("version", 0) + int(previous.get("tx_ids") != ids)
        mixed = any(t["currency"] != order["currency"] for t in entries)
        candidates.append(
            dict(
                id=mid,
                order_id=mid,
                tx_ids=ids,
                state=state,
                reason=reason,
                paid=None if mixed else gross,
                refunds=None if mixed else refunded,
                version=version,
            )
        )
        if state == "matched":
            confirmed.extend(allocations(mid, entries))
    insert_many(c, db.matches, candidates)
    insert_many(c, db.allocs, confirmed)
    return {
        state: count
        for state, count in c.execute(
            sa.select(db.matches.c.state, sa.func.count()).group_by(db.matches.c.state)
        )
    }


def reconcile(actor):
    with db.tx() as c:
        counts = rebuild(c)
        db.log(c, actor, "reconcile")
        return counts


def approve(key, version, tx_ids, reason, reject, actor):
    with db.tx() as c:
        # Bank imports may have completed while a review dialog was open.
        rebuild(c)
        current = db.one(c, db.matches, key)
        order = db.one(c, db.records, current["order_id"])
        if current["version"] != version:
            raise Invalid("Сверка изменилась, запустите «Сверить заново» и откройте заказ ещё раз")
        if len(set(tx_ids)) != len(tx_ids):
            raise Invalid("Одна операция указана дважды")
        ids = [] if reject else tx_ids
        entries = [db.one(c, db.records, k) for k in ids]
        gross, refunds = sums(entries)
        # Remember only available evidence; a payment released by another reviewer
        # can become relevant later and must then trigger another review.
        seen = list(
            c.scalars(
                sa.select(db.records.c.id)
                .outerjoin(db.allocs, db.allocs.c.tx_id == db.records.c.id)
                .where(
                    db.records.c.kind == "bank",
                    db.records.c.reference == order["code"],
                    sa.or_(db.allocs.c.match_id.is_(None), db.allocs.c.match_id == key),
                )
                .order_by(db.records.c.code)
            )
        )
        if not reject:
            # This applies to every decision, including edits and an approval after
            # rejection. A same-currency refund cannot disappear by unticking it.
            missing = set(seen) - set(ids)
            if missing and c.scalar(
                sa.select(db.records.c.id).where(
                    db.records.c.id.in_(missing),
                    db.records.c.direction == "refund",
                    db.records.c.currency == order["currency"],
                )
            ):
                raise Invalid("Включите возврат или исключите заказ до уточнения")
            if any(t["kind"] != "bank" or t["currency"] != order["currency"] for t in entries):
                raise Invalid("Выберите банковские операции той же валюты")
            if gross != order["amount"] or refunds > gross:
                raise Invalid("Сумма оплат не равна заказу или возврат превышает оплату")
            if c.scalar(
                sa.select(db.allocs.c.id).where(db.allocs.c.tx_id.in_(ids), db.allocs.c.match_id != key)
            ):
                raise Invalid("Операция уже распределена")
        state = "rejected" if reject else "manual"
        c.execute(db.basis.delete().where(db.basis.c.id == key))
        c.execute(db.basis.insert().values(id=key, order_id=key, seen=seen))
        c.execute(db.allocs.delete().where(db.allocs.c.match_id == key))
        c.execute(
            db.matches.update()
            .where(db.matches.c.id == key)
            .values(
                state=state, reason=reason, tx_ids=ids, version=version + 1, paid=gross, refunds=refunds
            )
        )
        insert_many(c, db.allocs, allocations(key, entries))
        db.history(
            c,
            key,
            actor,
            {"state": current["state"], "tx_ids": current["tx_ids"]},
            {"state": state, "tx_ids": ids, "seen": seen},
            reason,
        )
        rebuild(c)
        return db.one(c, db.matches, key)


def check_order(row, opt):
    return (
        row["currency"] == opt.currency
        and (not opt.product or row["product"] == opt.product)
        and (not opt.party or row["party"] == opt.party)
        and (not opt.start or row["day"] >= opt.start.isoformat())
        and (not opt.end or row["day"] <= opt.end.isoformat())
    )


def origins(c):
    stmt = (
        sa.select(
            db.rows.c.id,
            db.rows.c.sheet,
            db.rows.c.line,
            db.files.c.name,
            db.files.c.id.label("hash"),
            db.batches.c.id.label("batch"),
        )
        .select_from(db.rows)
        .join(db.batches)
        .join(db.files)
        .where(db.batches.c.kind.in_(["orders", "bank"]))
    )
    return {row["id"]: row for row in db.many(c, stmt)}


def loc(source):
    return f"{source['name']} · {source['sheet']}:{source['line']}"


def snapshot(c, options: Options):
    rebuild(c)
    order_list = [o for o in register(c, "orders") if check_order(o, options)]
    bank = {t["id"]: t for t in register(c, "bank")}
    matches = {m["order_id"]: m for m in db.many(c, sa.select(db.matches))}
    sources = origins(c)
    entries, exceptions, transactions = [], [], []
    included, used = set(), set()
    for order in order_list:
        m = matches[order["id"]]
        source = sources[order["source"]]
        included.add(source["id"])
        if m["state"] not in ("matched", "manual"):
            exceptions.append(
                dict(
                    code=order["code"],
                    status=m["state"],
                    reason=m["reason"],
                    source=loc(source),
                    id=source["id"],
                )
            )
            continue
        tx_list = [bank[t] for t in m["tx_ids"]]
        gross, refunds = sums(tx_list)
        recorded = sum((t["fee"] for t in tx_list), ZERO)
        fee = recorded if options.fee_mode == "recorded" else money(gross * options.acquiring_pct / 100)
        net = gross - refunds
        tax = money(net * options.tax_pct / 100)
        profit = net - order["cost"] - fee - tax
        for t in tx_list:
            if t["id"] in used:
                raise Invalid("Повтор операции в отчёте")
            used.add(t["id"])
            included.add(t["source"])
            transactions.append(
                dict(
                    order=order["code"],
                    code=t["code"],
                    day=t["day"],
                    direction=t["direction"],
                    currency=t["currency"],
                    amount=str(t["amount"]),
                    fee=str(t["fee"]),
                    id=t["source"],
                    source=loc(sources[t["source"]]),
                )
            )
        entries.append(
            dict(
                code=order["code"],
                day=order["day"],
                product=order["product"],
                party=order["party"],
                currency=order["currency"],
                gross=str(gross),
                refunds=str(refunds),
                net=str(net),
                cost=str(order["cost"]),
                fee=str(fee),
                recorded=str(recorded),
                tax=str(tax),
                profit=str(profit),
                status=m["state"],
                source=loc(source),
                id=source["id"],
            )
        )
    allocated = set(c.scalars(sa.select(db.allocs.c.tx_id)))
    codes = {o["code"] for o in order_list}
    for t in bank.values():
        if t["id"] in allocated or t["currency"] != options.currency:
            continue
        if (options.party or options.product or options.start or options.end) and t[
            "reference"
        ] not in codes:
            continue
        included.add(t["source"])
        exceptions.append(
            dict(
                code=t["code"],
                status="unallocated",
                reason="Операция не распределена",
                source=loc(sources[t["source"]]),
                id=t["source"],
            )
        )
    totals = {
        k: sum((Decimal(e[k]) for e in entries), ZERO)
        for k in ("gross", "refunds", "net", "cost", "fee", "recorded", "tax", "profit")
    }
    margin = str(money(100 * totals["profit"] / totals["net"])) if totals["net"] else None
    summary = {k: str(v) for k, v in totals.items()}
    summary.update(
        margin=margin, count=len(entries), currency=options.currency, exceptions=len(exceptions)
    )
    result = dict(
        summary=summary,
        entries=entries,
        exceptions=exceptions,
        transactions=transactions,
        sources=[sources[key] for key in sorted(included)],
    )
    versions = db.many(
        c,
        sa.select(db.batches.c.id, db.batches.c.file_id, db.batches.c.profile)
        .where(db.batches.c.kind.in_(["orders", "bank"]))
        .order_by(db.batches.c.id),
    )
    return result, {"rules": db.VERSION, "batches": versions, "result_hash": db.digest(result)}


def report(options, actor):
    with db.tx() as c:
        results, inputs = snapshot(c, options)
        params = options.model_dump(mode="json")
        rid = db.digest([inputs, params])
        if not db.exists(c, db.reports, rid):
            c.execute(
                db.reports.insert().values(
                    id=rid, options=params, result=results, inputs=inputs, created=db.utc()
                )
            )
            db.log(c, actor, "report", rid)
        return {"report": rid, "summary": results["summary"]}


def compare(first, second):
    a, b = (x["result"]["summary"] for x in (first, second))
    if a["currency"] != b["currency"]:
        raise Invalid("Сравнение разных валют без курса запрещено")
    return {
        k: str(Decimal(b[k]) - Decimal(a[k]))
        for k in a
        if k not in ("currency",) and b[k] is not None and a[k] is not None
    }


def changes(first, second, offset=0, limit=20):
    """Explain a change using only two immutable reports, never today's mutable register."""
    totals = compare(first, second)
    money_fields = ("gross", "refunds", "net", "fee", "tax", "cost", "profit")

    def index(report):
        result = report["result"]
        # The exception list also contains unallocated bank movements. These
        # are not orders, even if a bank's code happens to match an order ID.
        rows = {r["code"]: r for r in result["exceptions"] if r["status"] != "unallocated"}
        rows.update({r["code"]: r for r in result["entries"]})
        movements = defaultdict(set)
        for t in result["transactions"]:
            movements[t["order"]].add(t["code"])
        return rows, movements

    a, left = index(first)
    b, right = index(second)
    rows = []
    for code in sorted(a.keys() | b.keys()):
        old, new = a.get(code, {}), b.get(code, {})
        if old == new and left[code] == right[code]:
            continue
        delta = {key: Decimal(new.get(key, ZERO)) - Decimal(old.get(key, ZERO)) for key in money_fields}
        rows.append(
            {
                "code": code,
                "id": (new or old)["id"],
                "before": old.get("status", "outside"),
                "after": new.get("status", "outside"),
                "delta": {key: str(value) for key, value in delta.items()},
                "added": sorted(right[code] - left[code]),
                "removed": sorted(left[code] - right[code]),
            }
        )
    # Reconciliation invariant: the order-level bridge must explain every kopeck.
    for field in money_fields:
        if sum((Decimal(row["delta"][field]) for row in rows), ZERO) != Decimal(totals[field]):
            raise Invalid("Не удалось объяснить разницу по заказам. Проверьте снимки.")
    rows.sort(
        key=lambda r: (-abs(Decimal(r["delta"]["profit"])), -abs(Decimal(r["delta"]["net"])), r["code"])
    )
    assumptions = [key for key, value in first["options"].items() if value != second["options"].get(key)]
    return {
        "base": first["id"],
        "target": second["id"],
        "totals": totals,
        "settings": assumptions,
        "changed": len(rows),
        "rows": rows[offset : offset + limit],
        "offset": offset,
    }
