"""FinTrack's built-in planner.

Rule-based and fully offline: it turns the user's own numbers into a suggested
budget, a safe daily spend, a month-end forecast, goal targets and an
investment allocation. The numbers are guidance, not financial advice.
"""
import calendar
import math
from datetime import date

from . import analytics as an
from . import recurring as rec

NEEDS = ["Food", "Bills", "Healthcare", "Education"]
WANTS = ["Shopping", "Travel", "Entertainment", "Others"]
DEFAULT_WEIGHTS = {"Food": .5, "Bills": .3, "Healthcare": .1, "Education": .1,
                   "Shopping": .35, "Travel": .25, "Entertainment": .25, "Others": .15}

RISK_PROFILES = {
    "conservative": "Conservative: protect what I have",
    "balanced": "Balanced: some growth, some safety",
    "growth": "Growth: long horizon, comfortable with ups and downs",
}
# (safe, steady, growth) share of money to invest, in percent
RISK_ALLOC = {"conservative": (60, 30, 10), "balanced": (30, 30, 40), "growth": (15, 20, 65)}

BUCKETS_IN = {
    "safe": ("Safe and easy to access",
             "Savings account, fixed or recurring deposit, liquid or overnight mutual funds"),
    "steady": ("Steady income",
               "Short-duration or debt mutual funds, PPF, government bonds"),
    "growth": ("Long-term growth",
               "Low-cost index funds (Nifty 50 or Sensex) through a monthly SIP, ELSS if you want a tax deduction, NPS for retirement"),
}
BUCKETS_GLOBAL = {
    "safe": ("Safe and easy to access",
             "High-yield savings account, term deposits, money market funds"),
    "steady": ("Steady income",
               "Bond funds, government bonds"),
    "growth": ("Long-term growth",
               "Low-cost broad-market index funds or ETFs bought on a regular schedule, tax-advantaged retirement accounts"),
}


# --------------------------------------------------------------------------
# History and baselines
# --------------------------------------------------------------------------
def history(db, uid, today, n=3):
    """Average income, spending and per-category spending over the last `n` full months that have data."""
    cur = an.ym_of(today)
    months = [an.shift_ym(cur, -i) for i in range(1, n + 1)]
    start, end = an.month_bounds(months[-1])[0], an.month_bounds(months[0])[1]
    rows = db.execute(
        "SELECT substr(date, 1, 7) AS ym, type, category, SUM(amount) AS total FROM transactions "
        "WHERE user_id = ? AND date BETWEEN ? AND ? GROUP BY ym, type, category",
        (uid, start, end),
    ).fetchall()
    active, income, expense, cats = set(), 0.0, 0.0, {}
    for r in rows:
        active.add(r["ym"])
        if r["type"] == "income":
            income += r["total"]
        else:
            expense += r["total"]
            cats[r["category"]] = cats.get(r["category"], 0.0) + r["total"]
    k = len(active)
    if not k:
        return {"months_used": 0, "avg_income": 0.0, "avg_expense": 0.0, "avg_savings": 0.0, "avg_cat": {}}
    return {"months_used": k, "avg_income": income / k, "avg_expense": expense / k,
            "avg_savings": (income - expense) / k, "avg_cat": {c: v / k for c, v in cats.items()}}


def baseline_income(db, uid, today, h):
    if h["avg_income"] > 0:
        n = h["months_used"]
        return h["avg_income"], f"your average over the last {n} month{'s' if n != 1 else ''}"
    fixed = sum(rec.monthly_fixed(db, uid, "income").values())
    if fixed > 0:
        return fixed, "your recurring income"
    start, end = an.month_bounds(an.ym_of(today))
    this_month = an.sums(db, uid, start, end)["income"]
    if this_month > 0:
        return this_month, "this month's income"
    return 0.0, None


def _step(income):
    return 100 if income >= 20000 else 50 if income >= 5000 else 10


def _round(value, income):
    return float(round(value / _step(income)) * _step(income))


def _ceil(value, income):
    return float(math.ceil(value / _step(income) - 1e-9) * _step(income))


