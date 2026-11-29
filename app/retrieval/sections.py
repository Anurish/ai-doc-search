import re

from app.retrieval.hybrid import query_terms

SKILLS_HEADINGS = {"skills", "technical skills", "core skills", "technical competencies"}
SECTION_HEADINGS = SKILLS_HEADINGS | {
    "certifications", "education", "experience", "professional experience",
    "projects", "summary", "work experience", "professional summary", "achievements",
    "personal projects", "academic projects", "languages", "interests",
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


def skill_section_chunks(evidence):
    """Keep each excerpt attached to its original chunk and page."""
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
            heading = re.sub(r"\s+", " ", line.strip()).casefold().rstrip(":").strip()
            if heading in SECTION_HEADINGS:
                if active and heading not in SKILLS_HEADINGS:
                    break
                active = heading in SKILLS_HEADINGS
                continue
            if active and line.strip():
                selected.append(line.strip())
        else:
            if selected:
                passages.append({**item, "content": "\n".join(selected), "_skills_section": True})
            continue
        if selected:
            passages.append({**item, "content": "\n".join(selected), "_skills_section": True})
        active = False
    return passages
