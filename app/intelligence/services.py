import re
from typing import Any


def normalize_line(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip().lower()


def compare_document_sections(
    document_sections: dict[str, list[str]],
) -> dict[str, Any]:
    line_sets = {
        document_id: {normalize_line(line) for line in lines if normalize_line(line)}
        for document_id, lines in document_sections.items()
    }
    if not line_sets:
        return {"shared": [], "differences": {}, "document_count": 0}

    shared = set.intersection(*line_sets.values()) if len(line_sets) > 1 else set()
    differences = {
        document_id: sorted(lines - set().union(
            *(other_lines for other_id, other_lines in line_sets.items() if other_id != document_id)
        ))
        for document_id, lines in line_sets.items()
    }
    return {
        "shared": sorted(shared),
        "differences": differences,
        "document_count": len(document_sections),
    }


def extract_structured_values(
    schema: dict[str, Any],
    evidence: str,
) -> dict[str, Any]:
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        raise ValueError("Schema must contain an object 'properties' definition")

    evidence_lines = [
        line.strip()
        for line in evidence.splitlines()
        if line.strip()
    ]
    result = {}
    evidence_lower = evidence.lower()
    for key, definition in properties.items():
        key_lower = str(key).lower()
        matched = None
        for line in evidence_lines:
            if key_lower in line.lower():
                matched = line
                break
        if matched is None:
            for line in evidence_lines:
                if any(alias in evidence_lower for alias in [key_lower]):
                    matched = line
                    break
        expected_type = definition.get("type") if isinstance(definition, dict) else None
        if matched is None:
            result[str(key)] = None
        elif expected_type == "array":
            result[str(key)] = [matched]
        elif expected_type == "boolean":
            result[str(key)] = any(
                word in matched.lower()
                for word in ("true", "yes", "present", "enabled")
            )
        elif expected_type == "number" or expected_type == "integer":
            numbers = re.findall(r"-?\d+(?:\.\d+)?", matched)
            if numbers:
                result[str(key)] = float(numbers[0]) if expected_type == "number" else int(numbers[0])
            else:
                result[str(key)] = None
        else:
            result[str(key)] = matched
    return result
