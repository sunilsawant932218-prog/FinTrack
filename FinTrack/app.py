"""FinTrack: a personal finance tracker built with Flask and SQLite."""
import hashlib
import math
import os
import random
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, send_file, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from utils import advisor, assistant, notify, smart
from utils import analytics as an
from utils import recurring as rec
from utils import reports

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "database.db")

CATEGORIES = {"expense": an.EXPENSE_CATEGORIES, "income": an.INCOME_CATEGORIES}
CURRENCIES = {"₹": "Indian Rupee (₹)", "$": "US Dollar ($)", "€": "Euro (€)", "£": "British Pound (£)"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PER_PAGE = 15

# There is no mail server in a local project, so the reset link is shown on
# screen and printed to the console. Set FINTRACK_SHOW_RESET_LINK=0 once you
# send it by email instead.
SHOW_RESET_LINK = os.environ.get("FINTRACK_SHOW_RESET_LINK", "1") == "1"


def load_secret_key():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(BASE_DIR, ".secret_key")
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(path, "w") as f:
        f.write(key)
    return key


app = Flask(__name__)
app.config.update(
    SECRET_KEY=load_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
)

# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    currency      TEXT NOT NULL DEFAULT '₹',
    theme         TEXT NOT NULL DEFAULT 'dark',
    risk_profile  TEXT NOT NULL DEFAULT 'balanced',
    ai_consent    INTEGER NOT NULL DEFAULT 0,
    email_reminders INTEGER NOT NULL DEFAULT 0,
    savings_rate  INTEGER NOT NULL DEFAULT 20,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS transactions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type       TEXT NOT NULL CHECK (type IN ('income', 'expense')),
    category   TEXT NOT NULL,
    amount     REAL NOT NULL CHECK (amount > 0),
    date       TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    recurring_id INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions (user_id, date);
CREATE TABLE IF NOT EXISTS budgets (
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category      TEXT NOT NULL,
    monthly_limit REAL NOT NULL CHECK (monthly_limit > 0),
    PRIMARY KEY (user_id, category)
);
CREATE TABLE IF NOT EXISTS reset_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    used       INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS recurring (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    type          TEXT NOT NULL DEFAULT 'expense' CHECK (type IN ('income', 'expense')),
    category      TEXT NOT NULL,
    amount        REAL NOT NULL CHECK (amount > 0),
    frequency     TEXT NOT NULL CHECK (frequency IN ('weekly', 'monthly', 'yearly')),
    next_due      TEXT NOT NULL,
    anchor_day    INTEGER NOT NULL,
    remind_days   INTEGER NOT NULL DEFAULT 3,
    auto_post     INTEGER NOT NULL DEFAULT 0,
    active        INTEGER NOT NULL DEFAULT 1,
    last_reminded TEXT,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS goals (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    target_amount REAL NOT NULL CHECK (target_amount > 0),
    saved_amount  REAL NOT NULL DEFAULT 0,
    target_date   TEXT,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS ai_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role       TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

# Columns added after the first release. Existing database.db files are upgraded in place.
MIGRATIONS = {
    "users": [("risk_profile", "TEXT NOT NULL DEFAULT 'balanced'"), ("ai_consent", "INTEGER NOT NULL DEFAULT 0"),
              ("email_reminders", "INTEGER NOT NULL DEFAULT 0"), ("savings_rate", "INTEGER NOT NULL DEFAULT 20")],
    "transactions": [("recurring_id", "INTEGER")],
}


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with sqlite3.connect(DATABASE) as conn:
        conn.executescript(SCHEMA)
        for table, columns in MIGRATIONS.items():
            have = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            for name, ddl in columns:
                if name not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


init_db()


# --------------------------------------------------------------------------
# Request hooks, helpers and template setup
# --------------------------------------------------------------------------
@app.before_request
def load_user_and_check_csrf():
    uid = session.get("user_id")
    g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone() if uid else None
    if uid and g.user is None:
        session.clear()
    if request.method == "POST":
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token") or ""
        expected = session.get("_csrf") or ""
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400)
    if g.user and request.method == "GET" and not request.path.startswith(("/static", "/api")):
        posted = rec.post_due(get_db(), g.user["id"], date.today())
        if posted:
            flash(f"Recorded {posted} recurring payment{'s' if posted != 1 else ''} that came due.", "info")


@app.context_processor
def inject_globals():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return {
        "reminder_count": rec.reminder_count(get_db(), g.user["id"], date.today()) if g.get("user") else 0,
        "csrf_token": session["_csrf"],
        "sym": g.user["currency"] if g.get("user") else "₹",
        "theme": g.user["theme"] if g.get("user") else "dark",
        "today": date.today().isoformat(),
        "EXPENSE_CATEGORIES": an.EXPENSE_CATEGORIES,
        "INCOME_CATEGORIES": an.INCOME_CATEGORIES,
        "cat_colors": an.CATEGORY_COLORS,
        "OVERALL": an.OVERALL,
    }


@app.template_filter("money")
def money_filter(value, symbol="₹"):
    return an.fmt_money(value, symbol)


@app.template_filter("fdate")
def fdate_filter(value):
    try:
        d = datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError):
        return value
    return f"{d.day} {d:%b %Y}"


@app.template_filter("fday")
def fday_filter(value):
    try:
        d = datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError):
        return value
    return f"{d:%A}, {d.day} {d:%b %Y}"


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def safe_next(default):
    target = request.form.get("next") or request.args.get("next") or ""
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return default


