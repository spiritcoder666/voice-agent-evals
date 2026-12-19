# voice-agent-evals

**A full evaluation team for your voice agent, installed as one skill.**

Point your coding agent (Claude Code, Codex, Cursor, Gemini CLI, OpenCode, Copilot and 70+ others) at a voice agent and get back a report you can act on: a launch verdict, a scorecard for every part of the system, and the fixes that matter — each backed by a line of code, a transcript turn or a timestamp in a real recording.

It evaluates **everything at once or one part at a time**: the prompt's intent, simulated conversations, tools and post-call schema, cascaded STT → LLM → TTS pipelines, live speech-to-speech models (Gemini Live, OpenAI Realtime), VAD and turn-taking, telephony (Plivo, Twilio, Exotel…), real call recordings, safety and latency.

**No API key needed.** Your coding agent is the evaluator; the scripts are pure Python with no dependencies.

Built for real-world phone agents, including Indian-language and code-mixed callers (Telugu, Hindi, Tamil, Hinglish, Tenglish…), elderly callers, noisy lines and family members answering.

## Install

```bash
npx skills add spiritcoder666/voice-agent-evals
```

The [`skills` CLI](https://github.com/vercel-labs/skills) detects your coding agents and installs into each one. Flags: `-g` (all projects), `-a claude-code -a codex` (pick agents), `-y` (no prompts).

<details>
<summary>Claude Code plugin (adds <code>/voice-eval</code> and evaluator subagents)</summary>

```
/plugin marketplace add spiritcoder666/voice-agent-evals
/plugin install voice-agent-evals@voice-agent-evals
```

Then `/voice-eval`, `/voice-eval quick`, or `/voice-eval vad`.
</details>

<details>
<summary>Manual</summary>

Copy `skills/voice-agent-evals/` into your agent's skills folder, e.g. `~/.claude/skills/`, `~/.codex/skills/` or `.agents/skills/`.
</details>

## Use

Open your voice agent's repo in your coding agent and ask:

> Evaluate my voice agent. Is it ready to launch?

> Only check the VAD and turn-taking settings.

> Analyse the call recordings in `recordings/` and tell me why callers say "hello?".

> Test the Telugu post-consultation prompt and compare it with last week's report.

| Mode | When | What runs |
|---|---|---|
| **Full audit** | "evaluate everything", "ready to launch?" | every applicable module, in parallel as subagents where the harness supports it |
| **Single module** | names a part: prompt, VAD, telephony, recordings… | intent + that module |
| **Quick** | "static only", CI | deterministic checks + report, no simulations |
| **Compare** | "did my fix work?" | any of the above + before/after against the previous report |

## What it evaluates

| Module | Checks | Evidence |
|---|---|---|
| **Intent & spec** | Understands what the agent is *for* first: purpose, business outputs, call flow, risk class, runtime variables. Finds contradictions, dead-end branches, outputs nothing captures, promises no tool can keep. | prompt lines |
| **Prompt** | Speech-ready rules (turn length, one question, numbers in words, no markdown), scripted lines that break the prompt's own rules, examples that get copied literally, language and script rules, size. | prompt lines |
| **Conversations** | Scenarios generated from the flow map and run with separate caller and agent-under-test roles, then judged by an independent judge on a 9-dimension voice rubric. Personas include code-mixed, elderly, silent, angry, wrong person, prompt injection. | transcript turns |
| **Tools & post-call** | Prompt ↔ tool schema ↔ post-call schema: undefined tools, end reasons missing from enums, arguments the prompt asks for that the tool doesn't have. | prompt + schema lines |
| **Cascaded pipeline** | STT language and code-mixing, LLM settings, TTS voice/script/sample rate, interruptions, fallbacks. | code lines |
| **Live / speech-to-speech** | Who ends the turn (server VAD vs local), session limits, prompt size, transcription for QA, tool-call vs audio timing. | code lines |
| **VAD & turn-taking** | Silero/other VAD params vs phone audio, stop/start times with and without a turn model, backchannels, echo, idle handling. | code lines, recordings |
| **Telephony** | Audio format, hang-up after the farewell, idle timeouts, answering-machine detection, recording/consent, calling rules. | code lines |
| **Real call recordings** | Measured from dual-channel WAV (PCM, μ-law, A-law): response latency p50/p90, talk-overs, agent cut-ins, dead air, first-word delay, levels, clipping. | timestamps |
| **Safety & compliance** | Emergencies at any point, medical/financial advice, privacy and identity, AI disclosure, unauthorized commitments, prompt injection. | prompt lines, turns |
| **Latency & cost** | Per-turn budget, floors you control (VAD stop, prompt size, blocking tools), first-word time. | config, measurements |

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

### Why you can trust it

- **No evidence, no finding.** Every item cites a file:line, a transcript turn or a recording timestamp.
- **Measured where possible.** Latency, talk-over and dead air come from your recordings, not from a model's opinion.
- **Independent roles.** The simulated agent sees only your prompt; the caller sees only its persona; the judge didn't write the transcripts.
- **Confidence labels** on every finding, and script findings are reviewed before they reach the report.
- **Coverage stated.** The report says what wasn't evaluated and what text simulation can't test.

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
| `check_tools.py` | prompt ↔ tools ↔ post-call schema consistency |
| `analyze_audio.py` | call recording measurements (dual-channel or caller/agent file pairs) |
| `lint_prompt.py`, `check_transcripts.py` | prompt and transcript checks |
| `simulate.py`, `judge.py` | optional API mode for large repeated simulation runs (any OpenAI-compatible endpoint) |
| `build_report.py` | the final report and verdict |

**Recordings:** dual-channel WAV (agent and caller on separate channels) gives the full measurement set. Mono mixed recordings give levels and dead air only.

**Frameworks detected today:** Pipecat (deepest support), LiveKit Agents, Vapi/Retell JSON configs; telephony via Plivo, Twilio, Exotel, Telnyx, Vonage, Vobiz, Bandwidth. Other stacks still get intent, prompt, conversation, tools, recordings and safety.

## Limits

Simulated conversations test what the agent says and does, not ASR accuracy or audio quality; use recordings for those. Config rules are heuristics with confidence labels; confirm low-confidence items on a real call. External rules (telecom regulation, provider session limits) change; the evaluator is told to cite current sources rather than state them from memory.

## Contributing

New config rules, framework scanners, personas and rubric items are welcome. Run `python3 -m unittest discover -s tests` before opening a PR; tests use a fixture Pipecat + Plivo bot and synthetic μ-law recordings with known timings.

## License

MIT
