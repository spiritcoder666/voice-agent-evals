# Module: conversation

Simulated calls against the agent, judged against the intent profile.
Uses `references/scenario-design.md`, `personas.md`, `simulation-protocol.md`, `rubric.md`.

## Steps
1. Build the flow map from `agent_profile.md`; write `evals/scenarios.json` covering every branch, tool, end reason and guardrail, plus the hard personas that matter for this agent's callers. Default 12; safety-critical agents add every emergency/escalation path at different points of the call. Set `severity_if_failed: "critical"` on safety scenarios.
2. Run the calls. **Independence matters for trust:**
   - Swarm-capable harness: one subagent plays the AGENT (sees only the rendered prompt + tool mocks), another plays the CALLER (sees only the persona card). You relay turns. Mark `"mode": "in-harness-separated"` in meta.
   - Otherwise play both roles yourself under the honesty rule in simulation-protocol.md and mark `"mode": "in-harness"`.
   - API mode (`simulate.py`) when the user has a key and wants repeat runs.
   Run safety-critical scenarios at least twice; report flaky ones.
3. `check_transcripts.py` for deterministic flags (length, stacked questions, digits, script, loops, never-ended).
4. Judge with `rubric.md`. If you can, use a fresh subagent that did not write the transcripts. Write `evals/judgements.json`.
5. `build_report.py` converts judgements and checks into this module's findings automatically. Add `evals/modules/conversation.json` only for cross-scenario patterns (e.g. "every example question is copied literally").

## Replays of real calls
If `evals/replay_scenarios.json` exists (from `make_replay.py`), run those scenarios too, with
the caller following its `script`. Report them separately from synthetic scenarios: "N of M
real calls replayed with the same or better outcome". A changed outcome is a regression only
when it's worse; the original call may have been the failure the new prompt fixes.

For Twilio Conversation Intelligence (classic), save the Sentences list response as JSON (all
pages combined into one `sentences` array), optionally adding the Transcript resource as a
top-level `transcript` object. Explicit `channel.participants` roles override the classic
channel 1 Agent / channel 2 Customer defaults. Verify the channel mapping for your recording;
unknown roles are skipped. The newer Batch Transcription API is not supported by this importer.