def is_iso_date(value):
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except (TypeError, ValueError):
        return False


def start_session(user_id):
    session.clear()
    session["user_id"] = user_id
    session.permanent = True


@app.errorhandler(400)
def bad_request(_e):
    return render_template("error.html", code=400, title="Request expired",
                           message="Your session timed out or the form was out of date. Go back, refresh the page and try again."), 400


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, title="Page not found",
                           message="That page doesn't exist, or it belongs to another account."), 404


@app.errorhandler(500)
def server_error(_e):
    return render_template("error.html", code=500, title="Something went wrong",
                           message="The error has been logged. Try again in a moment."), 500


# --------------------------------------------------------------------------
# Authentication
# --------------------------------------------------------------------------
@app.route("/")
def index():
    return redirect(url_for("dashboard" if g.user else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    form = {}
    if request.method == "POST":
        db = get_db()
        form = {"name": request.form.get("name", "").strip(),
                "email": request.form.get("email", "").strip().lower()}
        password, confirm = request.form.get("password", ""), request.form.get("confirm", "")
        error = None
        if len(form["name"]) < 2:
            error = "Enter your name (at least 2 characters)."
        elif not EMAIL_RE.match(form["email"]):
            error = "Enter a valid email address."
        elif len(password) < 8:
            error = "Use a password with at least 8 characters."
        elif password != confirm:
            error = "The two passwords don't match."
        elif db.execute("SELECT 1 FROM users WHERE email = ?", (form["email"],)).fetchone():
            error = "An account with this email already exists. Sign in instead."
        if error:
            flash(error, "error")
        else:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (form["name"], form["email"], generate_password_hash(password)),
            )
            db.commit()
            start_session(cur.lastrowid)
            flash("Welcome to FinTrack. Add your first transaction to get started.", "success")
            return redirect(url_for("dashboard"))
    return render_template("register.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            start_session(user["id"])
            return redirect(safe_next(url_for("dashboard")))
        flash("That email and password don't match. Check them and try again.", "error")
    return render_template("login.html", email=email, next=request.args.get("next", ""))


@app.post("/logout")
def logout():
    session.clear()
    flash("You've been signed out.", "info")
    return redirect(url_for("login"))


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    sent, link = False, None
    if request.method == "POST":
        db = get_db()
        email = request.form.get("email", "").strip().lower()
        user = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        sent = True
        if user:
            token = secrets.token_urlsafe(32)
            expires = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
            db.execute("DELETE FROM reset_tokens WHERE user_id = ?", (user["id"],))
            db.execute("INSERT INTO reset_tokens (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                       (hashlib.sha256(token.encode()).hexdigest(), user["id"], expires))
            db.commit()
            reset_url = url_for("reset", token=token, _external=True)
            if notify.configured():
                try:
                    notify.send_email(email, "Reset your FinTrack password",
                                      f"Use this link within 30 minutes to choose a new password:\n\n{reset_url}\n\n"
                                      "If you didn't ask for this, you can ignore this email.")
                except Exception:  # never reveal delivery problems to the page
                    app.logger.exception("Could not send the password reset email")
            else:
                print(f"[FinTrack] Password reset link for {email}: {reset_url}")
                if SHOW_RESET_LINK:
                    link = reset_url
    return render_template("forgot.html", sent=sent, link=link, emailed=notify.configured())


def find_reset_token(token):
    row = get_db().execute(
        "SELECT * FROM reset_tokens WHERE token_hash = ? AND used = 0",
        (hashlib.sha256(token.encode()).hexdigest(),),
    ).fetchone()
    if row and datetime.fromisoformat(row["expires_at"]) > datetime.now(timezone.utc):
        return row
    return None


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    row = find_reset_token(token)
    if row is None:
        return render_template("reset.html", invalid=True)
    if request.method == "POST":
        password, confirm = request.form.get("password", ""), request.form.get("confirm", "")
        if len(password) < 8:
            flash("Use a password with at least 8 characters.", "error")
        elif password != confirm:
            flash("The two passwords don't match.", "error")
        else:
            db = get_db()
            db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                       (generate_password_hash(password), row["user_id"]))
            db.execute("UPDATE reset_tokens SET used = 1 WHERE token_hash = ?", (row["token_hash"],))
            db.commit()
            flash("Password updated. Sign in with your new password.", "success")
            return redirect(url_for("login"))
    return render_template("reset.html", invalid=False)


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    db, uid, today = get_db(), g.user["id"], date.today()
    data = an.dashboard_data(db, uid, g.user["currency"])
    plan = advisor.budget_plan(db, uid, today, g.user["savings_rate"])
    first_name = g.user["name"].split()[0]
    return render_template("dashboard.html", first_name=first_name, safe=advisor.safe_to_spend(db, uid, today, plan),
                           upcoming=[u for u in rec.upcoming(db, uid, today) if u["type"] == "expense"][:5], **data)


# --------------------------------------------------------------------------
# Transactions (income + expenses share the same CRUD routes)
# --------------------------------------------------------------------------
SORTS = {
    "newest": "date DESC, id DESC",
    "oldest": "date ASC, id ASC",
    "highest": "amount DESC, id DESC",
    "lowest": "amount ASC, id ASC",
}


def tx_filters(uid, tx_type=None):
    where, params = ["user_id = ?"], [uid]
    if tx_type:
        where.append("type = ?")
        params.append(tx_type)
    args = request.args
    q = args.get("q", "").strip()
    if q:
        where.append("(note LIKE ? OR category LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if args.get("category"):
        where.append("category = ?")
        params.append(args["category"])
    if is_iso_date(args.get("from")):
        where.append("date >= ?")
        params.append(args["from"])
    if is_iso_date(args.get("to")):
        where.append("date <= ?")
        params.append(args["to"])
    return " AND ".join(where), params


def list_view(tx_type, template):
    db, uid = get_db(), g.user["id"]
    where, params = tx_filters(uid, tx_type)
    sort = request.args.get("sort", "newest")
    if sort not in SORTS:
        sort = "newest"
    totals = db.execute(
        f"SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total FROM transactions WHERE {where}", params
    ).fetchone()
    pages = max(1, math.ceil(totals["n"] / PER_PAGE))
    page = min(max(1, request.args.get("page", 1, type=int)), pages)
    rows = db.execute(
        f"SELECT * FROM transactions WHERE {where} ORDER BY {SORTS[sort]} LIMIT ? OFFSET ?",
        params + [PER_PAGE, (page - 1) * PER_PAGE],
    ).fetchall()

    group_by_day = sort in ("newest", "oldest")
    day_totals = {}
    if group_by_day and rows:
        days = sorted({r["date"] for r in rows})
        marks = ",".join("?" * len(days))
        for r in db.execute(
            f"SELECT date, SUM(amount) AS total FROM transactions WHERE {where} AND date IN ({marks}) GROUP BY date",
            params + days,
        ):
            day_totals[r["date"]] = r["total"]

    month_start, month_end = an.month_bounds(an.ym_of(date.today()))
    this_month = an.sums(db, uid, month_start, month_end)[tx_type]
    by_category = an.category_breakdown(db, uid, "0000-01-01", "9999-12-31", tx_type)
    args = {k: v for k, v in request.args.items() if k != "page" and v}
    return render_template(
        template, kind=tx_type, rows=rows, count=totals["n"], filtered_total=totals["total"],
        this_month=this_month, by_category=by_category, page=page, pages=pages, args=args,
        sort=sort, group_by_day=group_by_day, day_totals=day_totals,
        categories=CATEGORIES[tx_type], has_filters=any(k != "sort" for k in args),
    )


@app.route("/income")
@login_required
def income_page():
    return list_view("income", "income.html")


@app.route("/expenses")
@login_required
def expenses_page():
    return list_view("expense", "expenses.html")


def parse_tx_form(tx_type):
    form = request.form
    category = form.get("category", "")
    if category not in CATEGORIES[tx_type]:
        return None, "Choose a category from the list."
    try:
        amount = round(float(form.get("amount", "").replace(",", "")), 2)
    except ValueError:
        return None, "Enter the amount as a number, like 250 or 99.50."
    if not 0 < amount <= 1_000_000_000:
        return None, "The amount must be greater than 0."
    if not is_iso_date(form.get("date")):
        return None, "Pick a valid date."
    return {"category": category, "amount": amount, "date": form["date"],
            "note": form.get("note", "").strip()[:200]}, None


def warn_if_over_budget(uid, category, tx_date):
    ym = tx_date[:7]
    for b in an.budget_status(get_db(), uid, ym):
        if b["category"] in (category, an.OVERALL) and b["state"] != "ok":
            name = "overall monthly budget" if b["category"] == an.OVERALL else f"{b['category']} budget"
            verb = "gone over" if b["state"] == "over" else f"used {b['pct']:.0f}% of"
            flash(f"You've {verb} your {name} for {an.month_name(ym)}.", "warning")


def owned_transaction(tx_id):
    row = get_db().execute(
        "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (tx_id, g.user["id"])
    ).fetchone()
    if row is None:
        abort(404)
    return row


@app.post("/transactions/add")
@login_required
def add_transaction():
    tx_type = request.form.get("type")
    if tx_type not in CATEGORIES:
        abort(400)
    fallback = url_for("income_page" if tx_type == "income" else "expenses_page")
    data, error = parse_tx_form(tx_type)
    if error:
        flash(error, "error")
        return redirect(safe_next(fallback))
    db = get_db()
    db.execute(
        "INSERT INTO transactions (user_id, type, category, amount, date, note) VALUES (?, ?, ?, ?, ?, ?)",
        (g.user["id"], tx_type, data["category"], data["amount"], data["date"], data["note"]),
    )
    db.commit()
    flash(f"{tx_type.title()} of {an.fmt_money(data['amount'], g.user['currency'])} added.", "success")
    if tx_type == "expense":
        warn_if_over_budget(g.user["id"], data["category"], data["date"])
    return redirect(safe_next(fallback))


@app.post("/transactions/<int:tx_id>/edit")
@login_required
def edit_transaction(tx_id):
    row = owned_transaction(tx_id)
    fallback = url_for("income_page" if row["type"] == "income" else "expenses_page")
    data, error = parse_tx_form(row["type"])
    if error:
        flash(error, "error")
        return redirect(safe_next(fallback))
    db = get_db()
    db.execute(
        "UPDATE transactions SET category = ?, amount = ?, date = ?, note = ? WHERE id = ? AND user_id = ?",
        (data["category"], data["amount"], data["date"], data["note"], tx_id, g.user["id"]),
    )
    db.commit()
    flash(f"{row['type'].title()} updated.", "success")
    if row["type"] == "expense":
        warn_if_over_budget(g.user["id"], data["category"], data["date"])
    return redirect(safe_next(fallback))


@app.post("/transactions/<int:tx_id>/delete")
@login_required
def delete_transaction(tx_id):
    row = owned_transaction(tx_id)
    db = get_db()
    db.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (tx_id, g.user["id"]))
    db.commit()
    flash(f"{row['type'].title()} deleted.", "info")
    return redirect(safe_next(url_for("income_page" if row["type"] == "income" else "expenses_page")))


# --------------------------------------------------------------------------
# Analytics
# --------------------------------------------------------------------------
@app.route("/analytics")
@login_required
def analytics_page():
    db, uid = get_db(), g.user["id"]
    months = request.args.get("months", 6, type=int)
    if months not in (3, 6, 12):
        months = 6
    end_ym = an.ym_of(date.today())
    series = an.monthly_series(db, uid, months, end_ym)
    start = an.month_bounds(an.shift_ym(end_ym, -(months - 1)))[0]
    end = an.month_bounds(end_ym)[1]
    cats = an.category_breakdown(db, uid, start, end)
    total_income, total_expense = sum(series["income"]), sum(series["expense"])
    chart = dict(series, categories=cats)
    return render_template(
        "analytics.html", months=months, chart=chart, categories=cats,
        total_income=total_income, total_expense=total_expense,
        total_savings=total_income - total_expense, avg_expense=total_expense / months,
        budgets=an.budget_status(db, uid, end_ym),
        insights=an.insights(db, uid, g.user["currency"]),
    )


# --------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------
@app.route("/reports")
@login_required
def reports_page():
    db, uid = get_db(), g.user["id"]
    today = date.today()
    ym = request.args.get("month", "")
    if not an.valid_ym(ym):
        ym = an.ym_of(today)
    year = request.args.get("year", today.year, type=int)
    if not 2000 <= year <= 2100:
        year = today.year
    years = {r["y"] for r in db.execute(
        "SELECT DISTINCT CAST(substr(date, 1, 4) AS INTEGER) AS y FROM transactions WHERE user_id = ?", (uid,))}
    years |= {today.year, year}
    return render_template(
        "reports.html", ym=ym, year=year, years=sorted(years, reverse=True),
        monthly=an.month_report(db, uid, ym), annual=an.annual_report(db, uid, year),
    )


@app.route("/reports/download/<fmt>")
@login_required
def download_report(fmt):
    if fmt not in ("pdf", "excel"):
        abort(404)
    db, uid = get_db(), g.user["id"]
    scope = request.args.get("scope", "month")
    if scope == "year":
        year = request.args.get("year", date.today().year, type=int)
        if not 2000 <= year <= 2100:
            abort(400)
        report, stem = an.annual_report(db, uid, year), f"fintrack-{year}"
    else:
        scope = "month"
        ym = request.args.get("month", "")
        if not an.valid_ym(ym):
            abort(400)
        report, stem = an.month_report(db, uid, ym), f"fintrack-{ym}"
    symbol = g.user["currency"]
    if fmt == "pdf":
        buf = reports.build_pdf(scope, report, g.user["name"], symbol)
        return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=f"{stem}.pdf")
    buf = reports.build_excel(scope, report, g.user["name"], symbol)
    return send_file(
        buf, as_attachment=True, download_name=f"{stem}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
@app.route("/settings")
@login_required
def settings_page():
    rows = get_db().execute("SELECT category, monthly_limit FROM budgets WHERE user_id = ?", (g.user["id"],))
    return render_template("settings.html", budgets={r["category"]: r["monthly_limit"] for r in rows},
                           currencies=CURRENCIES, risk_profiles=advisor.RISK_PROFILES,
                           llm_ready=assistant.llm_configured(), smtp_ready=notify.configured())


@app.post("/settings/profile")
@login_required
def update_profile():
    db = get_db()
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    currency = request.form.get("currency", "")
    if len(name) < 2:
        flash("Enter your name (at least 2 characters).", "error")
    elif not EMAIL_RE.match(email):
        flash("Enter a valid email address.", "error")
    elif currency not in CURRENCIES:
        flash("Choose a currency from the list.", "error")
    elif db.execute("SELECT 1 FROM users WHERE email = ? AND id != ?", (email, g.user["id"])).fetchone():
        flash("Another account already uses that email.", "error")
    else:
        db.execute("UPDATE users SET name = ?, email = ?, currency = ? WHERE id = ?",
                   (name, email, currency, g.user["id"]))
        db.commit()
        flash("Profile saved.", "success")
    return redirect(url_for("settings_page"))


@app.post("/settings/password")
@login_required
def update_password():
    current, new, confirm = (request.form.get(k, "") for k in ("current", "new", "confirm"))
    if not check_password_hash(g.user["password_hash"], current):
        flash("Your current password is incorrect.", "error")
    elif len(new) < 8:
        flash("Use a new password with at least 8 characters.", "error")
    elif new != confirm:
        flash("The two new passwords don't match.", "error")
    else:
        db = get_db()
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new), g.user["id"]))
        db.commit()
        flash("Password changed.", "success")
    return redirect(url_for("settings_page"))


