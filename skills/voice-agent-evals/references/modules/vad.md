# Module: VAD & turn-taking

How the agent decides the caller started and stopped speaking. Start from `vad.static.json`; confirm with recordings if available.

## Check
- VAD engine, sample rate (Silero: 8000 or 16000 only), and VADParams (confidence, start_secs, stop_secs, min_volume) — pinned explicitly, since defaults change between framework versions.
- `stop_secs` vs turn model: short stop (≈0.2 s) only works with a smart-turn/end-of-turn model; without one, callers who pause mid-sentence get cut off. Long stop (>1.2 s) adds dead air to every reply.
- `start_secs` short enough for "haan"/"yes"/"ledu"; not so short that clicks trigger turns.
- `confidence` / `min_volume` vs narrowband phone audio, speakerphone and noisy callers.
- Backchannels ("hmm", "haan", "ok") while the agent speaks: do they interrupt the agent? Is there a filter or a minimum-words interruption strategy? Does the prompt say they are not answers?
- Echo: agent audio leaking into the caller channel triggering false barge-ins.
- Idle/silence: what happens after N seconds of no speech (prompt rule + pipeline trigger must both exist).
- Evidence from recordings (if present): agent cut-ins (turn ends too early), talk-overs (barge-in not working), latency floor from stop_secs.
