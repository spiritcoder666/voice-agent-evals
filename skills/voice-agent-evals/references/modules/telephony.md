# Module: telephony

The phone layer: provider, audio format, call control, compliance. Start from `telephony.static.json`.

## Check
- **Audio:** provider's stream format (Plivo/Twilio/Exotel: 8 kHz μ-law) matches the serializer and pipeline sample rates; no needless resampling.
- **Call control:** hang-up after end_call (auto_hang_up or explicit API call) after the farewell drains; transfers to a human if the prompt offers one; DTMF if menus exist.
- **Outbound handling:** answering-machine detection; voicemail rule; ring timeout; retries and their spacing; what a silent pickup does.
- **Idle and limits:** user-idle timeout; maximum call duration; websocket keepalive/reconnect.
- **Caller experience:** time from answer to first agent word (pre-warm the model session); hold-music handling vs the caller asking to wait.
- **Recording & consent:** whether calls are recorded, dual-channel (needed for the recordings module), and whether the prompt or IVR discloses recording where required.
- **Compliance (outbound):** calling hours, consent/opt-out, sender number type and registration rules for the country (for India check current TRAI/DLT rules for the call category). Don't state rules from memory as fact — cite a current source or ask the user.
- **Concurrency & cost:** concurrent call limits vs campaign size; per-minute cost if the user asks.
