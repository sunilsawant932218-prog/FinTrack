"""Type-it-in entry: turn "spent 250 on lunch yesterday" into a transaction draft.

Rule-based and fully offline. Nothing is saved here; the app shows the draft in
the add-transaction form so the user confirms it.
"""
import calendar
import re
from datetime import date, timedelta

EXPENSE_KEYWORDS = {
    "Food": ["lunch", "dinner", "breakfast", "brunch", "groceries", "grocery", "restaurant", "cafe", "zomato",
             "swiggy", "snack", "snacks", "tea", "coffee", "milk", "vegetables", "fruits", "biryani", "pizza",
             "burger", "meal", "food", "tiffin", "bakery", "juice", "dining"],
    "Shopping": ["amazon", "flipkart", "myntra", "meesho", "clothes", "clothing", "shirt", "jeans", "shoes",
                 "shopping", "mall", "gadget", "headphones", "electronics", "furniture", "bag"],
    "Travel": ["uber", "ola", "rapido", "auto", "taxi", "cab", "fuel", "petrol", "diesel", "bus", "train",
               "metro", "flight", "toll", "parking", "trip", "hotel", "irctc", "travel", "train ticket",
               "bus ticket", "flight ticket"],
    "Education": ["course", "tuition", "books", "book", "fees", "fee", "school", "college", "exam", "udemy",
                  "coaching", "stationery", "class"],
    "Bills": ["rent", "electricity", "electric", "recharge", "mobile", "wifi", "internet", "broadband",
              "water bill", "gas bill", "lpg", "emi", "insurance", "bill", "bills", "postpaid", "prepaid", "dth",
              "maintenance", "loan", "light bill"],
    "Healthcare": ["doctor", "medicine", "medicines", "pharmacy", "hospital", "medical", "dentist", "clinic",
                   "checkup", "lab", "health", "gym", "vaccine"],
    "Entertainment": ["movie", "movies", "netflix", "spotify", "prime", "hotstar", "game", "games", "concert",
                      "subscription", "youtube", "party", "cinema", "ott", "pub"],
}
INCOME_KEYWORDS = {
    "Salary": ["salary", "payroll", "stipend", "wages", "paycheck"],
    "Freelance": ["freelance", "client", "project", "gig", "consulting", "commission"],
    "Business": ["business", "sales", "customer"],
    "Investments": ["dividend", "interest", "returns", "mutual fund", "maturity", "profit"],
    "Gifts": ["gift", "birthday", "pocket money"],
}
INCOME_WORDS = ["salary", "payroll", "stipend", "received", "credited", "earned", "bonus", "refund", "dividend",
                "interest", "income", "got paid", "paid me", "freelance", "pocket money", "cashback"]

MONTH_RE = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
            r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
MONTHS = {name[:3].lower(): i for i, name in enumerate(calendar.month_name) if name}
FILLER = {"spent", "spend", "paid", "pay", "bought", "buy", "received", "got", "for", "on", "at", "to", "of",
          "rs", "inr", "rupees", "rupee", "was", "the", "a", "an", "my", "i", "me", "in", "from", "by", "credited"}


def _has(text, word):
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def _score(text, table):
    best, best_score = None, 0
    for category, words in table.items():
        score = sum(1 for w in words if _has(text, w))
        if score > best_score:
            best, best_score = category, score
    return best


def suggest_category(note, tx_type="expense"):
    """Best-guess category for a note, or None when nothing matches."""
    return _score((note or "").lower(), INCOME_KEYWORDS if tx_type == "income" else EXPENSE_KEYWORDS)


def _extract_date(text, today):
    """Return (date or None, text with the date words removed)."""
    def cut(m):
        return text[:m.start()] + " " + text[m.end():]

    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3])), cut(m)
        except ValueError:
            pass
    if (m := re.search(r"\bday before yesterday\b", text)):
        return today - timedelta(days=2), cut(m)
    if (m := re.search(r"\byesterday\b", text)):
        return today - timedelta(days=1), cut(m)
    if (m := re.search(r"\btoday\b", text)):
        return today, cut(m)
    if (m := re.search(r"\b(\d{1,3})\s+days?\s+ago\b", text)):
        return today - timedelta(days=int(m[1])), cut(m)

    for pattern, day_i, mon_i, yr_i in (
        (rf"\b(?:on\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTH_RE})\b\.?(?:,?\s+(\d{{4}}))?", 1, 2, 3),
        (rf"\b(?:on\s+)?({MONTH_RE})\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", 2, 1, 3),
    ):
        m = re.search(pattern, text)
        if not m:
            continue
        try:
            year = int(m[yr_i]) if m[yr_i] else today.year
            found = date(year, MONTHS[m[mon_i][:3]], int(m[day_i]))
            if not m[yr_i] and found > today:
                found = date(year - 1, found.month, found.day)  # "on 28 dec" in November means last December
            return found, cut(m)
        except ValueError:
            continue
    return None, text


def _extract_amount(text):
    suffix = r"\s*(k|lakhs?|l|cr)?(?:\s*(?:rs\.?|inr|rupees?))?"
    m = re.search(rf"(?:₹|rs\.?|inr|\$|€|£)\s*(\d[\d,]*(?:\.\d+)?){suffix}", text, re.I)
    if not m:
        m = re.search(rf"(?<![\w.])(\d[\d,]*(?:\.\d+)?){suffix}(?![\w])", text, re.I)
    if not m:
        return None, text
    amount = float(m[1].replace(",", ""))
    mult = {"k": 1e3, "l": 1e5, "lakh": 1e5, "lakhs": 1e5, "cr": 1e7}.get((m[2] or "").lower(), 1)
    return round(amount * mult, 2), text[:m.start()] + " " + text[m.end():]


def parse(text, today=None):
    today = today or date.today()
    original = " ".join((text or "").split())[:200]
    lowered = original.lower()
    when, rest = _extract_date(lowered, today)
    amount, rest = _extract_amount(rest)
    if not amount or amount <= 0:
        return {"ok": False, "error": "I couldn't find an amount. Try something like \"spent 250 on lunch yesterday\"."}
    tx_type = "income" if any(_has(lowered, w) for w in INCOME_WORDS) else "expense"
    category = suggest_category(lowered, tx_type)
    words = [w for w in re.findall(r"[a-z0-9'&+-]+", rest) if w not in FILLER]
    note = " ".join(words).strip()
    note = (note[:1].upper() + note[1:])[:80]
    return {
        "ok": True, "type": tx_type, "amount": amount, "date": (when or today).isoformat(),
        "category": category or "Others", "note": note, "guessed_category": category is None,
    }
