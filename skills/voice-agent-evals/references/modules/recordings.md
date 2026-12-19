# Module: real call recordings

Measured, not simulated. Run `analyze_audio.py` on dual-channel recordings (or caller/agent file pairs).

## Steps
1. Confirm channel mapping: auto mode assumes the first speaker is the agent (outbound). For inbound calls pass `--agent-channel`.
2. Read `recordings.measured.json`: latency p50/p90, talk-overs (barge-in failures), agent cut-ins (turn ends too early), dead air, first-word delay, levels, clipping.
3. If transcripts with timestamps exist, line them up with the timeline to explain each bad event (what the agent was doing during dead air, what it said when it talked over).
4. Connect causes: cut-ins → vad stop_secs; talk-overs → interruptions/echo; dead air → tool latency or idle handling; slow first word → session warm-up.
5. Listen-level QA only if the user asks and the harness can play/transcribe audio; otherwise stick to measurements.

Thresholds used: p90 > 2.0 s high, p50 > 1.2 s medium, any talk-over > 1 s medium, ≥ 2 cut-ins per call medium, dead air > 3 s medium.
Mono mixed recordings can't separate speakers — report that as a coverage limit.
