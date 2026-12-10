"""Summarize independently reviewed live answers with explicit release denominators."""

import argparse
import json
from pathlib import Path

from run_evaluation import read_fixture


def fraction(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "fraction": numerator / denominator if denominator else None}


def score(report, review):
    fixture, digest = read_fixture(report["split"])
    if report["fixture_sha256"] != digest or report["mode"] != "live":
        raise ValueError("Report must match the frozen live fixture")
    cases = fixture["cases"]
    rows = {row["id"]: row for row in report["cases"]}
    if set(rows) != {case["id"] for case in cases}:
        raise ValueError("Report must include every case, including blocked cases")
    answered = {key for key, row in rows.items() if row["status"] in ("complete", "partial")}
    if set(review) - answered:
        raise ValueError("Only actual complete or partial answers can receive a semantic review")
    seen_groups = set()
    followups = set()
    for case in cases:
        group = case.get("conversation")
        if group in seen_groups:
            followups.add(case["id"])
        if group:
            seen_groups.add(group)
    for key, judgment in review.items():
        if not isinstance(judgment.get("factual_correct"), bool) or not isinstance(
            judgment.get("findings_complete"), bool
        ):
            raise ValueError(f"Missing required boolean judgments for {key}")
        for field in ("unsupported_claims", "unsupported_citations"):
            if type(judgment.get(field)) is not int or judgment[field] < 0:
                raise ValueError(f"Missing non-negative count {field} for {key}")
        if key in followups and not isinstance(judgment.get("followup_correct"), bool):
            raise ValueError(f"Missing follow-up judgment for {key}")
    reviewed_followups = [review[key] for key in followups if key in review]
    all_cases = len(cases)
    reviewed = len(review)
    return {
        "release_cases": all_cases,
        "answered_cases": len(answered),
        "review_coverage": fraction(reviewed, all_cases),
        "factual_accuracy_reviewed": fraction(
            sum(item["factual_correct"] for item in review.values()), reviewed,
        ),
        "complete_and_correct_release_coverage": fraction(
            sum(rows[key]["status"] == "complete" and item["factual_correct"]
                and item["findings_complete"] for key, item in review.items()), all_cases,
        ),
        "followup_review_coverage": fraction(len(reviewed_followups), len(followups)),
        "correct_followups_reviewed": fraction(
            sum(item["followup_correct"] for item in reviewed_followups), len(reviewed_followups),
        ),
        "unsupported_claims_reviewed": (
            sum(item["unsupported_claims"] for item in review.values()) if reviewed else None
        ),
        "unsupported_citations_reviewed": (
            sum(item["unsupported_citations"] for item in review.values()) if reviewed else None
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("review", type=Path)
    args = parser.parse_args()
    report = json.loads(args.report.read_text("utf-8-sig"))
    review = json.loads(args.review.read_text("utf-8-sig"))
    print(json.dumps(score(report, review), indent=2))


if __name__ == "__main__":
    main()