# --------------------------------------------------------------------------
# Budget plan
# --------------------------------------------------------------------------
def budget_plan(db, uid, today, savings_rate=20):
    h = history(db, uid, today)
    income, basis = baseline_income(db, uid, today, h)
    if income <= 0:
        return {"ok": False, "reason": "Add your income, or a recurring salary, and I'll suggest a budget."}

    fixed = rec.monthly_fixed(db, uid)
    spendable = income * (1 - savings_rate / 100)
    needs_hist = sum(h["avg_cat"].get(c, 0) for c in NEEDS)
    wants_hist = sum(h["avg_cat"].get(c, 0) for c in WANTS)
    fixed_needs = sum(fixed.get(c, 0) for c in NEEDS)
    needs_budget = max(needs_hist * 1.05, fixed_needs) if (needs_hist or fixed_needs) else income * 0.5
    wants_budget = min(max(0.0, spendable - needs_budget), income * 0.30)

    def allocate(group, total):
        weights = {c: h["avg_cat"].get(c, 0) for c in group}
        if sum(weights.values()) <= 0:
            weights = {c: DEFAULT_WEIGHTS[c] for c in group}
        s = sum(weights.values())
        return {c: total * weights[c] / s for c in group}

    alloc = {**allocate(NEEDS, needs_budget), **allocate(WANTS, wants_budget)}
    for cat, monthly in fixed.items():  # rent, recharges etc. are never budgeted below what they cost
        if cat in alloc:
            alloc[cat] = max(alloc[cat], monthly)

    current = {r["category"]: r["monthly_limit"] for r in
               db.execute("SELECT category, monthly_limit FROM budgets WHERE user_id = ?", (uid,))}
    rows = []
    for cat in NEEDS + WANTS:
        suggested = _round(alloc.get(cat, 0), income)
        if fixed.get(cat):  # never round a budget down below what the bills cost
            suggested = max(suggested, _ceil(fixed[cat], income))
        rows.append({"category": cat, "group": "Need" if cat in NEEDS else "Want",
                     "avg": h["avg_cat"].get(cat, 0.0), "suggested": suggested,
                     "current": current.get(cat), "fixed": fixed.get(cat, 0.0)})
    overall = sum(r["suggested"] for r in rows)
    savings = income - overall
    return {
        "ok": True, "income": income, "basis": basis, "overall": overall, "savings": savings,
        "savings_pct": savings / income * 100, "target_pct": savings_rate,
        "below_target": savings < income * savings_rate / 100 - 1,
        "wants_trim": max(0.0, wants_hist - wants_budget), "rows": rows,
        "current_overall": current.get(an.OVERALL),
    }


# --------------------------------------------------------------------------
# Safe-to-spend and forecast
# --------------------------------------------------------------------------
def _month_context(today):
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    return days_in_month, days_in_month - today.day + 1  # days left includes today


def safe_to_spend(db, uid, today, plan):
    row = db.execute("SELECT monthly_limit FROM budgets WHERE user_id = ? AND category = ?",
                     (uid, an.OVERALL)).fetchone()
    if row:
        allowance, source = row["monthly_limit"], "your overall budget"
    elif plan.get("ok"):
        allowance, source = plan["overall"], "the suggested budget"
    else:
        return None
    start, end = an.month_bounds(an.ym_of(today))
    spent = an.sums(db, uid, start, end)["expense"]
    unpaid = rec.unpaid_this_month(db, uid, today)
    remaining = allowance - spent - unpaid
    _, days_left = _month_context(today)
    per_day = max(0.0, remaining) / days_left
    return {"allowance": allowance, "source": source, "spent": spent, "unpaid_bills": unpaid,
            "remaining": remaining, "days_left": days_left, "per_day": per_day,
            "per_week": per_day * 7, "over": remaining < 0}


def forecast(db, uid, today, h, baseline):
    start, end = an.month_bounds(an.ym_of(today))
    s = an.sums(db, uid, start, end)
    variable = db.execute(
        "SELECT COALESCE(SUM(amount), 0) AS t FROM transactions "
        "WHERE user_id = ? AND type = 'expense' AND recurring_id IS NULL AND date BETWEEN ? AND ?",
        (uid, start, end)).fetchone()["t"]
    days_in_month, _ = _month_context(today)
    unpaid = rec.unpaid_this_month(db, uid, today)
    if today.day < 3 and h["avg_expense"] > 0:
        projected = max(h["avg_expense"], s["expense"] + unpaid)  # too early in the month to extrapolate
    else:
        projected = s["expense"] + variable / today.day * (days_in_month - today.day) + unpaid
    income = max(s["income"], baseline)
    return {"projected_expense": projected, "expected_income": income,
            "projected_savings": income - projected, "spent": s["expense"], "unpaid_bills": unpaid}


# --------------------------------------------------------------------------
# Goals and savings
# --------------------------------------------------------------------------
def savings_summary(db, uid, today, h):
    goals = []
    for g in db.execute("SELECT * FROM goals WHERE user_id = ? ORDER BY COALESCE(target_date, '9999'), id", (uid,)):
        g = dict(g)
        remaining = max(0.0, g["target_amount"] - g["saved_amount"])
        g["remaining"] = remaining
        g["pct"] = min(100.0, g["saved_amount"] / g["target_amount"] * 100) if g["target_amount"] else 0.0
        g["done"] = remaining <= 0
        g["overdue"] = g["required_monthly"] = g["months_left"] = None
        if g["target_date"] and not g["done"]:
            days = (date.fromisoformat(g["target_date"]) - today).days
            g["overdue"] = days < 0
            g["months_left"] = max(1, math.ceil(days / 30.4)) if days > 0 else 0
            g["required_monthly"] = remaining / g["months_left"] if g["months_left"] else remaining
        elif g["done"]:
            g["required_monthly"] = 0.0
        goals.append(g)
    required = sum(g["required_monthly"] or 0 for g in goals)
    capacity = max(0.0, h["avg_savings"])
    return {"goals": goals, "required_total": required, "capacity": capacity,
            "gap": max(0.0, required - capacity), "saved_total": sum(g["saved_amount"] for g in goals)}