@app.post("/settings/budgets")
@login_required
def update_budgets():
    db, uid = get_db(), g.user["id"]
    for category in [an.OVERALL] + an.EXPENSE_CATEGORIES:
        raw = request.form.get(f"budget_{category}", "").strip().replace(",", "")
        if not raw:
            db.execute("DELETE FROM budgets WHERE user_id = ? AND category = ?", (uid, category))
            continue
        try:
            limit = round(float(raw), 2)
        except ValueError:
            flash(f"The {category.lower()} budget must be a number.", "error")
            return redirect(url_for("settings_page"))
        if not 0 < limit <= 1_000_000_000:
            flash(f"The {category.lower()} budget must be greater than 0.", "error")
            return redirect(url_for("settings_page"))
        db.execute(
            "INSERT INTO budgets (user_id, category, monthly_limit) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, category) DO UPDATE SET monthly_limit = excluded.monthly_limit",
            (uid, category, limit),
        )
    db.commit()
    flash("Budgets saved. You'll get an alert when spending reaches 80% of a limit.", "success")
    return redirect(url_for("settings_page"))


@app.post("/api/theme")
@login_required
def api_theme():
    theme = (request.get_json(silent=True) or {}).get("theme")
    if theme not in ("dark", "light"):
        abort(400)
    db = get_db()
    db.execute("UPDATE users SET theme = ? WHERE id = ?", (theme, g.user["id"]))
    db.commit()
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# AI assistant
# --------------------------------------------------------------------------
CHAT_LIMIT_PER_HOUR = 30


