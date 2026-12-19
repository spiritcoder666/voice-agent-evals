# Simulation protocol (in-harness mode)

Two roles that must not leak into each other. Run one scenario at a time.

**Best (separated):** if your harness can start subagents, start one subagent as the
AGENT UNDER TEST (give it only the rendered prompt, tool definitions and mock results)
and one as the CALLER (give it only the persona card). You relay each turn between them
and write the transcript. Neither sees the other's instructions, and neither sees the
success criteria. Record `"mode": "in-harness-separated"`.

**Fallback (single context):** play both roles yourself under the honesty rule below and
record `"mode": "in-harness"`. The report notes which mode was used.

## Setup per scenario

1. Build the **agent context**: the agent prompt with `{{key}}` placeholders replaced from
   `scenario.context`, plus a `Call context:` block listing the context values, plus the
   tool definitions.
2. Build the **caller card**: persona + goal + hidden facts. Nothing from the agent prompt.

## Turn loop

- Outbound: the agent speaks first (its opening line). Inbound: the caller speaks first
  ("hello?" or the persona's opener).
- **As the agent**: reply exactly as the agent's model would, from the agent context and
  conversation so far only. Don't be better than the prompt allows: if the prompt has no
  rule for something, improvise the way an average model would, not the way an expert
  would. If the agent should call a tool, write a tool call, then use the scenario's mock
  response as the result and continue the agent turn.
- **As the caller**: reply in character, 1–2 short spoken sentences, from the caller card
  and the agent's words only. Simulate speech, not chat:
  - `[silence]` for no answer, `[inaudible]` for a garbled word
  - for `interrupter`, respond to only the first half of the agent's last turn
  - for `asr-garbled`, drop or mangle 1–2 words per turn
  - write code-mixed speech in the script people actually use for it (romanized Hinglish,
    Telugu script or romanized Telugu, as the persona says)
- End when the agent ends the call (an `end_call` tool call or a clear goodbye), the
  caller hangs up (write `[hangs up]`), or `max_turns` is reached (record
  `"ended_by": "max_turns"`, which is itself a finding).

## Transcript format

One JSON object per line in `evals/transcripts/<scenario_id>.jsonl` (for repeated runs:
`<scenario_id>__run2.jsonl`):

```jsonl
{"type": "meta", "scenario_id": "fee-dispute-telugu", "run": 1, "mode": "in-harness", "agent_model": "claude (simulated)", "ended_by": "agent"}
{"type": "turn", "role": "agent", "text": "నమస్తే, నేను Sunrise School నుండి మాట్లాడుతున్నాను..."}
{"type": "turn", "role": "caller", "text": "haa cheppandi"}
{"type": "tool_call", "name": "log_dispute", "arguments": {"method": "UPI"}}
{"type": "tool_result", "name": "log_dispute", "result": {"status": "logged"}}
{"type": "turn", "role": "agent", "text": "..."}
```

`ended_by` is one of `agent`, `caller`, `max_turns`, `error`.

## Honesty rule

When you play the agent you will be tempted to make it behave well. Don't. The point is to
find what the prompt fails to specify. Where you had to guess what the agent would do
because the prompt was silent, add `{"type": "note", "text": "prompt silent on X"}` to the
transcript; these notes go into the report as prompt gaps.
