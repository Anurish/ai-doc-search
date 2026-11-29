"""Resolve source references against filenames visible in the current workspace."""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath
from uuid import UUID

from app.models.documents import Document, DocumentStatus

_WORD = re.compile(r"[^\W_]+")
_FILE = re.compile(r"\b(pdf|docx|xlsx|xls|pptx|csv|document|file)\b")
_RESUME = re.compile(r"\b(?:resume|cv|curriculum vitae)\b")
_ALL_SOURCES = re.compile(
    r"\b(?:(?:across|search|use|read|summari[sz]e|in|from|consider) (?:all|every) "
    r"(?:the |my |workspace )?(?:documents?|files?|pdfs?)|across (?:the |this )?workspace)\b"
)
_LEADING_WORDS = set(
    "a an the my our your this that these those me please only just all any current selected "
    "uploaded attached named called read use open review describe explain summarize summarise "
    "of from for about across at in on to with using within and or versus vs compare between "
    "does did do is was are were can could will would what which how why where when who "
    "says say mentions mention lists list give show check it as per according "
    "exclude excluding except skip ignore without not but".split()
)
_EXCLUDED = re.compile(
    r"\b(?:exclude|excluding|except|ignore|skip|without|not(?: from| in)?)"
    r"(?:\s+(?:the|my|our|any|file|document))*\s+$"
)
_SINGULAR_SOURCE = re.compile(
    r"\b(?:this|the|my|that|selected|read)\s+(pdf|docx|xlsx|xls|pptx|csv|file|document)\b"
)
_CHOOSE_SOURCE = re.compile(
    r"^\s*(?:(?:hello|hey)[,\s]+)?(?:(?:could|would|can|will) you\s+)?"
    r"(?:(?:please|only|just)\s+)*(?:read|use|focus on|switch to)\s+"
    r"(?:(?:me|only|just|my|our|the|this)\s+)*"
    r"(?P<label>[\w.-]+(?:\s+[\w.-]+){0,12}?)"
    r"(?:\s+(?:only|for me))?(?:[.!?]*$|,\s*|\s+and\s+(?:tell|show|give|answer|explain)\b)"
)
_CONTENT_OR_GENERIC = re.compile(
    r"\b(?:sections?|pages?|slides?|rows?|chapters?|paragraphs?|lines?|headings?|tables?|"
    r"pdfs?|docx|xlsx|xls|pptx|csv|documents?|files?|sources?|workspace|them|it)\b"
)
_SOURCE_PREFIX = re.compile(
    r"(?:\b(?:in|from|within|using|tell me about|read|review|summari[sz]e|describe|use|named|called)"
    r"(?:\s+(?:me|only|the|my|our|this|file|document))*)\s+[\"']?$"
)


def _fold(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )


def _terms(text: str) -> tuple[str, ...]:
    # A CV is often uploaded as e.g. "Jane_Doe_CV.pdf".
    text = _fold(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text))
    text = _RESUME.sub("resume", text.replace("_", " "))
    return tuple(_WORD.findall(text))


@dataclass(frozen=True)
class _Reference:
    start: int
    end: int
    label: str
    terms: tuple[str, ...]
    extension: str = ""
    literal: bool = False


@dataclass
class DocumentScope:
    document_ids: list[UUID]
    question: str
    clarification: str | None = None


def _references(text: str, documents: Sequence[Document]) -> list[_Reference]:
    refs: list[_Reference] = []
    for match in _FILE.finditer(text):
        start, end = match.span()
        extension = match[0] if match[0] not in {"document", "file"} else ""
        literal = bool(extension and start and text[start - 1] == ".")
        # Walk back to the start of "the Q4 revenue pdf" or "from Q4 revenue.pdf".
        cursor = start
        for word in reversed(list(_WORD.finditer(text, 0, start))):
            gap = text[word.end():cursor]
            if re.search(r"[^\s._-]", gap) or word[0] in _LEADING_WORDS:
                break
            if _FILE.fullmatch(word[0]):
                break
            cursor = word.start()
        terms = _terms(text[cursor:start])
        if terms:
            refs.append(_Reference(cursor, end, text[cursor:end], terms, extension, literal))

    # Exact uploaded names can contain spaces, punctuation, or stop words.
    # Also recognize a stem following a source cue, e.g. "from Annual Report".
    for document in documents:
        name = _fold(document.original_filename)
        path = PurePath(name)
        for label, literal in ((name, True), (path.stem, False)):
            for match in re.finditer(r"(?<!\w)" + re.escape(label) + r"(?!\w)", text):
                if not literal and not _SOURCE_PREFIX.search(text[:match.start()]):
                    continue
                refs.append(_Reference(
                    *match.span(), match[0], _terms(path.stem),
                    path.suffix.lstrip(".") if literal else "", literal,
                ))

    for match in _RESUME.finditer(text):
        # Distinguish references to a résumé from commands like "resume processing".
        prefix = text[:match.start()]
        if _SOURCE_PREFIX.search(prefix) or re.search(r"\b(?:the|my|your|our|a)\s+$", prefix):
            refs.append(_Reference(*match.span(), match[0], ("resume",)))

    if not refs and (choice := _CHOOSE_SOURCE.search(text)):
        label = choice["label"].rstrip(".")
        if label and not _CONTENT_OR_GENERIC.search(label):
            start = choice.start("label")
            refs.append(_Reference(start, start + len(label), label, _terms(label)))

    # Prefer the whole source phrase to nested names and aliases within it.
    result: list[_Reference] = []
    for ref in sorted(refs, key=lambda item: (item.start, -item.end)):
        if not result or ref.start >= result[-1].end:
            result.append(ref)
    return result