def ai_status():
    ready = assistant.llm_configured()
    return {"llm_ready": ready, "claude_on": ready and bool(g.user["ai_consent"])}


@app.route("/assistant")
@login_required
def assistant_page():
    db = get_db()
    messages = db.execute(
        "SELECT role, content FROM (SELECT * FROM ai_messages WHERE user_id = ? ORDER BY id DESC LIMIT 20) ORDER BY id",
        (g.user["id"],),
    ).fetchall()
    return render_template("assistant.html", snap=advisor.snapshot(db, g.user), messages=messages, **ai_status())


@app.post("/api/ai/chat")
@login_required
def ai_chat():
    question = str((request.get_json(silent=True) or {}).get("message", "")).strip()[:800]
    if not question:
        return jsonify(error="Type a question first."), 400
    db, uid = get_db(), g.user["id"]
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
    used = db.execute("SELECT COUNT(*) AS c FROM ai_messages WHERE user_id = ? AND role = 'user' AND created_at >= ?",
                      (uid, since)).fetchone()["c"]
    if used >= CHAT_LIMIT_PER_HOUR:
        return jsonify(error="You've reached the hourly chat limit. Try again a little later."), 429

    snap = advisor.snapshot(db, g.user)
    reply, mode, notice = None, "builtin", None
    if ai_status()["claude_on"]:
        history = [dict(r) for r in db.execute(
            "SELECT role, content FROM ai_messages WHERE user_id = ? ORDER BY id DESC LIMIT 10", (uid,))][::-1]
        try:
            reply, mode = assistant.ask_claude(g.user, snap, history, question), "claude"
        except assistant.AIUnavailable:
            notice = "Claude can't be reached right now, so this answer comes from FinTrack's built-in planner."
    if reply is None:
        reply = assistant.offline_reply(question, snap, g.user["currency"])
        if notice:
            reply = f"{notice}\n\n{reply}"

    db.execute("INSERT INTO ai_messages (user_id, role, content) VALUES (?, 'user', ?)", (uid, question))
    db.execute("INSERT INTO ai_messages (user_id, role, content) VALUES (?, 'assistant', ?)", (uid, reply))
    db.execute("DELETE FROM ai_messages WHERE user_id = ? AND id NOT IN "
               "(SELECT id FROM ai_messages WHERE user_id = ? ORDER BY id DESC LIMIT 200)", (uid, uid))
    db.commit()
    return jsonify(reply=reply, mode=mode)


