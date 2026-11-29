import re

from app.retrieval.hybrid import query_terms

SKILLS_HEADINGS = {"skills", "technical skills", "core skills", "technical competencies"}
PROJECT_HEADINGS = {"projects", "key projects", "personal projects", "academic projects"}
SECTION_HEADINGS = SKILLS_HEADINGS | PROJECT_HEADINGS | {
    "certifications", "education", "experience", "professional experience",
    "summary", "work experience", "professional summary", "achievements",
    "languages", "interests",
}
SKILLS_QUERY_TERMS = {
    "skill", "skills", "technical", "competency", "competencies",
    "list", "all", "resume", "cv", "candidate", "listed", "mention", "mentioned",
    "has", "have", "person", "possess", "include",
}


def asks_for_skills(question: str) -> bool:
    terms = query_terms(question)
    return bool(terms & {"skill", "skills", "competency", "competencies"}) and (
        terms <= SKILLS_QUERY_TERMS
    )


def requested_headings(question: str) -> set[str]:
    if asks_for_skills(question):
        return SKILLS_HEADINGS
    text = re.sub(r"\bpage\s+\d+\b", "", question.casefold()).strip(" .?!:")
    text = " ".join(text.split())
    text = re.sub(r"^(?:show me|tell me|give me|read|extract|what is)\s+(?:the\s+)?", "", text)
    text = re.sub(r"\s+(?:section|from (?:the |my )?(?:resume|cv))$", "", text)
    if text in PROJECT_HEADINGS:
        return PROJECT_HEADINGS
    if text in {"professional summary", "work experience", "professional experience",
                "education", "certifications", "achievements"}:
        return {text}
    return set()


def section_chunks(evidence, headings):
    """Keep relevant section text attached to its original chunk and page."""
    passages = []
    active = False
    scope = None
    for item in evidence:
        current_scope = (item.get("document_id"), item.get("page_number"))
        if current_scope != scope:
            active = False
            scope = current_scope
        selected = []
        for line in str(item["content"]).splitlines():
            heading = " ".join(line.casefold().strip().rstrip(":").split())
            if heading in SECTION_HEADINGS:
                active = heading in headings
            elif active and line.strip():
                selected.append(line.strip())
        if selected:
            passages.append({**item, "content": "\n".join(selected), "_section_match": True})
    return passages


def asks_for_project_skills(question: str) -> bool:
    terms = query_terms(question)
    return bool(terms & {"project", "projects"}) and bool(terms & {"skill", "skills"})
