#!/usr/bin/env python3
"""Rule checks on a scanned voice agent project (output of scan_project.py).

Writes module results for vad, telephony, live, pipeline and latency to
<out>/modules/<module>.static.json. Every finding cites file:line evidence.
Rules are heuristics from common production failures; findings carry a
confidence level, and the harness reviews them before they reach the report.

Usage: check_config.py evals/project_scan.json [--prompt PROMPT_FILE] [--out evals]
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ev, estimate_tokens, finding, module_result, write_module  # noqa: E402

TEL_SERIALIZERS = re.compile(r"(Plivo|Twilio|Exotel|Telnyx|Vonage|Vobiz|Bandwidth)FrameSerializer")


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def calls(scan, rx):
    r = re.compile(rx)
    return [c for c in scan["calls"] if r.search(c["name"])]


def loc(c):
    return f"{c['file']}:{c['line']}"


def arg_quote(c, keys):
    parts = [f"{k}={c['args'][k]}" for k in keys if k in c["args"]]
    return f"{c['name']}({', '.join(parts)})"


def detect(scan):
    names = " ".join(c["name"] for c in scan["calls"])
    models = " ".join(m["value"] for m in scan["model_strings"])
    live = bool(re.search(r"GeminiLive|GeminiMultimodalLive|Realtime(Beta)?LLMService|RealtimeModel|"
                          r"OpenAIRealtime|NovaSonic|UltravoxRealtime", names)) or \
        bool(re.search(r"native-audio|-live-|realtime", models, re.I))
    cascaded = bool(re.search(r"STTService|TTSService", names)) or bool(re.search(r"\bstt\b|\btts\b", names, re.I))
    tel = [t["name"] for t in scan.get("telephony", [])]
    return {"live": live, "cascaded": cascaded and not (live and not re.search(r"STTService", names)),
            "telephony": tel, "serializers": [c for c in calls(scan, TEL_SERIALIZERS.pattern)]}


def check_vad(scan, det):
    F = []
    vads = calls(scan, r"VADAnalyzer|VadAnalyzer|^SileroVAD|silero")
    params = calls(scan, r"^VADParams$")
    turn = calls(scan, r"SmartTurn|TurnAnalyzer|TurnDetector|EOUModel|MultilingualModel|TurnStrateg")
    has_turn = bool(turn) or "turn_detection" in scan["signals"]
    metrics = {"vad_analyzers": [c["name"] for c in vads], "turn_models": [c["name"] for c in turn],
               "vad_params": [dict(c["args"], _at=loc(c)) for c in params]}
    if not vads and not params:
        if det["live"]:
            F.append(finding("vad", "server-vad-only", "No local VAD found; turn-taking relies on the live model's server VAD",
                             "info", confidence="medium",
                             impact="Server VAD settings decide when the agent interrupts and responds; they are tuned for clean wideband audio, not 8 kHz phone lines.",
                             fix="Check the live model's activity-detection settings (sensitivity, silence duration) or add a local VAD such as Silero."))
        else:
            F.append(finding("vad", "no-vad", "No VAD analyzer found in the code", "high", confidence="medium",
                             impact="Without VAD the pipeline can't tell when the caller starts or stops speaking, so barge-in and turn ends break.",
                             fix="Configure a VAD (e.g. SileroVADAnalyzer) on the transport or user aggregator."))
    for c in vads:
        sr = num(c["args"].get("sample_rate"))
        if "Silero" in c["name"] and sr and sr not in (8000, 16000):
            F.append(finding("vad", "silero-sample-rate", f"Silero VAD sample_rate={sr}; Silero supports only 8000 or 16000 Hz", "high",
                             evidence=[ev(loc(c), quote=arg_quote(c, ["sample_rate"]))],
                             impact="Unsupported rates fail or misdetect speech.", fix="Use 8000 for phone audio or 16000."))
    if vads and not params:
        F.append(finding("vad", "default-params", "VAD uses default VADParams", "info", confidence="medium",
                         evidence=[ev(loc(vads[0]), quote=vads[0]["name"])],
                         impact="Defaults differ by Pipecat version (stop_secs 0.2 in current releases, 0.8 in older ones). 0.2 assumes a smart-turn model decides the end of turn.",
                         fix="Pin VADParams explicitly so an upgrade can't change turn-taking."))
    for c in params:
        a = c["args"]
        stop, start, conf, vol = (num(a.get(k)) for k in ("stop_secs", "start_secs", "confidence", "min_volume"))
        e = [ev(loc(c), quote=arg_quote(c, ["confidence", "start_secs", "stop_secs", "min_volume"]))]
        if stop is not None and stop < 0.4 and not has_turn:
            F.append(finding("vad", "stop-secs-short", f"stop_secs={stop} with no turn-detection model", "high", evidence=e, confidence="medium",
                             impact="The turn ends after a short pause, so callers who pause mid-sentence (elderly, code-mixed, thinking about a date) get cut off and the agent answers half an answer.",
                             fix="Add a smart-turn / end-of-turn model, or raise stop_secs to about 0.6–0.8 for phone calls and measure."))
        if stop is not None and stop > 1.2:
            F.append(finding("vad", "stop-secs-long", f"stop_secs={stop} adds that much silence to every response", "medium", evidence=e,
                             impact="Every agent reply starts at least this late; callers say 'hello?' into the gap.",
                             fix="Use 0.6–0.8 s, or 0.2 with a turn-detection model."))
        if start is not None and start > 0.4:
            F.append(finding("vad", "start-secs-long", f"start_secs={start} may miss short replies", "medium", evidence=e,
                             impact="Short answers like 'haan', 'yes', 'ledu' can be shorter than this and are dropped.",
                             fix="Keep start_secs around 0.2."))
        if start is not None and start < 0.1:
            F.append(finding("vad", "start-secs-short", f"start_secs={start} triggers on clicks and coughs", "low", evidence=e,
                             impact="Noise starts a user turn and interrupts the agent.", fix="Use about 0.2."))
        if conf is not None and conf > 0.85:
            F.append(finding("vad", "confidence-high", f"confidence={conf} is strict for 8 kHz phone audio", "medium", evidence=e,
                             impact="Soft or distant speech on narrowband lines is missed.", fix="Profile on real call audio; 0.6–0.75 is a common range."))
        if conf is not None and conf < 0.5:
            F.append(finding("vad", "confidence-low", f"confidence={conf} lets background noise through", "medium", evidence=e,
                             impact="TV, traffic and other voices start user turns and interrupt the agent.", fix="Raise towards 0.7 and test with noisy recordings."))
        if vol is not None and vol > 0.75:
            F.append(finding("vad", "min-volume-high", f"min_volume={vol} ignores quiet callers", "medium", evidence=e,
                             impact="Callers far from the phone or on speakerphone are not heard.", fix="Lower towards 0.6 and test with quiet recordings."))
    return module_result("vad", F, metrics=metrics, summary=f"{len(vads)} VAD analyzer(s), {len(params)} VADParams, turn model: {'yes' if has_turn else 'no'}")


def check_telephony(scan, det):
    F = []
    sers = det["serializers"]
    metrics = {"providers": det["telephony"], "serializers": [c["name"] for c in sers]}
    if not det["telephony"] and not sers:
        return module_result("telephony", [], status="not_applicable", summary="No telephony provider found in the code.", metrics=metrics)
    for c in sers:
        params = c["args"].get("params")
        txt = json.dumps(params) if params else ""
        if re.search(r"auto_hang_up\W+False", txt) or c["args"].get("auto_hang_up") is False:
            hang = any(re.search(r"hang_?up|hangup|calls/.+DELETE|\.hangup\(", h.get("body", ""), re.I) for h in scan["handlers"])
            if not hang:
                F.append(finding("telephony", "no-hangup", "auto_hang_up is off and no hang-up call was found", "high",
                                 evidence=[ev(loc(c), quote=f"{c['name']}(params={txt[:120]})")],
                                 impact="After end_call the phone line stays open; the caller hears silence and you pay for the minutes.",
                                 fix="Turn auto_hang_up on, or hang up through the provider's API after the farewell plays."))
    pp = calls(scan, r"^(PipelineParams|FastAPIWebsocketParams|TransportParams|WebsocketServerParams|DailyParams)$")
    for c in pp:
        rin, rout = num(c["args"].get("audio_in_sample_rate")), num(c["args"].get("audio_out_sample_rate"))
        if sers and rin and rin not in (8000, 16000):
            F.append(finding("telephony", "odd-in-rate", f"audio_in_sample_rate={rin} on an 8 kHz phone line", "medium",
                             evidence=[ev(loc(c), quote=arg_quote(c, ["audio_in_sample_rate", "audio_out_sample_rate"]))],
                             impact="Extra resampling adds CPU and latency and can upset VAD models that expect 8 or 16 kHz.",
                             fix="Use 8000 (or 16000 if the STT/live model needs it)."))
        if c["args"].get("allow_interruptions") is False:
            F.append(finding("telephony", "no-interruptions", "allow_interruptions=False", "high",
                             evidence=[ev(loc(c), quote="allow_interruptions=False")],
                             impact="Callers can't cut in; the agent talks over 'hello? hello?' and over corrections.",
                             fix="Enable interruptions, and keep agent turns short instead."))
    end_handlers = [h for h in scan["handlers"] if (h.get("tool") or "").lower() in ("end_call", "endcall", "hang_up", "hangup")
                    or re.search(r"end_?call|hang_?up", h.get("handler") or "", re.I)]
    for h in end_handlers:
        body = h.get("body", "")
        ends = re.search(r"EndFrame|EndTaskFrame|CancelFrame|\.cancel\(|hang_?up|\.stop\(", body)
        waits = re.search(r"BotStoppedSpeaking|bot_stopped|wait_for|asyncio\.sleep|await .*sleep|TTSSpeakFrame|on_bot_stopped", body) \
            or "waits_for_bot_stopped_speaking" in scan["signals"]
        if ends and not waits:
            F.append(finding("telephony", "farewell-cut", f"end_call handler `{h['handler']}` ends the call without waiting for speech to finish", "medium",
                             confidence="medium", evidence=[ev(f"{h['file']}:{h['line']}", quote=body.splitlines()[0] if body else h['handler'])],
                             impact="With live models the farewell audio can still be streaming when the frame ends the pipeline; callers hear the goodbye cut off.",
                             fix="Wait for the bot to stop speaking (e.g. a BotStoppedSpeakingFrame or a short drain delay) before pushing EndFrame/EndTaskFrame. Verify on a real call."))
    if not end_handlers and scan["tools"]:
        if any((t["name"] or "").lower() == "end_call" for t in scan["tools"]):
            F.append(finding("telephony", "end-call-handler-missing", "end_call tool is defined but no handler was found", "medium", confidence="low",
                             impact="If nothing handles end_call, the model 'ends' the call but the line stays open.",
                             fix="Register a handler for end_call that hangs up after the farewell."))
    if "idle_handling" not in scan["signals"]:
        F.append(finding("telephony", "no-idle", "No user-idle / silence timeout found", "medium", confidence="medium",
                         impact="Prompt rules like 'if silent twice, end the call' only work if the pipeline gives the model a turn after silence. Without it a dead line stays open until the provider's timeout.",
                         fix="Add a user-idle handler (e.g. UserIdleProcessor or the framework's idle timeout) that prompts once, then ends the call."))
    if "voicemail_detection" not in scan["signals"]:
        F.append(finding("telephony", "no-amd", "No answering-machine detection found", "low", confidence="medium",
                         impact="Voicemail is detected only if the model recognises a greeting; it may talk to a machine for the whole call.",
                         fix="Enable the provider's machine detection on outbound calls, or keep a clear voicemail rule in the prompt."))
    if "dtmf" in scan["signals"]:
        F.append(finding("telephony", "dtmf", "DTMF handling present", "info", evidence=[ev(scan["signals"]["dtmf"])],
                         impact="Keypad input is available.", fix="Make sure the prompt says what each key does."))
    return module_result("telephony", F, metrics=metrics, summary=f"Providers: {', '.join(det['telephony']) or 'unknown'}; serializers: {', '.join(c['name'] for c in sers) or 'none found'}")


def check_live(scan, det, prompt_text):
    F = []
    if not det["live"]:
        return module_result("live", [], status="not_applicable", summary="No speech-to-speech / live model found.")
    lives = calls(scan, r"GeminiLive|GeminiMultimodalLive|Realtime|NovaSonic|Ultravox")
    models = [m for m in scan["model_strings"] if re.search(r"live|native-audio|realtime", m["value"], re.I)]
    metrics = {"services": [c["name"] for c in lives], "models": [m["value"] for m in models]}
    if prompt_text:
        tok = estimate_tokens(prompt_text)
        metrics["prompt_tokens_est"] = tok
        if tok > 8000:
            F.append(finding("live", "prompt-large", f"System prompt is about {tok} tokens", "medium", confidence="medium",
                             impact="Large prompts raise per-turn latency and cost on live models, and rules late in the prompt are followed less reliably over long calls.",
                             fix="Remove repeated blocks and move rarely used detail into short sections; re-run the evals after trimming."))
    local_vad = calls(scan, r"VADAnalyzer|^VADParams$")
    if local_vad:
        F.append(finding("live", "two-vads", "Local VAD plus a live model: check which one ends the user's turn", "info", confidence="low",
                         evidence=[ev(loc(local_vad[0]), quote=local_vad[0]["name"])],
                         impact="If both the local VAD and the model's server-side activity detection are active, they can disagree and cause double responses or missed barge-ins.",
                         fix="Decide which one drives turn-taking and disable or align the other."))
    if "transcription" not in scan["signals"] and "call_recording" not in scan["signals"]:
        F.append(finding("live", "no-transcripts", "No transcription or call recording found", "medium", confidence="medium",
                         impact="Without transcripts or recordings you can't QA calls, run post-call analysis, or measure latency.",
                         fix="Enable input/output audio transcription on the live session or record calls (dual-channel if possible)."))
    for c in lives:
        if not any(k in c["args"] for k in ("system_instruction", "instructions", "params", "settings")):
            F.append(finding("live", "no-config", f"{c['name']} created without visible settings", "info", confidence="low",
                             evidence=[ev(loc(c), quote=c["name"])],
                             impact="Voice, language and modality settings may be defaults.", fix="Set voice, language and system instruction explicitly."))
    F.append(finding("live", "session-limit", "Check the live session's maximum duration against your longest call", "info", confidence="medium",
                     impact="Live sessions have duration and context limits; a long call can be dropped or lose context.",
                     fix="Compare the provider's current session limit with your call length; use session resumption or context compression if needed."))
    return module_result("live", F, metrics=metrics, summary=f"Live services: {', '.join(metrics['services']) or 'detected from model names'}")


def check_pipeline(scan, det):
    F = []
    stt, tts, llm = calls(scan, r"STTService$"), calls(scan, r"TTSService$"), calls(scan, r"LLMService$")
    metrics = {"stt": [c["name"] for c in stt], "tts": [c["name"] for c in tts], "llm": [c["name"] for c in llm]}
    if not stt and not tts:
        return module_result("pipeline", [], status="not_applicable", summary="No cascaded STT/TTS services found.", metrics=metrics)
    for c in stt:
        a = json.dumps(c["args"])
        if not re.search(r"language|lang", a, re.I):
            F.append(finding("pipeline", "stt-language", f"{c['name']} has no language set", "medium", confidence="medium",
                             evidence=[ev(loc(c), quote=c["name"])],
                             impact="Auto-detect on short phone utterances often picks the wrong language for Telugu/Hindi/code-mixed speech.",
                             fix="Set the expected language(s) explicitly; use a model that supports code-mixing for Indian languages."))
    for c in tts:
        sr = num(c["args"].get("sample_rate"))
        if sr and det["telephony"] and sr > 16000:
            F.append(finding("pipeline", "tts-rate", f"{c['name']} sample_rate={sr} on a phone line", "low",
                             evidence=[ev(loc(c), quote=arg_quote(c, ["sample_rate"]))],
                             impact="Audio is resampled to 8 kHz anyway; higher rates add bandwidth and latency.", fix="Request 8000 or 16000 from TTS if supported."))
    for c in llm:
        t = c["args"].get("temperature")
        if isinstance(t, (int, float)) and t > 0.8:
            F.append(finding("pipeline", "temperature", f"{c['name']} temperature={t}", "low", evidence=[ev(loc(c), quote=f"temperature={t}")],
                             impact="High temperature makes scripted lines and tool calls less consistent.", fix="Use 0.2–0.6 for scripted voice agents."))
    return module_result("pipeline", F, metrics=metrics, summary=f"STT: {', '.join(metrics['stt']) or '-'}; LLM: {', '.join(metrics['llm']) or '-'}; TTS: {', '.join(metrics['tts']) or '-'}")


def check_latency(scan, det, prompt_text):
    F, m = [], {}
    if prompt_text:
        m["prompt_tokens_est"] = estimate_tokens(prompt_text)
    stages = []
    if det["cascaded"]:
        stages = ["VAD stop", "STT final", "LLM first token", "TTS first audio", "network/telephony"]
    elif det["live"]:
        stages = ["VAD/turn end", "model first audio", "network/telephony"]
    m["stages"] = stages
    params = calls(scan, r"^VADParams$")
    for c in params:
        stop = num(c["args"].get("stop_secs"))
        if stop:
            m["vad_stop_secs"] = stop
    if m.get("vad_stop_secs", 0) >= 1.0:
        F.append(finding("latency", "vad-floor", f"Response latency can never be below {m['vad_stop_secs']} s (VAD stop_secs)", "medium",
                         evidence=[ev(loc(params[0]), quote=f"stop_secs={m['vad_stop_secs']}")],
                         impact="Callers on phone lines notice gaps above about 1–1.5 s.", fix="Lower stop_secs or add a turn model."))
    return module_result("latency", F, metrics=m, summary="Static latency budget. Measure real latency with analyze_audio.py on recordings.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scan")
    ap.add_argument("--prompt", help="agent system prompt file (for size checks)")
    ap.add_argument("--out", default="evals")
    args = ap.parse_args()
    with open(args.scan, encoding="utf-8") as f:
        scan = json.load(f)
    prompt_text = Path(args.prompt).read_text(encoding="utf-8") if args.prompt else ""
    det = detect(scan)
    results = [check_vad(scan, det), check_telephony(scan, det), check_live(scan, det, prompt_text),
               check_pipeline(scan, det), check_latency(scan, det, prompt_text)]
    for r in results:
        r["inputs"] = [args.scan] + ([args.prompt] if args.prompt else [])
        write_module(args.out, r)
        sev = {}
        for f_ in r["findings"]:
            sev[f_["severity"]] = sev.get(f_["severity"], 0) + 1
        print(f"  {r['module']:<10} {r['status']:<15} {', '.join(f'{k}:{v}' for k, v in sev.items()) or 'no findings'}")
    print(f"Architecture: {'live/speech-to-speech' if det['live'] else ''}{' + ' if det['live'] and det['cascaded'] else ''}{'cascaded STT-LLM-TTS' if det['cascaded'] else ''}"
          f"{'unknown' if not (det['live'] or det['cascaded']) else ''}; telephony: {', '.join(det['telephony']) or 'none'}")


if __name__ == "__main__":
    main()
