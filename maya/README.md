# Maya onboarding evidence agent

## Lesson 10 baseline (S2-onboarding-maya, 2026-12-28)
- Model: us.amazon.nova-2-lite-v1:0
- Stage 3 mean score: 0.88 (trace run), 0.81 (compare run, with LLM judges)
- Stage 3 quality: 73.9/100, gate PASS (Stage 0: 92.8)
- Final-turn input tokens: 2,380 (trace), 2,329 (compare); Stage 0: 5,510
- Main weakness: skipped required lookups on turns 6, 9 and 11

## Where the code comes from
- Lesson 10: intents and tool loadouts, with the write tool removed
- Lesson 7: retrieval pattern (Milestone 2)
- Lesson 8: read-only NovaOps tools
- Lesson 9: approval workflow, replaced by a fake `WebexPort` for now