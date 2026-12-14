"""Parse calendar expressions only. Applicability remains a metadata decision."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from string import punctuation

from app.core.timing import timed
from app.api.schemas import ChatRequest


@dataclass(frozen=True)
class TemporalScope:
    day: date | None
    reason: str
    comparison: bool = False
    warning: str | None = None


def _shift(day: date, amount: int, unit: str) -> date:
    if unit in ("day", "week"):
        return day + timedelta(days=amount * (7 if unit == "week" else 1))
    years, month = divmod(day.month - 1 + amount * (12 if unit == "year" else 1), 12)
    year = day.year + years
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def calendar_dates(words: list[str], today: date) -> tuple[set[date], bool]:
    explicit: set[date] = set()
    relative: set[date] = set()
    months = {date(2000, i, 1).strftime(fmt).lower()
              for i in range(1, 13) for fmt in ("%b", "%B")}
    for i, word in enumerate(words):
        try:
            if len(word) == 10 and word[4] in "-/":
                explicit.add(date.fromisoformat(word.replace("/", "-")))
            if word in months:
                for start in (i - 1, i):
                    if start < 0 or start + 2 >= len(words):
                        continue
                    a, b, year = words[start:start+3]
                    day = b if a == word else a
                    if day.endswith(("st", "rd", "nd", "th")):
                        day = day[:-2]
                    if day.isdigit() and year.isdigit() and len(year) == 4:
                        month = datetime.strptime(word, "%b" if len(word) == 3 else "%B").month
                        explicit.add(date(int(year), month, int(day)))
            if word in {"yesterday", "today", "tomorrow"}:
                relative.add(today + timedelta(days={"yesterday": -1, "today": 0, "tomorrow": 1}[word]))
            unit = word.removesuffix("s")
            if i and unit in {"day", "week", "month", "year"}:
                prev = words[i-1]
                if prev in {"last", "next"}:
                    relative.add(_shift(today, -1 if prev == "last" else 1, unit))
                elif prev.isdigit() and len(prev) <= 4:
                    if words[i+1:i+2] == ["ago"]:
                        relative.add(_shift(today, -int(prev), unit))
                    elif i >= 2 and words[i-2] == "in":
                        relative.add(_shift(today, int(prev), unit))
        except (ValueError, OverflowError):
            return set(), True
    return explicit | relative, False


@timed("calendar")
def resolve_scope(request: ChatRequest, now: datetime | None = None) -> TemporalScope:
    offset = timezone(timedelta(minutes=request.utc_offset_minutes))
    today = (now or datetime.now(UTC)).astimezone(offset).date()
    words = [w.lower().strip(punctuation) for w in request.question.split()]
    dates, invalid = calendar_dates(words, today)
    terms = set(words)
    comparison = len(dates) > 1 or bool(terms & {"compare", "comparison", "versus", "vs", "contrast"}) or (
        bool(terms & {"versions", "revisions", "policies"}) and
        bool(terms & {"across", "between", "change", "changed", "changes", "history", "over", "all"})
    )
    if not dates and not invalid and not comparison and terms & {"current", "currently", "now", "presently", "latest"}:
        dates.add(today)
    if request.effective_on:
        warning = None
        if comparison or invalid or dates - {request.effective_on}:
            warning = f"Manual date {request.effective_on} takes priority. Clear it to use the question's date or compare versions."
        return TemporalScope(request.effective_on, "Manual filter", warning=warning)
    if not (request.automatic or request.mode in {"auto", "agent"}):
        return TemporalScope(None, "No date filter")
    if invalid:
        return TemporalScope(None, "Invalid date", warning="Invalid calendar date. Select a valid effective date.")
    if comparison:
        return TemporalScope(None, "Comparison across versions", True)
    if dates:
        return TemporalScope(next(iter(dates)), f"Question date · {offset}")
    return TemporalScope(None, "No date filter")


def apply_scope(request: ChatRequest) -> TemporalScope:
    scope = resolve_scope(request)
    if scope.reason == "Invalid date":
        from fastapi import HTTPException
        raise HTTPException(422, scope.warning)
    request.effective_on = scope.day
    if scope.comparison:
        request.limit = max(request.limit, 12)
    return scope