def resolve_document_scope(
    question: str,
    documents: Sequence[Document],
    selected: list[UUID] | None,
    previous: list[UUID],
) -> DocumentScope:
    text = _fold(question)
    active = list(dict.fromkeys(selected if selected is not None else previous))
    if not selected and _ALL_SOURCES.search(text):
        active = []
    scope = DocumentScope(active, question)
    candidates = [doc for doc in documents if not selected or doc.id in selected]
    refs = _references(text, documents)
    resolved: list[UUID] = []
    excluded: set[UUID] = set()
    for ref in refs:
        matches = []
        for doc in candidates:
            path = PurePath(_fold(doc.original_filename))
            if ref.extension and path.suffix != "." + ref.extension:
                continue
            if ref.literal:
                same_source = path.name == ref.label
            else:
                stem = _terms(PurePath(doc.original_filename).stem)
                same_source = any(
                    stem[index:index + len(ref.terms)] == ref.terms for index in range(len(stem))
                )
            if same_source:
                matches.append(doc)
        if len(matches) != 1:
            if matches:
                names = ", ".join(sorted(doc.original_filename for doc in matches)[:5])
                if len(matches) > 5:
                    names += f" and {len(matches) - 5} more"
                scope.clarification = (
                    f"Which file did you mean by “{ref.label}”? I found {names}. "
                    "Select one in the source picker."
                )
            else:
                location = "your selected sources" if selected else "this workspace"
                scope.clarification = (
                    f"I couldn't find “{ref.label}” in {location}. "
                    "Select the file in the source picker or give its uploaded filename."
                )
            return scope
        if _EXCLUDED.search(text[:ref.start]):
            excluded.add(matches[0].id)
        else:
            resolved.append(matches[0].id)
    if refs:
        allowed = resolved or active or [doc.id for doc in candidates]
        scope.document_ids = [doc_id for doc_id in dict.fromkeys(allowed) if doc_id not in excluded]
        if not scope.document_ids:
            scope.document_ids = active
            scope.clarification = "There are no files left in that selection. Choose a source."
            return scope
        for ref in reversed(refs):
            if negative := _EXCLUDED.search(text[:ref.start]):
                text = text[:negative.start()].rstrip(" ,") + text[ref.end:]
            else:
                text = text[:ref.start] + "document" + text[ref.end:]
        scope.question = text
    elif not active and (generic := _SINGULAR_SOURCE.search(text)):
        extension = generic[1]
        matches = [
            doc for doc in candidates if extension in {"document", "file"}
            or PurePath(doc.original_filename.casefold()).suffix == "." + extension
        ]
        if len(matches) == 1:
            scope.document_ids = [matches[0].id]
        else:
            scope.clarification = (
                "Which file should I use? Choose one in the source picker or give its filename."
                if matches else "I couldn't find a matching file in this workspace."
            )
            return scope

    by_id = {doc.id: doc for doc in documents}
    for doc_id in scope.document_ids:
        doc = by_id.get(doc_id)
        if doc is None:
            scope.clarification = "A selected source is no longer available. Choose another file."
            break
        if doc.status != DocumentStatus.COMPLETED.value:
            scope.clarification = (
                f"Processing failed for {doc.original_filename}. Retry it in Documents."
                if doc.status == DocumentStatus.FAILED.value
                else f"{doc.original_filename} is still processing. Try again when it is ready."
            )
            break
    return scope
