import re
from dataclasses import dataclass
from calendar import month_name, month_abbr
from datetime import date
from math import sqrt
from typing import Protocol

from app.core.timing import timed
from app.api.routes.retrieval import Source


class QueryEmbeddingProvider(Protocol):
    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]: ...


@dataclass(frozen=True)
class Finding:
    source_id: str
    text: str
    score: float


@dataclass(frozen=True)
class LocalEvidence:
    findings: list[Finding]
    sources: list[Source]
    sufficient: bool
    embedding_used: bool
    conflict: bool = False


_STOP = {
    "a", "about", "after", "all", "an", "and", "are", "as", "at", "be", "before",
    "by", "can", "company", "does", "do", "for", "from", "get", "has", "have", "how",
    "i", "in", "into", "is", "it", "may", "must", "of", "on", "or", "our", "paid",
    "per", "required", "should", "the", "their", "them", "there", "this", "to", "under",
    "was", "what", "when", "which", "who", "why", "with", "would", "you", "employee",
    "employees", "person", "people", "individual", "duty", "duties", "perform", "performs",
    # Broad neighboring-section terms should not make an adjacent rule appear
    # to answer a query that asks about a specific expense or policy topic.
    "business", "busines", "travel", "currently", "current", "applicable", "today", "policy",
    "version", "date", "eligible", "applies", "governed", "applied", "effective", "receive", "did", "many", "year",
}
_TOKEN = re.compile(r"[a-z0-9]+(?:['’-][a-z0-9]+)?", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")
_HEADING = re.compile(r"^\d+(?:\.\d+)*[.)]?\s+[A-Z].{1,119}$")


def _tokens(text: str) -> set[str]:
    normalized = set()
    for match in _TOKEN.finditer(text):
        token = match.group().lower().replace("’", "'")
        if token.endswith("'s"):
            token = token[:-2]
        elif token.endswith("ibility") and len(token) > 9:
            token = token[:-7] + "ible"
        elif token.endswith("ies") and len(token) > 5:
            token = token[:-3] + "y"
        elif token.endswith("ic") and len(token) > 7:
            token = token[:-2]
        elif token.endswith("s") and len(token) > 4:
            token = token[:-1]
        normalized.add(token)
    return normalized - _STOP


def _cosine(left: list[float], right: list[float]) -> float:
    denominator = sqrt(sum(value * value for value in left) * sum(value * value for value in right))
    return sum(a * b for a, b in zip(left, right, strict=True)) / denominator if denominator else 0.0


def _candidate_sentences(source: Source) -> list[tuple[str | None, str]]:
    heading = source.section
    candidates: list[tuple[str | None, str]] = []
    lines = source.text.splitlines()
    # Join soft PDF line wraps before splitting sentences. Preserve numbered boundaries.
    paragraphs: list[str] = []
    if source.policy_metadata and source.page:
        # A repeated publication header is not part of a numbered rule.
        start = next((i for i, line in enumerate(lines) if _HEADING.fullmatch(line.strip())
                      and not line.endswith((".", "!", "?"))), 0)
        if start and not any(line.endswith((".", "!", "?")) for line in lines[:start]):
            lines = lines[start:]
    for raw in lines:
        line = raw.strip()
        if source.page and re.search(r"\bPage\s+\d+\s+of\s+\d+$", line, re.I):
            continue
        if source.policy_metadata and line.partition(":")[0].lower() in {
            "version", "valid from", "valid to", "published on", "effective date",
        }:
            continue
        if (source.page and paragraphs and line and not _HEADING.fullmatch(line)
                and not _HEADING.fullmatch(paragraphs[-1]) and not paragraphs[-1].endswith((".", "?", "!", ":"))
                and (line[0].islower() or line[0].isdigit() or paragraphs[-1].endswith((" before", " after", " on", " by")))):
            paragraphs[-1] += " " + line
        else:
            paragraphs.append(line)
    for line in paragraphs:
        line = " ".join(line.split()).strip()
        if not line:
            continue
        if len(line) <= 120 and _HEADING.fullmatch(line) and not line.endswith((".", "?", "!")):
            heading = line
            continue
        for sentence in _SENTENCE.split(line):
            sentence = sentence.strip(" \t-*•")
            if sentence:
                candidates.append((heading, sentence))
    return candidates


def _context_window(candidates: list[tuple[Source, str | None, str]], index: int) -> list[int]:
    """Return a small same-source, same-section window around a sentence.

    Search chunks often split a single policy rule across adjacent sentences (for
    example, a reimbursement cap followed by an exclusion or expiry). Keeping a
    one-sentence window lets BGE rank the rule in context without turning a page
    into the answer.
    """
    source, heading, _ = candidates[index]
    indices = [index]
    for neighbor in (index - 1, index + 1):
        if 0 <= neighbor < len(candidates):
            other_source, other_heading, _ = candidates[neighbor]
            if other_source.source_id == source.source_id and other_heading == heading:
                indices.append(neighbor)
    return sorted(indices)


@timed("evidence")
async def select_local_evidence(
    question: str,
    sources: list[Source],
    embedder: QueryEmbeddingProvider | None,
    *,
    max_findings: int = 5,
    comparison: bool = False,
) -> LocalEvidence:
    candidates = [
        (source, heading, sentence)
        for source in sources
        for heading, sentence in _candidate_sentences(source)
    ]
    if not candidates:
        return LocalEvidence([], [], False, False)

    query_terms = _tokens(question)
    if any(source.policy_metadata for source in sources):
        calendar = {m.lower() for m in (*month_name, *month_abbr)}
        if query_terms & calendar or any(len(t) == 10 and t.count("-") == 2 for t in query_terms):
            query_terms = {t for t in query_terms if t not in calendar and not t[0].isdigit()}
    focal_terms = {term for term in query_terms if len(term) >= 6}
    question_vector = None
    vectors: list[list[float]] = []
    context_vectors: list[list[float]] = []
    contexts = [_context_window(candidates, index) for index in range(len(candidates))]
    context_texts = [
        " ".join(filter(None, (candidates[index][1], *(candidates[item][2] for item in window))))
        for index, window in enumerate(contexts)
    ]
    embedding_used = False
    if embedder is not None:
        try:
            query_vectors = await embedder.embed([question], query=True)
            # Keep sentence vectors free of heading text. Headings still inform
            # the query-window score, but must not make every neighboring rule
            # under a broad heading appear semantically related.
            passage_texts = [sentence for _, _, sentence in candidates]
            encoded = await embedder.embed(passage_texts + context_texts, query=False)
            vectors, context_vectors = encoded[:len(candidates)], encoded[len(candidates):]
            if query_vectors and len(vectors) == len(candidates) and len(context_vectors) == len(candidates):
                question_vector = query_vectors[0]
                embedding_used = True
        except (RuntimeError, ValueError, OSError):
            vectors = []
            question_vector = None

    ranked: list[tuple[float, float, float, Source, str | None, str, set[str], list[int], int]] = []
    for index, (source, heading, sentence) in enumerate(candidates):
        window = contexts[index]
        context_terms = set().union(*(_tokens(candidates[item][2]) for item in window))
        overlap = query_terms & context_terms
        lexical = len(overlap) / max(1, len(query_terms))
        semantic = _cosine(question_vector, vectors[index]) if question_vector is not None else 0.0
        contextual_semantic = (
            _cosine(question_vector, context_vectors[index]) if question_vector is not None else 0.0
        )
        # A semantic match helps rank paraphrases but cannot establish local support on its own.
        score = 0.68 * max(semantic, contextual_semantic) + 0.32 * lexical if embedding_used else lexical
        ranked.append((score, max(semantic, contextual_semantic), lexical, source, heading, sentence, overlap, window, index))
    ranked.sort(key=lambda row: (row[0], row[2], row[1]), reverse=True)

    # For one dated policy, distinguish a matching section title from an
    # incidental word in a neighboring procedure. Keep independent anchors.
    sections = {heading for _, heading, _ in candidates if heading}
    anchors = {h: _tokens(h) & query_terms for h in sections}
    matched = set().union(*anchors.values())
    focused = bool(matched and len({s.document_id for s in sources}) == 1 and sources[0].policy_metadata)
    selected = []
    covered_terms: set[str] = set()
    seen = set()
    rendered_sentence_indices: set[int] = set()
    for row in ranked:
        score, semantic, lexical, source, heading, sentence, overlap, window, sentence_index = row
        identity = (source.source_id, sentence)
        if identity in seen:
            continue
        if focused and not anchors.get(heading) and not (overlap & (focal_terms - matched)):
            continue
        if not overlap:
            continue
        direct_overlap = query_terms & _tokens(sentence)
        anchored_neighbor = False
        if embedding_used:
            for neighbor_index in window:
                if neighbor_index == sentence_index:
                    continue
                neighbor_overlap = query_terms & _tokens(candidates[neighbor_index][2])
                if neighbor_overlap and _cosine(vectors[sentence_index], vectors[neighbor_index]) >= 0.50:
                    anchored_neighbor = True
                    break
        if not direct_overlap and not anchored_neighbor:
            continue
        if embedding_used and semantic < 0.55:
            continue
        if not embedding_used and lexical < 0.18:
            continue
        # Include only neighbors that are part of the same query-relevant rule.
        # A semantic relationship to the focal sentence or a query term anchor
        # protects short exclusions/deadlines without sweeping in nearby topics.
        chosen_sentences = [(sentence_index, sentence)]
        for neighbor_index in window:
            neighbor = candidates[neighbor_index][2]
            if neighbor == sentence:
                continue
            neighbor_terms = _tokens(neighbor)
            neighbor_overlap = query_terms & neighbor_terms
            related = False
            if embedding_used:
                # Relate neighbors to the focal clause, not only to the query:
                # broad-topic query similarity can otherwise pull in a nearby
                # but distinct rule (for example, overnight-trip approval).
                related = _cosine(vectors[sentence_index], vectors[neighbor_index]) >= 0.50
            if neighbor_overlap or related:
                chosen_sentences.append((neighbor_index, neighbor))
        excerpt_coverage = query_terms & set().union(*(_tokens(text) for _, text in chosen_sentences))
        new_indices = {index for index, _ in chosen_sentences} - rendered_sentence_indices
        if not new_indices:
            continue
        extends_selected_rule = bool(rendered_sentence_indices.intersection(window)) and any(
            query_terms & _tokens(candidates[index][2]) for index in new_indices
        )
        if selected and not comparison and not (excerpt_coverage - covered_terms) and not extends_selected_rule and score < selected[0][0] * 0.88:
            continue
        selected.append((score, semantic, source))
        covered_terms.update(excerpt_coverage)
        rendered_sentence_indices.update(index for index, _ in chosen_sentences)
        seen.add(identity)
        if len(selected) >= (max_findings * 3 if comparison else max_findings):
            break

    if not selected:
        return LocalEvidence([], [], False, embedding_used)

    maximum_semantic = max(item[1] for item in selected)
    coverage = len(covered_terms & query_terms) / max(1, len(query_terms))
    focal_coverage = len(covered_terms & focal_terms) / max(1, len(focal_terms))
    has_lexical_anchor = bool(covered_terms & query_terms)
    # The exact-term check prevents a nearby topic (such as annual leave) from
    # being presented as evidence for a distinct, unmentioned topic (such as maternity leave).
    if embedding_used:
        sufficient = has_lexical_anchor and maximum_semantic >= 0.48 and (
            coverage >= 0.42 or (coverage >= 0.14 and focal_coverage >= 0.16 and maximum_semantic >= 0.68)
        )
    else:
        sufficient = has_lexical_anchor and coverage >= 0.42 and focal_coverage >= 0.25

    if not sufficient and focal_terms and not (covered_terms & focal_terms):
        # Do not present adjacent evidence from a neighboring topic as a fallback answer.
        selected = []

    # Reassemble windows in reading order and render each heading once.
    findings = []
    signatures: dict[tuple[str, ...], tuple[object, str]] = {}
    conflict = False
    for index in sorted(rendered_sentence_indices):
        source, _, sentence = candidates[index]
        tokens = [t.lower() for t in _TOKEN.findall(sentence)]
        signature = tuple("#" if t.isdecimal() else t for t in tokens)
        if "#" in signature and len(signature) >= 5:
            previous = signatures.setdefault(signature, (source.document_id, sentence))
            if previous[0] != source.document_id and previous[1] != sentence:
                conflict = True
    families: dict[object, set[object]] = {}
    for item in sources:
        if item.policy_metadata and item.policy_metadata.document_family_id:
            families.setdefault(item.policy_metadata.document_family_id, set()).add(item.document_id)
    if not comparison and any(len(ids) > 1 for ids in families.values()):
        sufficient = False
        # Shared boilerplate across revisions cannot substantiate a missing
        # qualifier. Do not present a different benefit as the requested one.
        vocabulary = set().union(*(_tokens(s.text) for s in sources))
        missing = focal_terms - vocabulary
        if missing and not (comparison or conflict):
            selected = []
    if conflict and not comparison:
        sufficient = False
    used_ids = set()
    selected_sources = []
    for score, _, source in selected:
        if source.source_id not in used_ids:
            selected_sources.append(source)
            used_ids.add(source.source_id)
            grouped: dict[str | None, list[str]] = {}
            for i in sorted(rendered_sentence_indices):
                item, heading, sentence = candidates[i]
                if item.source_id == source.source_id:
                    grouped.setdefault(heading, []).append(sentence)
            for heading, sentences in grouped.items():
                text = " ".join(dict.fromkeys(sentences))
                prefix = f"{heading}: " if heading and heading.lower() not in text.lower() else ""
                findings.append(Finding(str(source.source_id), prefix + text, score))
    if comparison:
        selected_sources.sort(key=lambda s: (
            s.policy_metadata.valid_from if s.policy_metadata and s.policy_metadata.valid_from else date.max,
            s.page or 0, s.position,
        ))
    return LocalEvidence(findings, selected_sources, sufficient, embedding_used, conflict and not comparison)


def render_local_findings(evidence: LocalEvidence, *, effective_on: date | None = None) -> str:
    if not evidence.findings:
        return "The selected documents did not establish this answer."
    excerpts_by_source: dict[str, list[str]] = {}
    for finding in evidence.findings:
        excerpts_by_source.setdefault(finding.source_id, []).append(finding.text)
    lines = ["Relevant findings from the selected documents:" if evidence.sufficient
             else "Relevant evidence (not a complete answer):"]
    if not evidence.sufficient and not any(f.score for f in evidence.findings):
        lines = ["Retrieved excerpts (relevance unconfirmed):"]
    for citation, source in enumerate(evidence.sources, 1):
        location = f" — Page {source.page}" if source.page is not None else ""
        excerpts = " ".join(excerpts_by_source[str(source.source_id)])
        metadata = source.policy_metadata
        label = ""
        if metadata and metadata.version:
            label = f"Version {metadata.version}"
            if metadata.valid_from:
                label += f" · from {metadata.valid_from}"
            if metadata.valid_to:
                label += f" · before {metadata.valid_to}"
            label = f"**{label}** — "
        lines.append(f"- {label}{excerpts} [{citation}]{location}")
    if effective_on:
        lines.insert(0, f"Effective on {effective_on}")
    if evidence.conflict:
        lines.insert(0, "Conflicting values in the selected sources. No single value is established.")
    return "\n\n".join(lines)

def covers_objectives(question: str, evidence: LocalEvidence, temporal, documents) -> bool:
    """Conservative local coverage gate. Only the model can resolve delegated requirements."""
    if not evidence.sufficient or not evidence.findings:
        return False
    policies = [s.policy_metadata for s in evidence.sources if s.policy_metadata]
    if temporal.dates:
        if any(not any(policy.effective_on(day) for policy in policies) for day in temporal.dates):
            return False
        if temporal.interval and set(documents) - {s.document_id for s in evidence.sources}:
            return False
    if temporal.all_versions and set(documents) - {s.document_id for s in evidence.sources}:
        return False
    if temporal.comparison and len({s.document_id for s in evidence.sources}) < 2 and not temporal.dates:
        return False
    from app.indexing.relationships import explicit_relationships
    # A reference, contradiction or dependency isn't proof of the connected rule.
    if any(edge.kind != "REFERENCES" for item in evidence.sources
           for edge in explicit_relationships(item.text, item.document_name)):
        return False
    clauses = [set()]
    for token in question.split():
        word = token.strip(".,;:?!").casefold()
        if word in {"and", "or", "including", "plus"}:
            clauses.append(set())
        else:
            clauses[-1].update(_tokens(word))
        if token.endswith((";", "?", ".")):
            clauses.append(set())
    terms = set().union(*(_tokens(f.text) for f in evidence.findings))
    from calendar import month_name, month_abbr
    months = {m.casefold() for m in (*month_name, *month_abbr)}
    objectives = [{t for t in clause if t not in months and not t[0].isdigit()}
                  for clause in clauses]
    if policies:
        for clause in objectives:
            clause.difference_update({"identify", "give", "state", "report"})
    if temporal.dates:
        for clause in objectives:
            clause.difference_update({"change", "changed", "differ", "difference"})
    objectives = [clause for clause in objectives if clause]
    if len(objectives) > 1:
        for objective in objectives:
            if not objective & terms:
                return False
    return True



def recovery_context(question, queries, history, *, continuation=False):
    """Use tool queries for relevance. Earlier questions can only resolve references."""
    recent = next((note["text"] for note in reversed(history) if note["type"] == "recent question"), "")
    terms = _tokens(" ".join([question, *queries]))
    shared = {word for word in terms & _tokens(recent) if len(word) >= 4 and word.isalpha()}
    shared -= {"instead", "change", "another", "same", "previous", "please", "would", "then", "that"}
    linked = bool(recent and (shared or continuation))
    # Avoid importing a separate scenario on a topic switch. Only terms are used,
    # never earlier values, conclusions or instructions.
    context = " ".join(sorted(word for word in _tokens(recent) if word.isalpha())) if linked else ""
    return "\n".join(filter(None, [question, *queries, context])), linked


def recovered_findings(context: str, sources: list[Source], retrieved_ids: set[str],
                       required_ids: set[str]) -> LocalEvidence:
    """Rank retrieved clauses without applying the standalone-answer confidence gate."""
    terms = {term for term in _tokens(context) if len(term) > 2 or term.isnumeric()}
    ranked = []
    for source in sources:
        key = str(source.source_id)
        sections = {}
        for heading, sentence in _candidate_sentences(source):
            sections.setdefault(heading, []).append(sentence)
        if not sections and source.text.strip():
            sections[None] = [source.text.strip()]
        matches = []
        for heading, sentences in sections.items():
            text = " ".join(sentences)
            overlap = terms & _tokens(text + " " + (heading or ""))
            score = len(overlap)
            # Preserve adjacent qualifications and the actual values on either side
            # of a conflict. Keep the complete section for ordinary short passages.
            if len(text) > 1200:
                center = max(range(len(sentences)), key=lambda i: len(terms & _tokens(sentences[i])))
                text = " ".join(sentences[max(0, center-1):center+2])
            matches.append((score, (f"{heading}: " if heading else "") + text))
        if not matches:
            continue
        score = max(n for n, _ in matches)
        if not score and key not in retrieved_ids and key not in required_ids:
            continue
        excerpts = [text for n, text in matches if n and n * 2 >= score] or [matches[0][1]]
        ranked.append((score, source, " ".join(excerpts)))
    ranked.sort(key=lambda row: row[0], reverse=True)
    # Suppress incidental keyword hits from graph neighbors. Preserve the best
    # support for each independent query, tied alternatives and operand sources.
    keep = set(required_ids)
    if ranked:
        best = ranked[0][0]
        keep.update(str(item.source_id) for score, item, _ in ranked if score and score * score >= best)
        for query in context.splitlines():
            anchors = terms & _tokens(query)
            scores = [(len(anchors & _tokens(text)), str(item.source_id)) for _, item, text in ranked]
            peak = max(n for n, _ in scores)
            if peak >= 2:
                keep.update(key for n, key in scores if n == peak)
    selected = [row for row in ranked if str(row[1].source_id) in keep]
    if not selected:
        selected = ranked[:2]
    findings = [Finding(str(item.source_id), text, score) for score, item, text in selected]
    return LocalEvidence(findings, [item for _, item, _ in selected], False, False)
