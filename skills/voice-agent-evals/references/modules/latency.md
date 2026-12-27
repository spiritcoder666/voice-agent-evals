# Module: latency & cost

Where the seconds and the money go. Start from `latency.static.json`; measured numbers come from the recordings module.

## Check
- **Budget per turn:** list stages (VAD stop → STT final → LLM first token → TTS first audio → network/telephony, or VAD → live model first audio → network). Use measured values if logs/recordings exist; otherwise mark estimates as estimates.
- **Floors you control:** VAD stop_secs, turn-model wait, prompt size (input tokens per turn), tool calls that block speech, sentence aggregation before TTS.
- **First word:** session/connection warm-up at call start.
- **Cost per call:** prompt tokens × turns, audio minutes, telephony minutes — only if the user wants cost; state assumptions.
- **Targets for phone calls:** median reply under ~1 s, p90 under ~2 s; first agent word within ~1.5 s of the caller's hello.

## From call logs
`analyze_timing.py` (run by `audit.py` when `--transcripts` is given) measures reply gaps from
the platform's timestamps and splits them into plain replies and replies that waited on a tool.
Judge them separately: a slow plain reply points at VAD/STT/LLM/TTS; a slow tool reply points at
the tool and at whether the agent says something while it runs. With per-turn timing lines it
names the slowest stage. Timestamps from platforms are approximate: confirm with recordings.

For Twilio classic imports, numeric offsets (or numeric strings) are interpreted as seconds,
an assumption because the API documentation does not specify the unit. Null/missing offsets
remain absent, and any offset over six hours causes all timing for that call to be omitted
with a warning. Verify against recordings before relying on the measured latency.