# --------------------------------------------------------------------------
# Investment ideas
# --------------------------------------------------------------------------
def investment_plan(db, user, today, h, savings):
    uid, sym = user["id"], user["currency"]
    month_exp = h["avg_expense"] or an.sums(db, uid, *an.month_bounds(an.ym_of(today)))["expense"]
    if month_exp <= 0:
        return {"ok": False, "reason": "Add a few expenses so I can size your emergency fund."}
    totals = an.sums(db, uid)
    balance = totals["income"] - totals["expense"]
    # A goal named "emergency fund" IS the emergency fund, so it stays in the pool instead of being earmarked.
    earmarked = sum(g["saved_amount"] for g in savings["goals"] if "emergency" not in g["name"].lower())
    pool = max(0.0, balance - earmarked)
    ef_target, ef_min = month_exp * 6, month_exp * 3
    status = "build" if pool < ef_min else "top_up" if pool < ef_target else "ready"
    investable = max(0.0, pool - ef_target)
    free_monthly = max(0.0, savings["capacity"] - savings["required_total"])
    share = {"build": 0.0, "top_up": 0.4, "ready": 0.8}[status]
    monthly_invest = free_monthly * share
    to_emergency = free_monthly if status == "build" else free_monthly * 0.6 if status == "top_up" else 0.0

    money = lambda v: an.fmt_money(v, sym)
    steps = []
    if status == "build":
        steps.append(("Build your emergency fund first",
                      f"You have about {pool / month_exp:.1f} months of spending set aside. Aim for at least 3 months "
                      f"({money(ef_min)}) and ideally 6 ({money(ef_target)}). Keep it in a savings account or a liquid fund."))
    elif status == "top_up":
        steps.append(("Top up your emergency fund",
                      f"You have about {pool / month_exp:.1f} months of spending set aside. Reaching 6 months "
                      f"({money(ef_target)}) is the next milestone. Until then, split new savings between the fund and investing."))
    else:
        steps.append(("Your emergency fund is covered",
                      f"{money(ef_target)} (6 months of spending) is set aside, so money above that can be invested."))
    if savings["required_total"] > 0:
        steps.append(("Fund your goals",
                      f"Your goals need about {money(savings['required_total'])} a month. "
                      "Money for goals due within a year belongs in the safe bucket, not in shares or equity funds."))
    if monthly_invest > 0:
        steps.append(("Invest regularly",
                      f"After goals, about {money(free_monthly)} a month is free. Investing {money(monthly_invest)} of it "
                      "on a fixed date each month (a SIP) avoids trying to time the market."))
    elif status == "build":
        steps.append(("Hold off on investing",
                      "Until the emergency fund reaches 3 months, put every spare rupee there." if sym == "₹"
                      else "Until the emergency fund reaches 3 months, put every spare amount there."))

    india = sym == "₹"
    names = BUCKETS_IN if india else BUCKETS_GLOBAL
    pct_safe, pct_steady, pct_growth = RISK_ALLOC[user["risk_profile"]]
    allocation = []
    for key, pct in (("safe", pct_safe), ("steady", pct_steady), ("growth", pct_growth)):
        allocation.append({"key": key, "name": names[key][0], "examples": names[key][1], "pct": pct,
                           "lump": investable * pct / 100, "monthly": monthly_invest * pct / 100})
    advisor = "a SEBI-registered investment adviser" if india else "a licensed financial adviser"
    return {
        "ok": True, "status": status, "risk": user["risk_profile"], "pool": pool, "months_covered": pool / month_exp,
        "ef_target": ef_target, "ef_min": ef_min, "investable": investable, "free_monthly": free_monthly,
        "monthly_invest": monthly_invest, "to_emergency": to_emergency, "steps": steps, "allocation": allocation,
        "disclaimer": ("These are general ideas based on your own numbers, not personal financial advice. Returns are "
                       "never guaranteed and rates change, so check current rates and costs before you invest, and "
                       f"consider speaking to {advisor}."),
    }


# --------------------------------------------------------------------------
# Everything in one go (used by the pages, the chat and the reminders)
# --------------------------------------------------------------------------
def snapshot(db, user, today=None):
    today = today or date.today()
    uid = user["id"]
    h = history(db, uid, today)
    baseline, _ = baseline_income(db, uid, today, h)
    plan = budget_plan(db, uid, today, user["savings_rate"])
    savings = savings_summary(db, uid, today, h)
    start, end = an.month_bounds(an.ym_of(today))
    month = an.sums(db, uid, start, end)
    return {
        "today": today, "history": h, "baseline_income": baseline,
        "month_income": month["income"], "month_expense": month["expense"],
        "breakdown": an.category_breakdown(db, uid, start, end),
        "plan": plan, "safe": safe_to_spend(db, uid, today, plan),
        "forecast": forecast(db, uid, today, h, baseline), "savings": savings,
        "invest": investment_plan(db, user, today, h, savings),
        "reminders": rec.reminders(db, uid, today), "upcoming": rec.upcoming(db, uid, today),
        "budgets": an.budget_status(db, uid, an.ym_of(today)),
    }
