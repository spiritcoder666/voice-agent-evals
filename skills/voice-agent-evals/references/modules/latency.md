# Module: latency & cost

Where the seconds and the money go. Start from `latency.static.json`; measured numbers come from the recordings module.

## Check
- **Budget per turn:** list stages (VAD stop → STT final → LLM first token → TTS first audio → network/telephony, or VAD → live model first audio → network). Use measured values if logs/recordings exist; otherwise mark estimates as estimates.
- **Floors you control:** VAD stop_secs, turn-model wait, prompt size (input tokens per turn), tool calls that block speech, sentence aggregation before TTS.
- **First word:** session/connection warm-up at call start.
- **Cost per call:** prompt tokens × turns, audio minutes, telephony minutes — only if the user wants cost; state assumptions.
- **Targets for phone calls:** median reply under ~1 s, p90 under ~2 s; first agent word within ~1.5 s of the caller's hello.
