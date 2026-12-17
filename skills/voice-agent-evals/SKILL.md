---
name: voice-agent-evals
description: Test and score a phone/voice AI agent before it talks to real callers. Generates realistic caller personas (including Indian-language, code-mixed, noisy, elderly, angry and adversarial callers), runs simulated calls against the agent's system prompt, checks voice-specific failures (long turns, markdown, unspoken digits, wrong language, missed end-call, bad tool calls) and writes a scored report. Use when the user wants to test, evaluate, QA, red-team, regression-test or benchmark a voice agent prompt (Pipecat, LiveKit, Vapi, Retell, Gemini Live, OpenAI Realtime or similar), or compare two prompt versions.
license: MIT
compatibility: Works in any agent that reads SKILL.md. Scripts need Python 3.9+ and no third-party packages; API mode needs an OpenAI-compatible endpoint (OpenAI, Gemini, Groq, OpenRouter, local vLLM/Ollama).
metadata:
  author: spiritcoder666
  version: "0.1.0"
---

# Voice Agent Evals

Find out how a voice agent breaks **before** a real caller does. The agent under test is
defined by its system prompt (plus any tool definitions). You simulate callers against it
in text, then score the transcripts on what matters for speech: short turns, one question
at a time, the right language, numbers the TTS can read, correct tool calls and a clean
hang-up.

Text simulation does not test ASR, VAD, latency or barge-in timing. It does catch most
prompt-level failures cheaply. Say this to the user once; don't oversell the results.

## Pick a mode

- **In-harness mode (default, no keys).** You play the caller and the judge yourself,
  following `references/simulation-protocol.md`. Best for 5–15 scenarios while iterating
  on a prompt.
- **API mode.** `scripts/simulate.py` runs caller-vs-agent over any OpenAI-compatible
  API, in parallel, with mocked tools. Best for 20+ scenarios, model comparisons and CI.
  Use it when the user has an API key set or asks for scale or repeatability.

If unsure, start in-harness and offer API mode for the regression suite.

## Workflow

`<skill>` below means the folder this SKILL.md is in.

Keep all outputs in an `evals/` folder next to the prompt (or where the user says).

### 1. Collect the agent

Find the system prompt, tool/function definitions, the call direction (inbound or
outbound), the languages it must speak, and the opening line. Ask only for what you can't
find in the repo. Save copies to `evals/agent_prompt.md` and `evals/tools.json` if they are
scattered.

### 2. Lint the prompt (static, 10 seconds)

```bash
python3 <skill>/scripts/lint_prompt.py evals/agent_prompt.md
```

It flags things that reliably cause bad calls: no turn-length rule, no
number/currency verbalization rule, no end-call rule, no language-switch rule, markdown in
the prompt leaking into speech, no handling for silence or "talk to a human". Show the
findings; fix only if the user agrees.

### 3. Design scenarios

Read `references/scenario-design.md` and `references/personas.md`. Map the prompt's call
flow (happy path, every branch, every tool, every guardrail), then write scenarios that
cover each branch with at least one hard persona. Default suite: 12 scenarios —
roughly 3 happy-path, 6 branch/edge, 3 adversarial. Write them to
`evals/scenarios.json` (schema: `scripts/schemas/scenario.schema.json`, example:
`assets/example-scenarios.json`; a matching example agent is in
`assets/example-agent-prompt.md` and `assets/example-tools.json`). Every scenario needs concrete `success_criteria` the
judge can check from the transcript alone.

Show the user the scenario list (one line each) before running a large suite.

### 4. Run the calls

**In-harness:** follow `references/simulation-protocol.md` exactly. Keep the two roles
separate: when speaking as the agent use only the agent prompt and tool mocks; when
speaking as the caller use only the persona card. Write each call as JSONL to
`evals/transcripts/<scenario_id>.jsonl` in the format the protocol gives, so the scripts
below can score it.

**API mode:**

```bash
export EVAL_API_BASE=https://generativelanguage.googleapis.com/v1beta/openai   # or any OpenAI-compatible base
export EVAL_API_KEY=...            # never write the key into files
python3 <skill>/scripts/simulate.py --prompt evals/agent_prompt.md --tools evals/tools.json \
  --scenarios evals/scenarios.json --out evals/transcripts \
  --agent-model gemini-2.5-flash --caller-model gemini-2.5-flash --runs 3 --asr-noise 0.05
```

`--runs 3` repeats each scenario so flaky behaviour shows up. Use the model the agent
actually runs on for `--agent-model` when it has a text endpoint.

### 5. Score

Deterministic checks (always):

```bash
python3 <skill>/scripts/check_transcripts.py evals/transcripts --languages te,en \
  --max-words 35 --out evals/checks.json
```

Rubric judging: in-harness, read `references/rubric.md` and score each transcript
yourself into `evals/judgements.json` (format in the rubric). In API mode:

```bash
python3 <skill>/scripts/judge.py --scenarios evals/scenarios.json \
  --transcripts evals/transcripts --model gemini-2.5-pro --out evals/judgements.json
```

Judge with a stronger model than the agent where possible.

### 6. Report

```bash
python3 <skill>/scripts/report.py --checks evals/checks.json \
  --judgements evals/judgements.json --out evals/report.md
```

Then tell the user, in this order: pass rate, the top 3 failure patterns with one quoted
agent turn each, and the smallest prompt change that would fix each. Offer to apply the
fixes and re-run only the failed scenarios. To compare two prompt versions, run the same
scenarios against both and pass both result sets with `--baseline`.

## Rules

- Never call a real phone number or a production telephony endpoint from this skill.
- Never put real customer names, numbers or recordings into scenarios; invent them.
- Don't "fix" the agent mid-run. A run tests one prompt version.
- A scenario fails on any **critical** rubric item, regardless of the overall score.
- Report flaky scenarios (pass on some runs, fail on others) separately: they are usually
  ambiguous prompt instructions.
