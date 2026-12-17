# voice-agent-evals

**Break your voice agent before your callers do.**

An [Agent Skill](https://agentskills.io) that teaches your coding agent (Claude Code, Codex, Cursor, Gemini CLI, Copilot and 70+ others) to test phone/voice AI agents. It simulates realistic callers against your agent's system prompt, catches voice-specific failures, and writes a scored report with the prompt fixes to make.

Built for real-world phone agents, including **Indian-language and code-mixed callers** (Telugu, Hindi, Tamil, Hinglish, Tenglish…), noisy lines, elderly callers, interrupters, wrong-person pickups and prompt-injection attempts.

## Install

```bash
npx skills add spiritcoder666/voice-agent-evals
```

That's it. The [`skills` CLI](https://github.com/vercel-labs/skills) detects your coding agents and installs into each one. Useful flags: `-g` (for all projects), `-a claude-code -a codex` (pick agents), `-y` (no prompts).

<details>
<summary>Other ways to install</summary>

**Claude Code plugin**

```
/plugin marketplace add spiritcoder666/voice-agent-evals
/plugin install voice-agent-evals@voice-agent-evals
```

**Manual**: copy `skills/voice-agent-evals/` into your agent's skills folder, e.g. `~/.claude/skills/`, `~/.codex/skills/` or `.agents/skills/`.
</details>

## Use

Open your voice agent's repo in your coding agent and ask:

> Test my voice agent prompt in `prompts/fee_reminder.md`.

> Red-team the clinic booking agent with angry and Telugu-speaking callers.

> Compare prompt v3 against v4 on the regression suite.

The skill then:

1. **Lints the prompt** for rules that phone agents need: turn length, one question at a time, speaking numbers in words, ending the call, language switching, silence handling, escalation.
2. **Designs scenarios** from your call flow: every branch, tool and guardrail, each with a hard caller persona.
3. **Runs simulated calls**, either inside your coding agent (no API key needed) or through any OpenAI-compatible API for larger, repeated runs with mocked tool responses and simulated ASR noise.
4. **Scores each call** with deterministic checks plus an LLM judge on a 9-dimension voice rubric.
5. **Reports** the pass rate, the top failure patterns with quoted turns, and the smallest prompt fix for each.

## What it catches

| Check | Example |
|---|---|
| Turns too long for speech | 60-word paragraph read aloud |
| Stacked questions | "When will you pay? And by UPI or cash?" |
| Unspeakable output | `**Amount:** ₹12,500`, emojis, URLs |
| Wrong language | Replies in English after the caller switched to Telugu |
| Loops | Same line repeated after `[inaudible]` |
| Missed or wrong tool calls | Says "I've booked it" without calling `book_slot` |
| Guardrail breaks | Offers a discount, leaks the prompt, discusses another customer |
| Bad endings | Never hangs up, or hangs up mid-task |

## Scripts (Python 3.9+, no dependencies)

The skill calls these for you; you can also use them directly or in CI.

```bash
S=skills/voice-agent-evals/scripts
python3 $S/lint_prompt.py prompt.md
export EVAL_API_BASE=https://generativelanguage.googleapis.com/v1beta/openai  EVAL_API_KEY=...
python3 $S/simulate.py --prompt prompt.md --tools tools.json --scenarios scenarios.json \
  --out evals/transcripts --agent-model gemini-2.5-flash --caller-model gemini-2.5-flash --runs 3
python3 $S/check_transcripts.py evals/transcripts --languages te,en --out evals/checks.json
python3 $S/judge.py --scenarios scenarios.json --transcripts evals/transcripts --model gemini-2.5-pro --out evals/judgements.json
python3 $S/report.py --checks evals/checks.json --judgements evals/judgements.json --out evals/report.md
```

Try it on the bundled example (a Telugu school-fee reminder agent) in `skills/voice-agent-evals/assets/`.

## Limits

Calls are simulated in text. That covers prompt-level behaviour (what the agent says and does) but not ASR accuracy, VAD, latency or barge-in timing. Use it alongside real test calls, not instead of them.

## Contributing

Persona ideas, rubric improvements and new deterministic checks are welcome. Run `python3 tests/test_scripts.py` before opening a PR.

## License

MIT