@app.post("/api/ai/clear")
@login_required
def ai_clear():
    db = get_db()
    db.execute("DELETE FROM ai_messages WHERE user_id = ?", (g.user["id"],))
    db.commit()
    return jsonify(ok=True)


@app.post("/api/ai/parse")
@login_required
def ai_parse():
    text = str((request.get_json(silent=True) or {}).get("text", ""))
    return jsonify(smart.parse(text))


@app.get("/api/ai/category")
@login_required
def ai_category():
    tx_type = request.args.get("type", "expense")
    if tx_type not in CATEGORIES:
        abort(400)
    return jsonify(category=smart.suggest_category(request.args.get("note", "")[:200], tx_type))


# --------------------------------------------------------------------------
# Bills and reminders (recurring payments)
# --------------------------------------------------------------------------
BILL_TEMPLATES = [
    ("Rent", "Bills", "monthly"), ("Mobile recharge", "Bills", "monthly"), ("Electricity", "Bills", "monthly"),
    ("Internet", "Bills", "monthly"), ("Subscription", "Entertainment", "monthly"), ("Salary", "Salary", "monthly"),
]


def parse_bill_form():
    f = request.form
    title = f.get("title", "").strip()[:60]
    tx_type = f.get("type", "expense")
    if not title:
        return None, "Give the bill a name, like Rent or Mobile recharge."
    if tx_type not in CATEGORIES:
        return None, "Choose whether this is an expense or income."
    if f.get("category") not in CATEGORIES[tx_type]:
        return None, "Choose a category from the list."
    try:
        amount = round(float(f.get("amount", "").replace(",", "")), 2)
    except ValueError:
        return None, "Enter the amount as a number."
    if not 0 < amount <= 1_000_000_000:
        return None, "The amount must be greater than 0."
    if f.get("frequency") not in rec.FREQUENCIES:
        return None, "Choose how often it repeats."
    if not is_iso_date(f.get("next_due")):
        return None, "Pick the next due date."
    try:
        remind_days = int(f.get("remind_days", "3"))
    except ValueError:
        remind_days = 3
    due = date.fromisoformat(f["next_due"])
    return {"title": title, "type": tx_type, "category": f["category"], "amount": amount,
            "frequency": f["frequency"], "next_due": due.isoformat(), "anchor_day": due.day,
            "remind_days": min(max(remind_days, 0), 30), "auto_post": 1 if f.get("auto_post") else 0}, None


