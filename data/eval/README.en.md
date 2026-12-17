[简体中文](README.md) · **English**

# Verification and replay

`conditions.json` contains 20 synthetic cases with fixed dates and inputs for testing boundary conditions, unknowns and citation membership. They do not measure real-world accuracy or represent human ground truth. Run `python scripts/evaluate_conditions.py --output runtime_data/condition-eval.json` offline without a key.

The report compares synthetic states and field precision and recall. Cases include conflicting cohorts, revised deadlines and optional bonus points. The 15 excerpts in `public-review-candidates.json` come from three public notices. All new labels await review and are excluded from human accuracy metrics.

References in `data/public_catalog.json` retain their historical review status. Review each new candidate and field separately. Record the source hash, annotator, review date, purpose of each date, eligibility and unread scope. Label model drafts pending and exclude them from human accuracy figures.

Replay detects rule and validator regressions. Evaluate changed prompts on fresh model output. A string match establishes that a citation occurs in the input. Semantic support, omissions and unsupported claims require independent annotation and human review. A single aggregate score cannot replace that work.

`backend/tests/test_assistant_tools.py` replays synthetic action requests to check tool choice, per-call quotas, exclusion of confirmation tools and writes after confirmation. It uses no live model and cannot measure model accuracy.
