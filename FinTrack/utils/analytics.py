"""Analytics helpers for FinTrack.

Every function takes an open sqlite3 connection (rows as sqlite3.Row) and a
user id, and returns plain Python data that templates / JSON can use directly.
"""
import calendar
from datetime import date

EXPENSE_CATEGORIES = [
    "Food", "Shopping", "Travel", "Education",
    "Bills", "Healthcare", "Entertainment", "Others",
]
INCOME_CATEGORIES = ["Salary", "Freelance", "Business", "Investments", "Gifts", "Others"]

CATEGORY_COLORS = {
    "Food": "#f59e0b",
    "Shopping": "#ec4899",
    "Travel": "#3b82f6",
    "Education": "#6366f1",
    "Bills": "#f97316",
    "Healthcare": "#14b8a6",
    "Entertainment": "#a855f7",
    "Others": "#64748b",
    "Salary": "#10b981",
    "Freelance": "#22d3ee",
    "Business": "#84cc16",
    "Investments": "#38bdf8",
    "Gifts": "#f472b6",
}

OVERALL = "Overall"  # budgets.category value for the total monthly budget


# --------------------------------------------------------------------------
# Formatting and month arithmetic
# --------------------------------------------------------------------------
def fmt_money(value, symbol="₹", indian=None):
    """Format a number as money. Rupees use lakh/crore grouping (12,34,567.00)."""
    value = float(value or 0)
    if indian is None:
        indian = symbol.strip() in ("₹", "Rs.", "Rs")
    whole, dec = f"{abs(value):.2f}".split(".")
    if indian and len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    else:
        whole = f"{int(whole):,}"
    sign = "-" if value < 0 and float(f"{abs(value):.2f}") != 0 else ""
    return f"{sign}{symbol}{whole}.{dec}"


def ym_of(d):
    return f"{d.year:04d}-{d.month:02d}"


def valid_ym(value):
    try:
        y, m = value.split("-")
        return 1900 <= int(y) <= 2200 and 1 <= int(m) <= 12 and len(y) == 4 and len(m) == 2
    except (AttributeError, ValueError):
        return False


def parse_ym(ym):
    y, m = ym.split("-")
    return int(y), int(m)


def shift_ym(ym, delta):
    y, m = parse_ym(ym)
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def month_bounds(ym):
    y, m = parse_ym(ym)
    return f"{ym}-01", f"{ym}-{calendar.monthrange(y, m)[1]:02d}"


def month_name(ym, short=False):
    y, m = parse_ym(ym)
    if short:
        return calendar.month_abbr[m]
    return f"{calendar.month_name[m]} {y}"


# --------------------------------------------------------------------------
# Core queries
# --------------------------------------------------------------------------
def sums(db, uid, start=None, end=None):
    """Total income and expense between two ISO dates (either may be None)."""
    sql = "SELECT type, COALESCE(SUM(amount), 0) AS total FROM transactions WHERE user_id = ?"
    params = [uid]
    if start:
        sql += " AND date >= ?"
        params.append(start)
    if end:
        sql += " AND date <= ?"
        params.append(end)
    sql += " GROUP BY type"
    out = {"income": 0.0, "expense": 0.0}
    for row in db.execute(sql, params):
        out[row["type"]] = row["total"]
    return out


def category_breakdown(db, uid, start, end, tx_type="expense"):
    rows = db.execute(
        "SELECT category, SUM(amount) AS total FROM transactions "
        "WHERE user_id = ? AND type = ? AND date BETWEEN ? AND ? "
        "GROUP BY category ORDER BY total DESC",
        (uid, tx_type, start, end),
    ).fetchall()
    grand = sum(r["total"] for r in rows)
    return [
        {"category": r["category"], "total": r["total"],
         "share": (r["total"] / grand * 100) if grand else 0.0}
        for r in rows
    ]


def recent_transactions(db, uid, limit=6):
    return db.execute(
        "SELECT * FROM transactions WHERE user_id = ? ORDER BY date DESC, id DESC LIMIT ?",
        (uid, limit),
    ).fetchall()