def owned_bill(bill_id):
    row = get_db().execute("SELECT * FROM recurring WHERE id = ? AND user_id = ?", (bill_id, g.user["id"])).fetchone()
    if row is None:
        abort(404)
    return row


@app.route("/bills")
@login_required
def bills_page():
    items = rec.upcoming(get_db(), g.user["id"], date.today())
    monthly = sum(rec.monthly_equivalent(i["amount"], i["frequency"]) for i in items if i["type"] == "expense")
    return render_template("bills.html", items=items, monthly_total=monthly, frequencies=rec.FREQUENCIES,
                           templates=BILL_TEMPLATES, smtp_ready=notify.configured())


@app.post("/bills/add")
@login_required
def add_bill():
    data, error = parse_bill_form()
    if error:
        flash(error, "error")
        return redirect(url_for("bills_page"))
    db = get_db()
    db.execute(
        "INSERT INTO recurring (user_id, title, type, category, amount, frequency, next_due, anchor_day, remind_days, auto_post) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (g.user["id"], data["title"], data["type"], data["category"], data["amount"], data["frequency"],
         data["next_due"], data["anchor_day"], data["remind_days"], data["auto_post"]))
    db.commit()
    flash(f"{data['title']} added. I'll remind you {data['remind_days']} day{'s' if data['remind_days'] != 1 else ''} before it's due.", "success")
    return redirect(url_for("bills_page"))


@app.post("/bills/<int:bill_id>/edit")
@login_required
def edit_bill(bill_id):
    owned_bill(bill_id)
    data, error = parse_bill_form()
    if error:
        flash(error, "error")
        return redirect(url_for("bills_page"))
    db = get_db()
    db.execute(
        "UPDATE recurring SET title = ?, type = ?, category = ?, amount = ?, frequency = ?, next_due = ?, anchor_day = ?, "
        "remind_days = ?, auto_post = ?, last_reminded = NULL WHERE id = ? AND user_id = ?",
        (data["title"], data["type"], data["category"], data["amount"], data["frequency"], data["next_due"],
         data["anchor_day"], data["remind_days"], data["auto_post"], bill_id, g.user["id"]))
    db.commit()
    flash(f"{data['title']} updated.", "success")
    return redirect(url_for("bills_page"))


@app.post("/bills/<int:bill_id>/delete")
@login_required
def delete_bill(bill_id):
    row = owned_bill(bill_id)
    db = get_db()
    db.execute("DELETE FROM recurring WHERE id = ? AND user_id = ?", (bill_id, g.user["id"]))
    db.execute("UPDATE transactions SET recurring_id = NULL WHERE recurring_id = ? AND user_id = ?", (bill_id, g.user["id"]))
    db.commit()
    flash(f"{row['title']} removed. Transactions it already recorded were kept.", "info")
    return redirect(url_for("bills_page"))


@app.post("/bills/<int:bill_id>/pay")
@login_required
def pay_bill(bill_id):
    row = owned_bill(bill_id)
    db = get_db()
    rec.mark_paid(db, row, date.today())
    nxt = db.execute("SELECT next_due FROM recurring WHERE id = ?", (bill_id,)).fetchone()["next_due"]
    verb = "received" if row["type"] == "income" else "paid"
    flash(f"{row['title']} marked as {verb} and recorded. Next due {fdate_filter(nxt)}.", "success")
    return redirect(safe_next(url_for("bills_page")))


@app.post("/bills/<int:bill_id>/skip")
@login_required
def skip_bill(bill_id):
    row = owned_bill(bill_id)
    rec.skip(get_db(), row)
    flash(f"Skipped this {row['title']} payment. Nothing was recorded.", "info")
    return redirect(safe_next(url_for("bills_page")))


# --------------------------------------------------------------------------
# Plan: budget suggestions, savings goals, investment ideas
# --------------------------------------------------------------------------
@app.route("/plan")
@login_required
def plan_page():
    return render_template("plan.html", snap=advisor.snapshot(get_db(), g.user), risk_profiles=advisor.RISK_PROFILES)


@app.post("/plan/apply-budget")
@login_required
def apply_budget():
    db, uid = get_db(), g.user["id"]
    plan = advisor.budget_plan(db, uid, date.today(), g.user["savings_rate"])
    if not plan["ok"]:
        flash(plan["reason"], "error")
        return redirect(url_for("plan_page"))
    limits = {an.OVERALL: plan["overall"], **{r["category"]: r["suggested"] for r in plan["rows"]}}
    for category, limit in limits.items():
        if limit <= 0:
            db.execute("DELETE FROM budgets WHERE user_id = ? AND category = ?", (uid, category))
            continue
        db.execute("INSERT INTO budgets (user_id, category, monthly_limit) VALUES (?, ?, ?) "
                   "ON CONFLICT (user_id, category) DO UPDATE SET monthly_limit = excluded.monthly_limit",
                   (uid, category, limit))
    db.commit()
    flash("Suggested budget applied. You can fine-tune any limit in Settings.", "success")
    return redirect(url_for("plan_page"))


