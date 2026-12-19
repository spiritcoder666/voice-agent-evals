# Module: intent (always first)

Understand what the agent is FOR before judging anything. Every other module is judged
against this profile, not against generic best practice.

## Inputs
System prompt(s), tool definitions, post-call schema, any SOP/script/requirements doc,
README, and the user's description. If several prompts exist (global + per-use-case),
read them all and note how they combine.

## Produce `evals/agent_profile.md`
1. **Purpose** — one sentence: who is called (or calls), why, and what a successful call produces.
2. **Business outcome** — the data or action the business needs at the end (a date, a payment promise, feedback fields, a booking request). List each output field and where it's captured (tool arg, post-call field, transcript only).
3. **Callers** — who they are, languages and scripts, likely conditions (elderly, noisy, busy, family member answering).
4. **Call flow** — numbered states with transitions, every branch, every tool call, every end reason.
5. **Hard rules** — guardrails stated in the prompt (no medical advice, no promises, privacy, AI disclosure, language lock).
6. **Risk class** — `safety-critical` (health, emergencies, minors, finance/collections, legal), `customer-facing`, or `internal`. This sets how strict severities are.
7. **Runtime variables** — every placeholder, what fills it, and what happens if it's empty or wrong (e.g. no current date → can't resolve "next Monday").
8. **Assumptions you had to make** — list them; ask the user only about ones that change the verdict.

## Findings (`evals/modules/intent.json`)
Spec-level problems, found by reading the flow end to end:
- Contradictions between sections (one rule forbids what another example does). Quote both.
- Branches with no exit, or exits with no end reason.
- Outputs the business needs that nothing captures.
- Instructions that can't be done with the tools given ("I'll book it" with no booking tool).
- Variables the logic needs but the context doesn't provide (current date, timezone, doctor name may be empty).
- Mismatch between the stated purpose and what the questions actually ask (e.g. "collect the problem" but the question is a permission question).

Severity: contradiction on a safety rule → critical; missing business output or impossible instruction → high.
