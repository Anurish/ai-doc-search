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
    dates: tuple[date, ...] = ()
    interval: bool = False
    all_versions: bool = False
    today: date | None = None

    def allows_recovery(self, metadata):
        # A dated or historical request keeps its own scope. For an undated
        # follow-up do not restore expired, future or withdrawn policies.
        if self.today and not self.comparison and (
            metadata.valid_from or metadata.valid_to or metadata.status in {"draft", "withdrawn", "superseded"}
        ):
            return metadata.effective_on(self.today)
        return self.applies(metadata)

    def applies(self, metadata):
        if self.day:
            return metadata.effective_on(self.day)
        if self.interval:
            return bool(metadata.valid_from and metadata.valid_from <= self.dates[-1]
                        and metadata.effective_on(max(self.dates[0], metadata.valid_from)))
        if self.dates:
            return any(metadata.effective_on(day) for day in self.dates)
        if self.all_versions:
            return True
        return not (self.today and metadata.valid_from and metadata.valid_from > self.today)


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
    if len(dates) > 1:
        ordered = tuple(sorted(dates))
        interval = len(ordered) == 2 and bool(
            terms & {"through", "until", "during", "range", "throughout"} or
            ("from" in terms and "to" in terms)
        )
        reason = ("Inclusive range " if interval else "Specific dates ") + ", ".join(map(str, ordered))
        return TemporalScope(None, reason, True, dates=ordered, interval=interval)
    if dates:
        return TemporalScope(next(iter(dates)), f"Question date · {offset}")
    all_versions = bool(terms & {"versions", "revisions", "editions", "history"})
    if comparison or all_versions:
        return TemporalScope(None, "Comparison across versions", True, all_versions=all_versions, today=today)
    return TemporalScope(None, "No date filter", today=today)


def apply_scope(request: ChatRequest) -> TemporalScope:
    scope = resolve_scope(request)
    if scope.reason == "Invalid date":
        from fastapi import HTTPException
        raise HTTPException(422, scope.warning)
    request.effective_on = scope.day
    if scope.comparison:
        request.limit = max(request.limit, 12)
    return scope

async def select_versions(session, documents, temporal: TemporalScope, question: str):
    """Restrict authorized IDs before either retrieval channel or research tools."""
    from sqlalchemy import func, select
    from app.document_policy import PolicyMetadata
    from app.models.documents import ExtractedSection

    eligible = {key: doc for key, doc in documents.items()
                if temporal.applies(PolicyMetadata.model_validate(doc.policy_metadata or {}))}
    if not temporal.comparison or len(eligible) < 2:
        return eligible
    # Prefer an explicit family. For older uploads use identical front matter
    # preceding a version declaration as a grouping hint, never as validity.
    headers = await session.execute(select(
        ExtractedSection.document_id, func.left(ExtractedSection.content, 1000),
    ).where(ExtractedSection.document_id.in_(eligible), ExtractedSection.position == 0))
    groups = {}
    words = {w.casefold().strip(punctuation) for w in question.split()}
    matches = set()
    phrase_hits = {}
    tokens = [w.casefold().strip(punctuation) for w in question.split()]
    phrases = {" ".join(triple) for triple in zip(tokens, tokens[1:], tokens[2:])
               if all(w.isalpha() and len(w) >= 3 for w in triple)}
    for key, header in headers:
        lines = [line.strip().casefold() for line in header.splitlines()[:12]]
        prefix = []
        for line in lines:
            if line.startswith(("version:", "version ")):
                break
            prefix.append(line)
        else:
            prefix = []
        title = " ".join(prefix)
        family = (eligible[key].policy_metadata or {}).get("document_family_id") or title or key
        groups.setdefault(family, []).append(key)
        if temporal.dates and phrases:
            body = " " + " ".join(w.casefold().strip(punctuation) for w in header.split()) + " "
            for phrase in phrases:
                if f" {phrase} " in body:
                    phrase_hits.setdefault(phrase, {}).setdefault(family, set()).add(key)
        names = set((title + " " + eligible[key].original_filename.casefold().replace("-", " ")).split())
        if any(len(word) > 3 for word in (names & words) - {"policy", "document", "version", "controlled"}):
            matches.add(family)
    # Untitled requests can still name a benefit or obligation verbatim.
    # Require the same phrase in distinct editions and a unique family.
    if not matches:
        matches = {family for hits in phrase_hits.values() for family, ids in hits.items()
                   if len(ids) >= 2}
    if len(matches) == 1:
        family, = matches
        if len(groups[family]) > 1:
            return {key: eligible[key] for key in groups[family]}
    return eligible
