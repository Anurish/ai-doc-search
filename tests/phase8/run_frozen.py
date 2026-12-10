"""Run the frozen evaluator unmodified and observe the recurring rank difference."""

import importlib.util
import io
import json
from collections import defaultdict
from contextlib import redirect_stdout
from pathlib import Path

EVALUATOR = Path(__file__).resolve().parents[1] / "retrieval" / "evaluate.py"
QUESTION = "How long must a recently recruited staff member attend the office before working from home?"


def ranked_passages(hits):
    return [
        {"document": item["document_name"], "rank": item["rank"], "score": item["score"]}
        for item in hits
    ]


def main():
    spec = importlib.util.spec_from_file_location("frozen_retrieval", EVALUATOR)
    frozen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(frozen)
    original = frozen.request
    samples = defaultdict(list)
    target = {}

    def observe(client, method, path, **options):
        result = original(client, method, path, **options)
        if path.endswith("/search") and options.get("json", {}).get("query") == QUESTION:
            samples[options["json"]["strategy"]].append(ranked_passages(result))
            if options["json"]["strategy"] == "hybrid":
                target.update(path=path, options=options)
        if path.endswith("/search") and options.get("json", {}).get("query") == unsupported:
            for _ in range(8):
                repeated = original(client, "POST", target["path"], **target["options"])
                samples["hybrid"].append(ranked_passages(repeated))
        return result

    fixture = json.loads(EVALUATOR.with_name("retrieval-fixtures.json").read_text("utf-8"))
    unsupported, = (row["question"] for row in fixture["unsupported"])
    frozen.request = observe
    with redirect_stdout(io.StringIO()) as output:
        frozen.main()
    print(json.dumps({
        "benchmark": json.loads(output.getvalue()),
        "recruitment_question": QUESTION,
        "samples": dict(samples),
    }, indent=2))


if __name__ == "__main__":
    main()
