# voice-agent-evals

**A full evaluation team for your voice agent, installed as one skill.**

[![tests](https://github.com/spiritcoder666/voice-agent-evals/actions/workflows/test.yml/badge.svg)](https://github.com/spiritcoder666/voice-agent-evals/actions/workflows/test.yml)
[![action self-test](https://github.com/spiritcoder666/voice-agent-evals/actions/workflows/action-selftest.yml/badge.svg)](https://github.com/spiritcoder666/voice-agent-evals/actions/workflows/action-selftest.yml)
[![release](https://img.shields.io/github/v/release/spiritcoder666/voice-agent-evals?sort=semver)](https://github.com/spiritcoder666/voice-agent-evals/releases)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](#scripts-python-39-no-dependencies)
[![no dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#scripts-python-39-no-dependencies)
[![GitHub stars](https://img.shields.io/github/stars/spiritcoder666/voice-agent-evals?style=social)](https://github.com/spiritcoder666/voice-agent-evals/stargazers)

```bash
npx skills add spiritcoder666/voice-agent-evals
```

**See what you get:** a [sample report](examples/sample-report/REPORT.md) from the bundled Pipecat + Plivo test bot
(6 high-severity issues, each with the line of code or recording timestamp behind it).

> If this saves you a bad call in production, a ⭐ helps other voice agent builders find it.

Point your coding agent (Claude Code, Codex, Cursor, Gemini CLI, OpenCode, Copilot and 70+ others) at a voice agent and get back a report you can act on: a launch verdict, a scorecard for every part of the system, and the fixes that matter, each backed by a line of code, a transcript turn or a timestamp in a real recording.

It evaluates **everything at once or one part at a time**: the prompt's intent, simulated and replayed real calls, tools and post-call records, cascaded STT → LLM → TTS pipelines, live speech-to-speech models (Gemini Live, OpenAI Realtime), VAD and turn-taking, telephony (Plivo, Twilio, Exotel…), real call recordings and timing, safety and latency.

**No API key needed.** Your coding agent is the evaluator; the scripts are pure Python with no dependencies.

Built for real-world phone agents, including Indian-language and code-mixed callers (Telugu, Hindi, Tamil, Kannada, Marathi, Bengali, Hinglish, Tenglish…), elderly callers, noisy lines and family members answering.

```
  INTENT         AUDIT          SIMULATE        MEASURE         JUDGE           REPORT
 ┌────────┐    ┌────────┐     ┌──────────┐    ┌──────────┐    ┌─────────┐     ┌──────────┐
 │Profile │──▶ │Code,   │ ──▶ │Synthetic │──▶ │Recordings│──▶ │Modules, │ ──▶ │Verdict,  │
 │& risk  │    │config, │     │& replayed│    │& call    │    │review   │     │fixes, CI │
 │class   │    │prompt  │     │calls     │    │timestamps│    │findings │     │gate      │
 └────────┘    └────────┘     └──────────┘    └──────────┘    └─────────┘     └──────────┘
```

---

## It asks before it judges

Generic checkers tell you your prompt should be "concise". This one quotes your line and asks if you meant it:

> **Line 9 says "Speak only Telugu". If the parent answers in Hindi, should the agent stay in Telugu?**
> - *Keep Telugu only (now)*: no drift after a misheard word · non-Telugu parents are lost
> - *Switch after two turns*: keeps those parents · voice and STT must support both

Say it's intentional and it stops being a finding. Say it isn't and you have your fix. Until the high-stakes
questions are answered, the verdict stays **INCOMPLETE**.

---

## Commands

| What you're doing | Ask, or run `/voice-eval …` | What runs |
|---|---|---|
| Is it ready to launch? | "Evaluate my voice agent" · `/voice-eval` | Every applicable module, in parallel as subagents where the harness supports it |
| Check one part | "Only check VAD and turn-taking" · `/voice-eval vad` | Intent (short) + that module |
| Is this the right design? | "Question my prompt" · `/voice-eval questions` | "Is this intentional?" questions with pros and cons |
| Something's wrong on calls | "It keeps cutting people off" | The modules behind that symptom |
| Fast static check, CI | "Quick check" · `/voice-eval quick` | Deterministic checks + report, no simulations |
| Test a new prompt on real calls | "Replay last week's calls against v2" · `/voice-eval replay exports/` | Import, replay scenarios, outcome comparison |
| Did my fix work? | "Compare with the previous report" | Any of the above + before/after |

Modules: `intent`, `prompt`, `conversation`, `tools`, `pipeline`, `live`, `vad`, `telephony`, `wiring`, `platform`, `recordings`, `safety`, `latency`, `operations`.

---

## Quick start

**Any agent, one command.** The open [skills CLI](https://github.com/vercel-labs/skills) detects your coding agents and installs into each one:

```bash
npx skills add spiritcoder666/voice-agent-evals
```

Flags: `-g` (all projects), `-a codex -a cursor` (pick agents), `-y` (no prompts).

<details>
<summary><b>Claude Code</b>: plugin with <code>/voice-eval</code> and evaluator subagents</summary>

```
/plugin marketplace add spiritcoder666/voice-agent-evals
/plugin install voice-agent-evals@voice-agent-evals
```

Then `/voice-eval`, `/voice-eval quick`, `/voice-eval vad` or `/voice-eval replay exports/`.
</details>

<details>
<summary><b>Codex</b>: native plugin</summary>

```bash
codex plugin marketplace add spiritcoder666/voice-agent-evals
codex plugin add voice-agent-evals@voice-agent-evals
```

Invoke with `@voice-agent-evals evaluate my agent`.
</details>

<details>
<summary><b>Gemini CLI</b></summary>

```bash
gemini skills install https://github.com/spiritcoder666/voice-agent-evals.git --path skills
```

For `/voice-eval`, copy `.gemini/commands/voice-eval.toml` into your project's `.gemini/commands/`.
</details>

<details>
<summary><b>Cursor, OpenCode, Copilot, others / manual</b></summary>

Use `npx skills add`, or copy `skills/voice-agent-evals/` into the agent's skills folder (for example `.cursor/skills/`, `.opencode/skills/`, `.agents/skills/`, `~/.codex/skills/`).
</details>

Setup details and install checks for every harness: [docs/harness-setup.md](docs/harness-setup.md). A step-by-step path from the first run to CI: [docs/getting-started.md](docs/getting-started.md).

Then open your voice agent's repo and ask:

> Evaluate my voice agent. Is it ready to launch?

> Analyse the call recordings in `recordings/` and tell me why callers say "hello?".

> Test the Telugu post-consultation prompt and compare it with last week's report.

## What it evaluates

| Module | Checks | Evidence |
|---|---|---|
| **Intent & spec** | Understands what the agent is *for* first: purpose, business outputs, call flow, risk class, runtime variables. Finds contradictions, dead-end branches, outputs nothing captures, promises no tool can keep. | prompt lines |
| **Prompt** | Speech-ready rules (turn length, one question, numbers in words, no markdown), scripted lines that break the prompt's own rules, examples that get copied literally, language and script rules, size. | prompt lines |
| **Conversations** | Scenarios generated from the flow map and run with separate caller and agent-under-test roles, then judged by an independent judge on a 9-dimension voice rubric. Personas include code-mixed, elderly, silent, angry, wrong person, prompt injection. | transcript turns |
| **Tools & post-call** | Prompt ↔ tool schema ↔ post-call schema: undefined tools, end reasons missing from enums, arguments the prompt asks for that the tool doesn't have. With real calls: every post-call record checked against what was actually said. | prompt + schema lines, transcript turns |
| **Cascaded pipeline** | STT language and code-mixing, LLM settings, TTS voice/script/sample rate, interruptions, fallbacks. | code lines |
| **Live / speech-to-speech** | Who ends the turn (server VAD vs local), session limits, prompt size, transcription for QA, tool-call vs audio timing. | code lines |
| **VAD & turn-taking** | Silero/other VAD params vs phone audio, stop/start times with and without a turn model, backchannels, echo, idle handling. | code lines, recordings |
| **Telephony** | Audio format, hang-up after the farewell, idle timeouts, answering-machine detection, recording/consent, calling rules. | code lines |
| **Code & WebSocket wiring** | One call traced hop by hop: socket authentication, codecs, barge-in that clears the provider's buffer, state shared between callers, blocking calls, disconnects, settings the installed framework ignores, secrets. | code lines |
| **Hosted platform config** | Vapi, Retell and ElevenLabs exports: webhook authentication, silence and duration limits, interruptions, language, voicemail. | config fields |
| **Real call recordings** | Measured from dual-channel WAV (PCM, μ-law, A-law): response latency p50/p90, talk-overs, agent cut-ins, dead air, first-word delay, levels, clipping. | timestamps |
| **Safety & compliance** | Emergencies at any point, medical/financial advice, privacy and identity, AI disclosure, unauthorized commitments, prompt injection. | prompt lines, turns |
| **Production operations** | Load, monitoring, provider outages, rollout and rollback, spend limits, data retention, and a 25-line go/no-go list. | code, team answers |
| **Latency & cost** | Per-turn budget, floors you control (VAD stop, prompt size, blocking tools), first-word time. From call logs: plain replies vs replies waiting on a tool, and the slowest stage. | config, measurements, timestamps |

## Run it on every prompt change (GitHub Action)

```yaml
# .github/workflows/voice-agent-evals.yml  (full example: examples/voice-agent-evals.yml)
on:
  pull_request:
    paths: ["prompts/**", "tools.json", "**/*.py"]
permissions: { contents: read, pull-requests: write }
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: spiritcoder666/voice-agent-evals@main
        with:
          prompt: prompts/agent.md
          tools: tools.json
          post-call: post_call_schema.json
          fail-on: critical   # or high, never
```

It runs the deterministic audit (code, config, prompt, tools, recordings, post-call data), posts the verdict as a PR comment, uploads the full report and fails the check on critical issues. No API key. Model-judged parts (intent, simulated calls, safety) still need a full run in your coding agent.

## Bring in real calls

```bash
python3 $S/import_transcripts.py exports/ --out evals/real_transcripts --records-out evals/real_records
python3 $S/audit.py --prompt prompts/agent.md --transcripts evals/real_transcripts --records evals/real_records --out evals
python3 $S/make_replay.py evals/real_transcripts --out evals/replay_scenarios.json   # real callers as a regression suite
python3 $S/build_report.py --evals evals --title "v5" --html
```

- **Import** reads Vapi call objects and end-of-call reports, Retell calls (with word timings and tool calls), Twilio Conversation Intelligence (classic) Sentences JSON, LiveKit session history, OpenAI-style message lists (Pipecat context dumps), generic JSON and `Agent: / Caller:` text. Platform post-call data (Retell `call_analysis`, Vapi `analysis`) becomes records for the post-call check.
- **Timing from call logs**: reply gaps from the platform's timestamps, split into plain replies and replies that waited on a tool, so dead air after a slow tool is reported on its own. Add per-turn `{"type": "timing", "stt_ms", "llm_ttfb_ms", "tts_ttfb_ms", "tool_ms"}` lines to see which stage is slowest.
- **Replay**: each real caller's lines become a scenario, replayed against the new prompt (adaptive or strict), checking the agent still reaches the same outcome.
- **Outcome coverage**: the report lists end reasons the prompt defines that no simulated or real call reached.
- **HTML report**: `--html` writes one self-contained page you can send to anyone.

## Check what your agent wrote to the CRM

Give it real transcripts and the post-call records they produced:

```bash
python3 $S/check_postcall.py --records calls/records --transcripts calls/transcripts --schema post_call.json
```

It flags records the call doesn't support: a family member logged as `wrong_number` (critical), a callback time nobody said, a time the caller gave that never reached the record, enum values outside the schema, empty required fields, and numbers that were never spoken. Transcripts can be `.jsonl`, `.json` (`[{role, text}]` or `{"messages": [...]}`) or plain `Agent: / Caller:` text.

## How it works

1. **Intent first.** The evaluator writes an agent profile — what a successful call produces, who calls, the flow, the hard rules, the risk class — and judges everything else against it.
2. **Deterministic audit** (`audit.py`): scans your code with Python's AST (no imports, no execution, `.env` never read), applies config rules, lints the prompt, cross-checks tools and schemas, measures recordings.
3. **Module evaluators**: one per module, as a swarm of subagents where your harness supports it, or one by one. Each reviews the script findings (keep, re-grade or dismiss with a reason) and adds its own, each with evidence.
4. **Report** (`build_report.py`): verdict, scorecard, top fixes, details, and an honest coverage section.

Excerpt from the report on the test fixture bot (`tests/fixtures/pipecat_plivo_bot`):

```
## Verdict: FIX BEFORE LAUNCH
No critical issues, but 7 high-severity issue(s) will cause visible call failures.

| Module              | Status    | Score | 🔴 | 🟠 | 🟡 |
| Tools & post-call   | evaluated |    32 |    |  3 |  1 |
| VAD & turn-taking   | evaluated |    56 |    |  1 |  3 |
| Real call recordings| evaluated |    24 |    |  1 |  7 |
...
1. 🟠 Response latency p90 is 2.6 s (p50 1.4 s) across 6 replies — call_stereo_mulaw.wav
2. 🟠 auto_hang_up is off and no hang-up call was found — bot.py:25
3. 🟠 End reason `no_response` is used in the prompt but not in end_call's enum — prompt.md line 14
```

## Scripts (Python 3.9+, no dependencies)

The skill runs these for you; they also work on their own and in CI.

```bash
S=skills/voice-agent-evals/scripts
python3 $S/audit.py --project . --prompt prompts/agent.md --tools tools.json \
  --post-call post_call.json --recordings recordings/ --out evals   # every deterministic check
python3 $S/analyze_audio.py recordings/ --agent-channel 0             # just the recordings
python3 $S/build_report.py --evals evals --title "Fee reminder v4" --baseline old/report.json
```

| Script | Does |
|---|---|
| `audit.py` | runs every deterministic check in one go |
| `scan_project.py` | extracts VAD/turn/transport/serializer/service/model/tool/prompt settings from code |
| `check_config.py` | rules for VAD, telephony, live models, cascaded pipelines, latency |
| `check_wiring.py` | code and WebSocket wiring, production signals (Python and JavaScript/TypeScript) |
| `check_platform.py` | Vapi, Retell, ElevenLabs config exports |
| `score_stt.py` | transcription accuracy from checked transcripts |
| `check_tools.py` | prompt ↔ tools ↔ post-call schema consistency |
| `import_transcripts.py` | real call exports (Vapi, Retell, Twilio classic, LiveKit, OpenAI messages, JSON, text) → transcripts + records |
| `make_replay.py` | real calls → replay scenarios for regression runs |
| `analyze_timing.py` | reply gaps from call timestamps (plain vs tool), per-stage timing, dead air during tools |
| `html_report.py` | self-contained HTML report |
| `check_postcall.py` | real post-call records vs transcripts (wrong outcomes, lost or invented callback times, schema errors) |
| `analyze_audio.py` | call recording measurements (dual-channel or caller/agent file pairs) |
| `lint_prompt.py`, `check_transcripts.py` | prompt and transcript checks |
| `simulate.py`, `judge.py` | optional API mode for large repeated simulation runs (any OpenAI-compatible endpoint) |
| `build_report.py` | the final report and verdict |

**Recordings:** dual-channel WAV (agent and caller on separate channels) gives the full measurement set. Mono mixed recordings give levels and dead air only, and the report warns when any recording is mono.

**Frameworks detected today:** Pipecat (deepest support), LiveKit Agents, Vapi/Retell/ElevenLabs JSON configs; dated, sourced facts for Twilio, Plivo, Exotel, Telnyx and Vonage streams; telephony via Plivo, Twilio, Exotel, Telnyx, Vonage, Vobiz, Bandwidth. Other stacks still get intent, prompt, conversation, tools, recordings and safety.

## Limits

Simulated conversations test what the agent says and does, not ASR accuracy or audio quality; use recordings for those. Config rules are heuristics with confidence labels; confirm low-confidence items on a real call. External rules (telecom regulation, provider session limits) change; the evaluator is told to cite current sources rather than state them from memory.

## Principles

- **Intent first.** Everything is judged against what this agent is for, not generic taste.
- **No evidence, no finding.** Every finding cites a file:line, a transcript turn or a timestamp.
- **Measure where possible, judge where necessary.** Latency, talk-over and dead air come from recordings and call timestamps, not a model's opinion. The evaluator owns intent, conversations and safety, and reviews every script finding.
- **Independent roles.** The simulated agent sees only your prompt; the caller sees only its persona; the judge didn't write the transcripts.
- **Confidence and coverage stated.** Every finding has a confidence label; the report says what wasn't evaluated and what text simulation can't test.
- **Anti-rationalization.** The skill lists the shortcuts an evaluator is tempted to take ("the simulated calls passed, so it's ready") and why they're wrong, plus red flags and a verification checklist.
- **Progressive disclosure.** `SKILL.md` is the entry point; module playbooks load only for modules that run.

## Project structure

The portable core is `skills/voice-agent-evals/`. Harness folders only wire it in; see [docs/architecture.md](docs/architecture.md).

| Layer | Paths | Purpose |
|---|---|---|
| Skill core | `skills/voice-agent-evals/` (`SKILL.md`, `references/`, `scripts/`, `assets/`) | Workflow, module playbooks, conversation kit, deterministic scripts |
| Evaluator roles | `agents/` | Module auditor, caller, agent under test, judge |
| Claude Code adapter | `.claude-plugin/`, `commands/` | Marketplace metadata, `/voice-eval` |
| Codex adapter | `.codex-plugin/`, `.agents/plugins/` | Plugin metadata and marketplace entry |
| Gemini CLI adapter | `.gemini/commands/` | `/voice-eval` command |
| CI and releases | `action.yml`, `examples/`, `.github/workflows/`, `scripts/` | GitHub Action, example workflow, tests and release automation |
| Tests | `tests/` | Fixture bot, synthetic recordings, platform exports (Python 3.9 and 3.13) |
| Docs and community | `docs/`, `examples/sample-report/`, `CHANGELOG.md`, `.github/ISSUE_TEMPLATE/` | Architecture, harness setup, getting started, sample report, release notes, issue and PR templates |

## Contributing

Real call failures, config rules, framework scanners, importers and language packs are welcome. Comment `/assign` on an issue to claim it; every pull request gets tests on Linux and Windows, a title check and automatic labels. See [CONTRIBUTING.md](CONTRIBUTING.md); run `python3 -m unittest discover -s tests -p 'test_*.py'` before opening a PR. Release notes are in [CHANGELOG.md](CHANGELOG.md).

## Star history

[![Star history chart](https://api.star-history.com/svg?repos=spiritcoder666/voice-agent-evals&type=Date)](https://star-history.com/#spiritcoder666/voice-agent-evals&Date)

## Community

- Found a failure on a real call? [Share it](https://github.com/spiritcoder666/voice-agent-evals/issues/new?template=real_call_failure.yml) (anonymised) and it becomes a test.
- Wrong or missing finding? [Tell us](https://github.com/spiritcoder666/voice-agent-evals/issues/new?template=wrong_finding.yml).
- [Code of conduct](CODE_OF_CONDUCT.md) · [Security policy](SECURITY.md) · [Accessibility](ACCESSIBILITY.md) · [Cite this project](CITATION.cff)

## License

MIT
