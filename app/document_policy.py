import re
from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PolicyMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    document_family_id: UUID | None = None
    version: str | None = Field(default=None, min_length=1, max_length=80)
    valid_from: date | None = None
    valid_to: date | None = None
    open_ended: bool = False
    published_at: date | None = None
    supersedes_id: UUID | None = None
    status: Literal["unknown", "draft", "published", "superseded", "withdrawn"] = "unknown"
    applicable_scope: str | None = Field(default=None, min_length=1, max_length=500)
    verified: bool = False

    @model_validator(mode="after")
    def validate_interval(self) -> Self:
        if self.open_ended and (self.valid_from is None or self.valid_to is not None):
            raise ValueError("Open-ended validity requires a start date and no end date")
        if self.valid_from and self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("The exclusive end date must be after the start date")
        return self

    def effective_on(self, day: date) -> bool:
        return (
            self.status != "draft"
            and (self.status not in {"superseded", "withdrawn"} or self.valid_to is not None)
            and self.valid_from is not None
            and self.valid_from <= day
            and (self.open_ended or (self.valid_to is not None and day < self.valid_to))
        )

    def overlaps(self, other: Self) -> bool:
        if self.valid_from is None or other.valid_from is None:
            return False
        shared_start = max(self.valid_from, other.valid_from)
        return self.effective_on(shared_start) and other.effective_on(shared_start)


_DECLARATION = re.compile(
    r"(?:^|\|)\s*(effective(?: date)?|valid from|valid to|published(?: on)?|version)"
    r"(?:\s*:\s*|\s+)([^|]+)$", re.IGNORECASE,
)
_FIELDS = {
    "effective": "valid_from", "effective date": "valid_from", "valid from": "valid_from",
    "valid to": "valid_to", "published": "published_at", "published on": "published_at",
    "version": "version",
}


def extract_policy_metadata(text: str) -> PolicyMetadata | None:
    """Capture unambiguous front-matter declarations for later user verification."""
    declarations: dict[str, set[str]] = {}
    open_declaration = False
    for line in text.splitlines()[:18]:
        # Exact front-matter declarations only. An absent end is still unknown.
        if line.strip().casefold().removesuffix(".") in {
            "validity is open-ended", "validity: open-ended", "valid to: open-ended",
        }:
            open_declaration = True
            continue
        match = _DECLARATION.search(line.strip())
        if match:
            key = _FIELDS[match[1].lower()]
            declarations.setdefault(key, set()).add(match[2].strip())
    fields = {}
    for key, values in declarations.items():
        if len(values) != 1:
            continue
        value, = values
        if key == "version":
            if re.fullmatch(r"[\w.-]{1,80}", value):
                fields[key] = value
            continue
        for layout in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y"):
            try:
                fields[key] = datetime.strptime(value, layout).date()
                break
            except ValueError:
                continue
    if open_declaration and fields.get("valid_from") and "valid_to" not in declarations:
        fields["open_ended"] = True
    if fields.get("valid_from") and fields.get("valid_to") and fields["valid_to"] <= fields["valid_from"]:
        del fields["valid_from"], fields["valid_to"]
    return PolicyMetadata.model_validate(fields) if fields else None
