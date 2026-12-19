# Module: live / speech-to-speech models

For Gemini Live, OpenAI Realtime and similar. Skip if not used.

## Check (code/config + `live.static.json`)
- **Turn detection:** server-side activity detection vs local VAD — who decides the end of turn, and are both active? Sensitivity and silence-duration settings vs phone audio.
- **Interruptions:** barge-in enabled; what the model does with a cut-off reply.
- **Session limits:** maximum session duration and context vs longest expected call; resumption/compression if needed. Check the provider's current docs and cite them.
- **Prompt size:** tokens of system instruction (sent every session); latency and rule-following impact.
- **Language and voice:** language code / voice set explicitly; voice can speak the prompt's script.
- **Tool calls:** how the model's audio and function calls interleave — can end_call arrive before the farewell audio finishes? (Check the handler waits.)
- **Transcription:** input/output transcription on for QA and post-call analysis.
- **Audio format:** input/output sample rates vs telephony (8 kHz μ-law) and the resampling path.
- **Known model quirks** the user reports (language drift, disclaimers, reading instructions aloud) — check the prompt has a counter-rule and test it in conversation.