def monthly_series(db, uid, months, end_ym):
    """Income / expense / savings / running balance for the last `months` months."""
    start_ym = shift_ym(end_ym, -(months - 1))
    start = month_bounds(start_ym)[0]
    end = month_bounds(end_ym)[1]
    rows = db.execute(
        "SELECT substr(date, 1, 7) AS ym, type, SUM(amount) AS total FROM transactions "
        "WHERE user_id = ? AND date BETWEEN ? AND ? GROUP BY ym, type",
        (uid, start, end),
    ).fetchall()
    data = {}
    for r in rows:
        data.setdefault(r["ym"], {})[r["type"]] = r["total"]

    before = sums(db, uid, end=month_bounds(shift_ym(start_ym, -1))[1])
    running = before["income"] - before["expense"]

    out = {"months": [], "labels": [], "income": [], "expense": [], "savings": [], "balance": []}
    for i in range(months):
        ym = shift_ym(start_ym, i)
        inc = round(data.get(ym, {}).get("income", 0.0), 2)
        exp = round(data.get(ym, {}).get("expense", 0.0), 2)
        running += inc - exp
        out["months"].append(ym)
        out["labels"].append(month_name(ym, short=True))
        out["income"].append(inc)
        out["expense"].append(exp)
        out["savings"].append(round(inc - exp, 2))
        out["balance"].append(round(running, 2))
    return out


# --------------------------------------------------------------------------
# Budgets
# --------------------------------------------------------------------------
def budget_status(db, uid, ym):
    """Budget limits vs. spending for one month. state is ok / warn (>=80%) / over (>=100%)."""
    limits = db.execute(
        "SELECT category, monthly_limit FROM budgets WHERE user_id = ?", (uid,)
    ).fetchall()
    if not limits:
        return []
    start, end = month_bounds(ym)
    spent = {c["category"]: c["total"] for c in category_breakdown(db, uid, start, end)}
    total_spent = sum(spent.values())
    result = []
    for row in limits:
        used = total_spent if row["category"] == OVERALL else spent.get(row["category"], 0.0)
        limit = row["monthly_limit"]
        pct = (used / limit * 100) if limit else 0.0
        state = "over" if pct >= 100 else "warn" if pct >= 80 else "ok"
        result.append({
            "category": row["category"], "limit": limit, "spent": used,
            "pct": pct, "remaining": limit - used, "state": state,
        })
    result.sort(key=lambda b: (b["category"] != OVERALL, -b["pct"]))
    return result


# --------------------------------------------------------------------------
# Insights
# --------------------------------------------------------------------------
def insights(db, uid, symbol, today=None):
    today = today or date.today()
    ym = ym_of(today)
    prev = shift_ym(ym, -1)
    start, end = month_bounds(ym)
    cur = sums(db, uid, start, end)
    last = sums(db, uid, *month_bounds(prev))
    tips = []

    has_any = db.execute("SELECT 1 FROM transactions WHERE user_id = ? LIMIT 1", (uid,)).fetchone()
    if not has_any:
        return [{"tone": "info", "icon": "zap", "title": "Start with one transaction",
                 "text": "Add an income or expense and your insights will appear here."}]

    if cur["income"] > 0:
        rate = (cur["income"] - cur["expense"]) / cur["income"] * 100
        if rate >= 20:
            tips.append({"tone": "good", "icon": "trending-up", "title": f"Saving {rate:.0f}% of income",
                         "text": "You're at or above the common 20% savings target this month."})
        elif rate >= 0:
            tips.append({"tone": "info", "icon": "trending-up", "title": f"Saving {rate:.0f}% of income",
                         "text": "A common target is 20%. Trimming your largest category is the quickest way there."})
        else:
            tips.append({"tone": "warn", "icon": "alert-triangle", "title": "Spending is above income",
                         "text": f"You've spent {fmt_money(-(cur['income'] - cur['expense']), symbol)} more than you earned this month."})

    cats = category_breakdown(db, uid, start, end)
    if cats:
        top = cats[0]
        tips.append({"tone": "info", "icon": "pie-chart", "title": f"{top['category']} is your biggest expense",
                     "text": f"{fmt_money(top['total'], symbol)} so far, {top['share']:.0f}% of this month's spending."})

    if last["expense"] > 0 and cur["expense"] > 0:
        # Compare like with like: this month so far against the same days last month.
        last_start, _ = month_bounds(prev)
        same_day = f"{prev}-{min(today.day, calendar.monthrange(*parse_ym(prev))[1]):02d}"
        last_to_date = sums(db, uid, last_start, same_day)["expense"]
        if last_to_date > 0:
            change = (cur["expense"] - last_to_date) / last_to_date * 100
            if change >= 10:
                tips.append({"tone": "warn", "icon": "arrow-up-right", "title": f"Spending up {change:.0f}%",
                             "text": "Compared with the same days last month."})
            elif change <= -10:
                tips.append({"tone": "good", "icon": "arrow-down-left", "title": f"Spending down {abs(change):.0f}%",
                             "text": "Compared with the same days last month. Nice work."})

    if cur["expense"] > 0:
        days_in_month = calendar.monthrange(today.year, today.month)[1]
        projected = cur["expense"] / today.day * days_in_month
        tips.append({"tone": "info", "icon": "zap", "title": f"About {fmt_money(projected, symbol)} by month end",
                     "text": f"Based on a daily average of {fmt_money(cur['expense'] / today.day, symbol)}."})

    for b in budget_status(db, uid, ym):
        if b["state"] == "ok":
            continue
        name = "overall budget" if b["category"] == OVERALL else f"{b['category']} budget"
        if b["state"] == "over":
            tips.insert(0, {"tone": "bad", "icon": "alert-triangle", "title": f"Over your {name}",
                            "text": f"{fmt_money(b['spent'], symbol)} spent against a limit of {fmt_money(b['limit'], symbol)}."})
        else:
            tips.insert(0, {"tone": "warn", "icon": "alert-triangle", "title": f"{b['pct']:.0f}% of your {name} used",
                            "text": f"{fmt_money(b['remaining'], symbol)} left for the rest of the month."})
    return tips[:6]


