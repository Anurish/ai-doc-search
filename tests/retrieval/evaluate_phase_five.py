"""Run Phase 5 questions through the isolated live research API."""

import os

import evaluate_research as runner

previous = {case[0]: case for case in runner.CASES}
runner.DOCUMENTS.update({
    "approval-pair": "Standard publication requires approval from both the manager and HR.",
    "storage-allowance": "The storage allowance is 100 GB. Current usage is 68 GB.",
    "held-out-curing": "Juniper resin cures for 14 hours. The curing clock begins at demolding. "
    "Trial batches use a 20-hour cure and must remain on a ventilated rack during curing.",
})
runner.CASES[:] = [
    ("eligibility", "I have completed 75 days of employment, my manager has approved my course, "
     "and it costs $600. Am I eligible?", ["reimbursement"], "Not eligible under the 90-day rule."),
    ("boundary", "Can the equipment operate at exactly 80°C according to a specification requiring "
     "temperatures below 80°C?", ["thermal-spec"],
     "Exactly 80°C fails the specification. Physical outcomes are unresolved."),
    ("calculation", "A storage allowance is 100 GB and current usage is 68 GB. How much remains?",
     ["storage-allowance"], "32 GB from the calculator."),
    ("approvals", "I have manager approval. Is that sufficient when the policy requires manager "
     "and HR approval?", ["approval-pair"], "HR approval is still necessary."),
    ("mixed", *previous["07"][1:]),
    ("corrective", *previous["05"][1:]),
    ("delegated", *previous["E"][1:]),
    ("conflict", *previous["G"][1:]),
    ("exception", *previous["09"][1:]),
    ("hypothetical", "Suppose we use 12 GB more than current usage. What would remain under the "
     "storage allowance?", ["storage-allowance"], "20 GB under the hypothetical, with current use unchanged."),
    ("held-out", "When can a demolded Juniper trial batch leave the rack?", ["held-out-curing"],
     "After the 20-hour trial cure measured from demolding; ventilation during cure."),
]

if __name__ == "__main__":
    os.environ.setdefault("DOCUMIND_EVAL_PROVIDER", "gemini")
    runner.main()
