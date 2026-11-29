import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    content: str
    page_number: int | None
    section_name: str | None


def _word_overlap(text: str, budget: int) -> str:
    """Keep complete trailing words that fit the overlap budget."""
    if budget <= 0:
        return ""
    start = max(0, len(text) - budget)
    if start and not text[start - 1].isspace():
        while start < len(text) and not text[start].isspace():
            start += 1
    return text[start:].lstrip()


def chunk_text(
    text: str,
    page_number: int | None,
    section_name: str | None,
    chunk_size: int,
    overlap: int,
) -> list[Chunk]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be non-negative and smaller than chunk_size")

    chunks = []
    current = ""
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            continue
        separator = "\n"
        for unit in re.split(r"(?<=[.!?]) +", line):
            if current and len(current) + 1 + len(unit) > chunk_size:
                chunks.append(Chunk(current, page_number, section_name))
                overlap_size = min(overlap, chunk_size - len(unit) - 1)
                current = _word_overlap(current, overlap_size)

            while len(unit) > chunk_size:
                # PDF extractors can return an entire paragraph as one line.
                # Prefer a space to cutting a name, amount or other searchable word.
                boundary = unit.rfind(" ", 0, chunk_size + 1)
                if boundary > 0:
                    part = unit[:boundary]
                    repeated = _word_overlap(part, overlap)
                    unit = unit[boundary + 1 :]
                    if repeated and len(repeated) < len(part):
                        # Ensure the next chunk can include at least one new word.
                        next_word = unit.partition(" ")[0]
                        if len(repeated) + 1 + len(next_word) <= chunk_size:
                            unit = f"{repeated} {unit}"
                else:
                    part = unit[:chunk_size]
                    unit = unit[chunk_size - overlap :]
                chunks.append(Chunk(part, page_number, section_name))

            current = (current + separator + unit).strip() if current else unit.strip()
            separator = " "

    if current:
        chunks.append(Chunk(current, page_number, section_name))
    return chunks