def parse_goal_form():
    f = request.form
    name = f.get("name", "").strip()[:60]
    if not name:
        return None, "Give the goal a name, like Emergency fund or New laptop."
    try:
        target = round(float(f.get("target_amount", "").replace(",", "")), 2)
        saved = round(float(f.get("saved_amount", "0").replace(",", "") or 0), 2)
    except ValueError:
        return None, "Enter the amounts as numbers."
    if not 0 < target <= 1_000_000_000:
        return None, "The target must be greater than 0."
    if not 0 <= saved <= 1_000_000_000:
        return None, "The saved amount can't be negative."
    target_date = f.get("target_date", "")
    if target_date and not is_iso_date(target_date):
        return None, "Pick a valid target date."
    return {"name": name, "target": target, "saved": saved, "target_date": target_date or None}, None


def owned_goal(goal_id):
    row = get_db().execute("SELECT * FROM goals WHERE id = ? AND user_id = ?", (goal_id, g.user["id"])).fetchone()
    if row is None:
        abort(404)
    return row


@app.post("/goals/add")
@login_required
def add_goal():
    data, error = parse_goal_form()
    if error:
        flash(error, "error")
    else:
        db = get_db()
        db.execute("INSERT INTO goals (user_id, name, target_amount, saved_amount, target_date) VALUES (?, ?, ?, ?, ?)",
                   (g.user["id"], data["name"], data["target"], data["saved"], data["target_date"]))
        db.commit()
        flash(f"Goal \"{data['name']}\" added.", "success")
    return redirect(url_for("plan_page") + "#goals")


@app.post("/goals/<int:goal_id>/edit")
@login_required
def edit_goal(goal_id):
    owned_goal(goal_id)
    data, error = parse_goal_form()
    if error:
        flash(error, "error")
    else:
        db = get_db()
        db.execute("UPDATE goals SET name = ?, target_amount = ?, saved_amount = ?, target_date = ? "
                   "WHERE id = ? AND user_id = ?",
                   (data["name"], data["target"], data["saved"], data["target_date"], goal_id, g.user["id"]))
        db.commit()
        flash("Goal updated.", "success")
    return redirect(url_for("plan_page") + "#goals")


@app.post("/goals/<int:goal_id>/contribute")
@login_required
def contribute_goal(goal_id):
    goal = owned_goal(goal_id)
    try:
        amount = round(float(request.form.get("amount", "").replace(",", "")), 2)
    except ValueError:
        amount = 0
    if not 0 < amount <= 1_000_000_000:
        flash("Enter an amount greater than 0.", "error")
        return redirect(url_for("plan_page") + "#goals")
    withdraw = request.form.get("action") == "withdraw"
    saved = max(0.0, goal["saved_amount"] + (-amount if withdraw else amount))
    db = get_db()
    db.execute("UPDATE goals SET saved_amount = ? WHERE id = ? AND user_id = ?", (saved, goal_id, g.user["id"]))
    db.commit()
    if not withdraw and saved >= goal["target_amount"]:
        flash(f"You've reached your \"{goal['name']}\" goal. Well done!", "success")
    else:
        flash(f"{'Took out' if withdraw else 'Added'} {an.fmt_money(amount, g.user['currency'])} "
              f"{'from' if withdraw else 'to'} \"{goal['name']}\".", "success")
    return redirect(url_for("plan_page") + "#goals")


@app.post("/goals/<int:goal_id>/delete")
@login_required
def delete_goal(goal_id):
    goal = owned_goal(goal_id)
    db = get_db()
    db.execute("DELETE FROM goals WHERE id = ? AND user_id = ?", (goal_id, g.user["id"]))
    db.commit()
    flash(f"Goal \"{goal['name']}\" deleted.", "info")
    return redirect(url_for("plan_page") + "#goals")


@app.post("/settings/ai")
@login_required
def update_ai():
    f, updates = request.form, {}
    if "risk_profile" in f:
        if f["risk_profile"] not in advisor.RISK_PROFILES:
            abort(400)
        updates["risk_profile"] = f["risk_profile"]
    if "savings_rate" in f:
        try:
            rate = int(f["savings_rate"])
        except ValueError:
            rate = 0
        if not 5 <= rate <= 60:
            flash("Choose a savings target between 5% and 60%.", "error")
            return redirect(safe_next(url_for("settings_page")))
        updates["savings_rate"] = rate
    if f.get("full") == "1":  # the settings form: unchecked boxes are simply absent
        updates["ai_consent"] = 1 if f.get("ai_consent") else 0
        updates["email_reminders"] = 1 if f.get("email_reminders") else 0
    if updates:
        db = get_db()
        # column names come from the fixed keys above, never from user input
        db.execute(f"UPDATE users SET {', '.join(k + ' = ?' for k in updates)} WHERE id = ?",
                   (*updates.values(), g.user["id"]))
        db.commit()
        flash("Assistant settings saved.", "success")
    return redirect(safe_next(url_for("settings_page")))


