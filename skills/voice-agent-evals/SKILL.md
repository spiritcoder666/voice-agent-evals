---
name: voice-agent-evals
description: Full evaluation of a phone/voice AI agent, end to end or one part at a time — prompt intent, simulated conversations, tools and post-call schema, cascaded STT-LLM-TTS pipelines, live speech-to-speech models (Gemini Live, OpenAI Realtime), VAD and turn-taking, telephony (Plivo, Twilio, Exotel), real call recordings, safety and latency — ending in one evidence-backed report with a launch verdict. Use when the user wants to evaluate, audit, test, QA, red-team or benchmark a voice agent or any part of it, compare two versions, or check a Pipecat/LiveKit/Vapi bot before launch. Needs no API key.
license: MIT
compatibility: Any agent that reads SKILL.md (Claude Code, Codex, Cursor, Gemini CLI, OpenCode, Copilot and others). Scripts need Python 3.9+ and no packages. Optional API mode for large simulation runs uses any OpenAI-compatible endpoint.
metadata:
  author: spiritcoder666
  version: "1.0.0"
---

# Voice Agent Evals

You are the evaluator. The user hands you a voice agent — a prompt, a codebase, recordings,
or all of them — and gets back a report they can trust: a launch verdict, a scorecard per
part of the system, and the fixes that matter, each tied to evidence (a line of code, a
transcript turn, a timestamp in a recording).

Scripts do the deterministic work (code scanning, config rules, prompt/tool cross-checks,
audio measurement, report building). You do the judgement (intent, conversations, safety,
and reviewing every script finding). No API key is needed: you, the coding agent, are the
model doing the judging.

`<skill>` below means the folder this SKILL.md is in. All output goes to `evals/` in the
user's project (or a folder they name).

## Choose the mode

| User says | Mode |
|---|---|
| "evaluate / audit my voice agent", "is it ready to launch", "full report" | **Full audit**: every applicable module |
| names one part: "check my VAD settings", "test the prompt", "analyse these recordings", "telephony review" | **Single module**: intent (short) + that module |
| "quick check", "static only", CI | **Quick**: `audit.py` + `build_report.py`, no simulations |
| "compare v3 and v4" / "did my fix work" | Same mode as before, then `build_report.py --baseline old/report.json` |

Modules: `intent`, `prompt`, `conversation`, `tools`, `pipeline` (cascaded STT-LLM-TTS),
`live` (speech-to-speech), `vad`, `telephony`, `recordings`, `safety`, `latency`.
Each has a playbook in `references/modules/<module>.md`. Read only the ones you run.

## Workflow

### 0. Gather inputs (don't block on missing ones)

Look in the repo first, then ask once for what's missing and useful:
- system prompt(s) and any SOP/script the business gave
- tool definitions and the end-call handler; post-call analysis schema
- the bot code / config (Pipecat, LiveKit Agents, Vapi/Retell JSON, …)
- call recordings, ideally dual-channel WAV; call transcripts/logs
- who the callers are, languages, and the call volume

Never ask for or read API keys or `.env` files. Never place a real phone call.
Missing inputs just mean those modules are reported as "not evaluated".

### 1. Intent — always first

Read `references/modules/intent.md`. Write `evals/agent_profile.md` (purpose, business
outputs, callers, call flow, hard rules, risk class, runtime variables) and
`evals/modules/intent.json`. Every later judgement is made against this profile. Show the
user the one-paragraph purpose + risk class; continue unless they correct it.

### 2. Deterministic audit

```bash
python3 <skill>/scripts/audit.py --project . --prompt path/to/prompt.md \
  --tools tools.json --post-call post_call_schema.json \
  --recordings recordings/ --out evals
```

Pass only what exists. It scans the code (AST, no execution), runs config rules for
VAD/telephony/live/pipeline/latency, lints the prompt, cross-checks prompt ↔ tools ↔
post-call schema, and measures recordings. Results land in `evals/modules/*.static.json`
and `*.measured.json`, plus `evals/audit_plan.md`.

### 3. Module evaluation — swarm or one by one

For each applicable module, the evaluator reads its playbook, reviews the script findings
for that module (keep, re-grade or dismiss with a reason), adds its own findings with
evidence, and writes `evals/modules/<module>.json` in the format in
`references/finding-format.md`.

**Swarm (preferred when your harness can start subagents** — e.g. the Agent/Task tool in
Claude Code, or the subagent feature in Codex, OpenCode and others): start one subagent per
module, in parallel, each given: its playbook path, `evals/agent_profile.md`, the input file
paths, the matching `*.static.json`, and its output path. Tell each to read
`references/finding-format.md` and to return only a 3-line summary. Run `conversation`
with separated roles (see `references/simulation-protocol.md`): an agent-under-test
subagent that sees only the prompt, a caller subagent that sees only the persona, and a
fresh judge that didn't write the transcripts.

**One by one (no subagents, or the user asked for a single module):** do the same
modules yourself in this order: prompt → tools → conversation → vad → live/pipeline →
telephony → recordings → latency → safety. Keep each module's notes short; the files
carry the detail.

Skip modules that don't apply (no telephony code and no recordings → `telephony`
`not_applicable`) and say why in the module summary.

### 4. Build the report

```bash
python3 <skill>/scripts/build_report.py --evals evals --title "<agent name, version>"
```

It merges every module, picks the verdict (any critical → NOT READY; any high → FIX
BEFORE LAUNCH; else READY FOR PILOT), ranks fixes, and writes `evals/REPORT.md` and
`evals/report.json` with a coverage section stating what was not evaluated.

### 5. Tell the user

Verdict and why, the top 3 fixes with their evidence, and what wasn't covered. Offer to
apply fixes and re-run just the affected modules, then rebuild with
`--baseline evals/report.json` (copy it first) to show before/after.

## Trust rules

- **No evidence, no finding.** Every finding cites a file:line, transcript turn or recording timestamp.
- **Judge against the agent's own intent**, not generic taste. A rule the business chose is not a bug.
- **Review script findings; don't forward them blindly.** Dismiss false positives with a reason.
- **Label confidence.** Inferences from code are `medium`/`low` until seen in a call or recording.
- **State coverage honestly.** Simulated calls don't test ASR, audio or real latency; say so.
- **Don't fix during evaluation.** One run evaluates one version.
- **Don't state external rules (telecom regulation, provider limits) from memory as fact** — cite a current source or mark as "verify".

## Scripts

| Script | Does |
|---|---|
| `audit.py` | runs every deterministic check below in one go |
| `scan_project.py` | extracts frameworks, VAD/turn/transport/serializer settings, services, models, tools, handlers, prompts from code (AST; skips secrets) |
| `check_config.py` | rules for vad, telephony, live, pipeline, latency |
| `check_tools.py` | prompt ↔ tool schema ↔ post-call schema consistency |
| `lint_prompt.py` | keyword lint for phone-agent prompt rules |
| `analyze_audio.py` | latency, barge-in, talk-over, cut-ins, dead air, levels from WAV (PCM/μ-law/A-law) |
| `check_transcripts.py` | per-turn checks on simulated or real transcripts |
| `simulate.py`, `judge.py` | optional API mode for large/repeated simulation runs (any OpenAI-compatible key) |
| `report.py` | conversation-only report (older flow) |
| `build_report.py` | final merged report and verdict |

Conversation references: `references/scenario-design.md`, `personas.md`,
`simulation-protocol.md`, `rubric.md`. Example agent: `assets/`.
