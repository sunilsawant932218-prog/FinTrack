"""Recurring payments: due dates, reminders and automatic recording."""
import calendar
from datetime import date, timedelta

FREQUENCIES = {"weekly": "Every week", "monthly": "Every month", "yearly": "Every year"}
MAX_CATCH_UP = 24  # most missed cycles recorded in one go


def _clamp(year, month, day):
    return min(day, calendar.monthrange(year, month)[1])


def advance(due, frequency, anchor_day):
    """Next due date after `due`. Monthly bills keep their day (31st becomes 28th in February)."""
    if frequency == "weekly":
        return due + timedelta(days=7)
    if frequency == "monthly":
        y, m = (due.year + 1, 1) if due.month == 12 else (due.year, due.month + 1)
        return date(y, m, _clamp(y, m, anchor_day))
    y = due.year + 1
    return date(y, due.month, _clamp(y, due.month, anchor_day))


def monthly_equivalent(amount, frequency):
    if frequency == "weekly":
        return amount * 52 / 12
    if frequency == "yearly":
        return amount / 12
    return amount


def _insert_tx(db, r, when):
    db.execute(
        "INSERT INTO transactions (user_id, type, category, amount, date, note, recurring_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (r["user_id"], r["type"], r["category"], r["amount"], when.isoformat(), r["title"], r["id"]),
    )


def post_due(db, uid, today):
    """Record every auto-record item whose due date has arrived. Returns how many were added."""
    rows = db.execute(
        "SELECT * FROM recurring WHERE user_id = ? AND active = 1 AND auto_post = 1 AND next_due <= ?",
        (uid, today.isoformat()),
    ).fetchall()
    posted = 0
    for r in rows:
        due, steps = date.fromisoformat(r["next_due"]), 0
        while due <= today and steps < MAX_CATCH_UP:
            exists = db.execute(
                "SELECT 1 FROM transactions WHERE recurring_id = ? AND date = ?", (r["id"], due.isoformat())
            ).fetchone()
            if not exists:
                _insert_tx(db, r, due)
                posted += 1
            due = advance(due, r["frequency"], r["anchor_day"])
            steps += 1
        db.execute("UPDATE recurring SET next_due = ?, last_reminded = NULL WHERE id = ?",
                   (due.isoformat(), r["id"]))
    if rows:
        db.commit()
    return posted


def mark_paid(db, r, paid_on):
    """Record a payment made by hand and move the item to its next due date."""
    _insert_tx(db, r, paid_on)
    skip(db, r)


def skip(db, r):
    nxt = advance(date.fromisoformat(r["next_due"]), r["frequency"], r["anchor_day"])
    db.execute("UPDATE recurring SET next_due = ?, last_reminded = NULL WHERE id = ?", (nxt.isoformat(), r["id"]))
    db.commit()


def upcoming(db, uid, today):
    """Active items with days_until and a status: overdue, today, soon (inside the reminder window) or later."""
    out = []
    for r in db.execute("SELECT * FROM recurring WHERE user_id = ? AND active = 1 ORDER BY next_due, title", (uid,)):
        days = (date.fromisoformat(r["next_due"]) - today).days
        status = "overdue" if days < 0 else "today" if days == 0 else "soon" if days <= r["remind_days"] else "later"
        item = dict(r)
        item.update(days_until=days, status=status)
        out.append(item)
    return out


def reminders(db, uid, today):
    return [u for u in upcoming(db, uid, today) if u["status"] != "later" and u["type"] == "expense"]


def reminder_count(db, uid, today):
    return len(reminders(db, uid, today))


def unpaid_this_month(db, uid, today):
    """Expense bills still to be paid before the month ends (overdue ones count once)."""
    month_start = today.replace(day=1)
    month_end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    total = 0.0
    for r in db.execute("SELECT * FROM recurring WHERE user_id = ? AND active = 1 AND type = 'expense'", (uid,)):
        due = date.fromisoformat(r["next_due"])
        if due < month_start:
            total += r["amount"]
            steps = 0
            while due < month_start and steps < 400:
                due, steps = advance(due, r["frequency"], r["anchor_day"]), steps + 1
        steps = 0
        while due <= month_end and steps < 40:
            total += r["amount"]
            due, steps = advance(due, r["frequency"], r["anchor_day"]), steps + 1
    return total


def monthly_fixed(db, uid, tx_type="expense"):
    """Monthly-equivalent amount of active recurring items, by category."""
    out = {}
    for r in db.execute("SELECT * FROM recurring WHERE user_id = ? AND active = 1 AND type = ?", (uid, tx_type)):
        out[r["category"]] = out.get(r["category"], 0.0) + monthly_equivalent(r["amount"], r["frequency"])
    return out