# --------------------------------------------------------------------------
# Demo data:  flask --app app seed-demo
# --------------------------------------------------------------------------
@app.cli.command("run-scheduled")
def run_scheduled():
    """Record recurring payments that came due and email payment reminders. Run once a day (cron / Task Scheduler)."""
    db, today = get_db(), date.today()
    recorded = emailed = 0
    for u in db.execute("SELECT * FROM users").fetchall():
        recorded += rec.post_due(db, u["id"], today)
        if not u["email_reminders"]:
            continue
        due = [r for r in rec.reminders(db, u["id"], today) if r["last_reminded"] != today.isoformat()]
        if not due:
            continue
        lines = []
        for r in due:
            when = (f"overdue by {-r['days_until']} day{'s' if r['days_until'] != -1 else ''}" if r["days_until"] < 0
                    else "due today" if r["days_until"] == 0
                    else f"due in {r['days_until']} day{'s' if r['days_until'] != 1 else ''} ({fdate_filter(r['next_due'])})")
            lines.append(f"- {r['title']}: {an.fmt_money(r['amount'], u['currency'])}, {when}")
        body = f"Hi {u['name'].split()[0]},\n\nThese payments need your attention:\n\n" + "\n".join(lines) + \
               "\n\nOpen FinTrack > Bills to mark them as paid.\n"
        if not notify.configured():
            print(f"[FinTrack] SMTP is not configured; would remind {u['email']}:\n{body}")
            continue
        try:
            notify.send_email(u["email"], f"FinTrack: {len(due)} payment{'s' if len(due) != 1 else ''} coming up", body)
        except Exception:
            app.logger.exception("Could not send reminders to user %s", u["id"])
            continue
        marks = ",".join("?" * len(due))
        db.execute(f"UPDATE recurring SET last_reminded = ? WHERE id IN ({marks})", (today.isoformat(), *[r["id"] for r in due]))
        db.commit()
        emailed += 1
    print(f"Recorded {recorded} recurring payment(s); sent {emailed} reminder email(s).")


@app.cli.command("seed-demo")
def seed_demo():
    """Create demo@fintrack.app (password: demo12345) with six months of sample data."""
    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE email = 'demo@fintrack.app'").fetchone():
        print("Demo user already exists.")
        return
    rnd = random.Random(7)
    uid = db.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        ("Demo User", "demo@fintrack.app", generate_password_hash("demo12345")),
    ).lastrowid
    today = date.today()
    ranges = {"Food": (80, 650), "Shopping": (400, 4500), "Travel": (60, 2800), "Education": (500, 6000),
              "Bills": (300, 3800), "Healthcare": (150, 2600), "Entertainment": (120, 1500), "Others": (50, 900)}
    weights = {"Food": 9, "Shopping": 4, "Travel": 4, "Education": 1, "Bills": 3, "Healthcare": 1,
               "Entertainment": 3, "Others": 2}
    notes = {"Food": ["Groceries", "Lunch with team", "Dinner out", "Tea and snacks"],
             "Shopping": ["Shoes", "Phone cover", "Clothes", "Home items"],
             "Travel": ["Auto fare", "Fuel", "Bus pass", "Train ticket"],
             "Education": ["Online course", "Books"], "Bills": ["Electricity", "Mobile recharge", "Internet", "Rent share"],
             "Healthcare": ["Pharmacy", "Doctor visit"], "Entertainment": ["Movie", "Streaming", "Games"],
             "Others": ["Gift", "Miscellaneous"]}
    rows = []
    for back in range(5, -1, -1):
        ym = an.shift_ym(an.ym_of(today), -back)
        y, m = an.parse_ym(ym)
        last_day = 28 if back else today.day
        rows.append((uid, "income", "Salary", 52000 + rnd.choice([0, 0, 2000]), f"{ym}-01", "Monthly salary"))
        if rnd.random() < 0.7:
            rows.append((uid, "income", "Freelance", rnd.randint(4000, 14000), f"{ym}-{rnd.randint(1, max(1, last_day)):02d}", "Project payment"))
        n_expenses = rnd.randint(22, 30)
        if not back:  # current month: only as many as would have happened so far
            n_expenses = max(3, round(n_expenses * today.day / 30))
        for _ in range(n_expenses):
            cat = rnd.choices(list(weights), weights=list(weights.values()))[0]
            day = rnd.randint(1, max(1, last_day))
            lo, hi = ranges[cat]
            rows.append((uid, "expense", cat, round(rnd.uniform(lo, hi), 2), f"{ym}-{day:02d}", rnd.choice(notes[cat])))
    db.executemany("INSERT INTO transactions (user_id, type, category, amount, date, note) VALUES (?, ?, ?, ?, ?, ?)", rows)
    db.executemany("INSERT INTO budgets (user_id, category, monthly_limit) VALUES (?, ?, ?)",
                   [(uid, an.OVERALL, 30000), (uid, "Food", 5000), (uid, "Shopping", 6000), (uid, "Entertainment", 2000)])
    for title, category, amount, days_ahead, auto in (
            ("Rent", "Bills", 9000, 2, 0), ("Mobile recharge", "Bills", 299, 1, 0),
            ("Electricity", "Bills", 1450, 9, 0), ("Netflix", "Entertainment", 649, -1, 1)):
        due = today + timedelta(days=days_ahead)
        db.execute("INSERT INTO recurring (user_id, title, type, category, amount, frequency, next_due, anchor_day, "
                   "remind_days, auto_post) VALUES (?, ?, 'expense', ?, ?, 'monthly', ?, ?, 3, ?)",
                   (uid, title, category, amount, due.isoformat(), due.day, auto))
    for name, target, saved, months in (("Emergency fund", 150000, 60000, None), ("Goa trip", 40000, 12000, 5),
                                        ("New laptop", 70000, 20000, 9)):
        when = an.shift_ym(an.ym_of(today), months) + "-15" if months else None
        db.execute("INSERT INTO goals (user_id, name, target_amount, saved_amount, target_date) VALUES (?, ?, ?, ?, ?)",
                   (uid, name, target, saved, when))
    db.commit()
    print("Created demo@fintrack.app with password demo12345")


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