# --------------------------------------------------------------------------
# Page / report bundles
# --------------------------------------------------------------------------
def dashboard_data(db, uid, symbol, today=None):
    today = today or date.today()
    ym = ym_of(today)
    start, end = month_bounds(ym)
    everything = sums(db, uid)
    month = sums(db, uid, start, end)
    savings = month["income"] - month["expense"]
    return {
        "all_income": everything["income"],
        "all_expense": everything["expense"],
        "balance": everything["income"] - everything["expense"],
        "month_income": month["income"],
        "month_expense": month["expense"],
        "month_savings": savings,
        "savings_rate": (savings / month["income"] * 100) if month["income"] else None,
        "month_label": month_name(ym),
        "recent": recent_transactions(db, uid, 6),
        "series": monthly_series(db, uid, 6, ym),
        "breakdown": category_breakdown(db, uid, start, end),
        "budgets": budget_status(db, uid, ym),
        "insights": insights(db, uid, symbol, today),
    }


def month_report(db, uid, ym):
    start, end = month_bounds(ym)
    s = sums(db, uid, start, end)
    txs = db.execute(
        "SELECT * FROM transactions WHERE user_id = ? AND date BETWEEN ? AND ? ORDER BY date, id",
        (uid, start, end),
    ).fetchall()
    return {
        "ym": ym, "label": month_name(ym),
        "income": s["income"], "expense": s["expense"], "savings": s["income"] - s["expense"],
        "categories": category_breakdown(db, uid, start, end),
        "income_categories": category_breakdown(db, uid, start, end, "income"),
        "budgets": budget_status(db, uid, ym),
        "transactions": txs,
    }


def annual_report(db, uid, year):
    start, end = f"{year:04d}-01-01", f"{year:04d}-12-31"
    rows = db.execute(
        "SELECT substr(date, 6, 2) AS m, type, SUM(amount) AS total FROM transactions "
        "WHERE user_id = ? AND date BETWEEN ? AND ? GROUP BY m, type",
        (uid, start, end),
    ).fetchall()
    data = {}
    for r in rows:
        data.setdefault(int(r["m"]), {})[r["type"]] = r["total"]
    months = []
    for m in range(1, 13):
        inc = data.get(m, {}).get("income", 0.0)
        exp = data.get(m, {}).get("expense", 0.0)
        months.append({
            "month": m, "label": calendar.month_name[m], "income": inc, "expense": exp,
            "savings": inc - exp, "rate": ((inc - exp) / inc * 100) if inc else None,
        })
    inc_total = sum(x["income"] for x in months)
    exp_total = sum(x["expense"] for x in months)
    txs = db.execute(
        "SELECT * FROM transactions WHERE user_id = ? AND date BETWEEN ? AND ? ORDER BY date, id",
        (uid, start, end),
    ).fetchall()
    return {
        "year": year, "label": str(year), "months": months,
        "income": inc_total, "expense": exp_total, "savings": inc_total - exp_total,
        "categories": category_breakdown(db, uid, start, end),
        "transactions": txs,
    }
