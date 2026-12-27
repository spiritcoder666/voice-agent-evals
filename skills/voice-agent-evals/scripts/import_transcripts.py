#!/usr/bin/env python3
"""Import real call transcripts from voice platforms into the skill's transcript format.

Detects the format of each file and writes one evals-format JSONL per call:
  {"type": "meta", "call_id", "source", "end_reason", "imported": true}
  {"type": "turn", "role": "agent"|"caller", "text", "t", "t_end"}      (t in seconds from call start, when known)
  {"type": "tool_call", "name", "arguments", "t"} / {"type": "tool_result", "name", "result", "t"}

Supported inputs (auto-detected; a file may hold one call or a list of calls):
  vapi       call object or end-of-call-report (artifact.messages / messages, secondsFromStart, endedReason)
  retell     call object (transcript_with_tool_calls or transcript_object with word timings, disconnection_reason)
  twilio     classic Intelligence Sentences response, optionally with transcript participant metadata
  livekit    session history ({"items": [{"type": "message", "role", "content": [...]}, function_call, ...]})
  openai     chat messages ([{"role", "content", "tool_calls"}]): Pipecat context dumps, Vapi messagesOpenAIFormatted
  generic    [{"role"|"speaker", "text"|"content"|"message"}] or {"turns"|"messages"|"transcript": [...]}
  evals      the skill's own JSONL (passed through)
  text       .txt lines like "Agent: ..." / "Caller: ..." (optional "[00:12]" prefix)

With --records-out, platform post-call data (Retell call_analysis, Vapi analysis) is written as
<call_id>.json records for check_postcall.py.

Usage:
  import_transcripts.py exports/ --out evals/real_transcripts [--records-out evals/real_records]
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

CALLER_ROLES = {"caller", "user", "customer", "human", "client", "patient", "parent", "guest"}
AGENT_ROLES = {"agent", "assistant", "bot", "ai", "model"}
SKIP_ROLES = {"system", "developer"}
ID_KEYS = ("call_id", "id", "callId", "call_sid", "CallSid", "session_id")


def norm_role(role):
    r = str(role or "").strip().lower()
    if r in CALLER_ROLES:
        return "caller"
    if r in AGENT_ROLES:
        return "agent"
    return r


def _args(a):
    if isinstance(a, str):
        try:
            return json.loads(a)
        except (json.JSONDecodeError, ValueError):
            return {"raw": a}
    return a if a is not None else {}


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(_text(c) for c in content if c is not None).strip()
    if isinstance(content, dict):
        return content.get("text") or content.get("transcript") or ""
    return ""


def turn(role, text, t=None, t_end=None):
    e = {"type": "turn", "role": role, "text": text.strip()}
    if t is not None:
        e["t"] = round(float(t), 3)
    if t_end is not None:
        e["t_end"] = round(float(t_end), 3)
    return e


def call_id(obj, fallback):
    for k in ID_KEYS:
        if isinstance(obj, dict) and obj.get(k) not in (None, ""):
            return str(obj[k])
    return fallback


# ---------- detectors ----------

def is_vapi(o):
    if not isinstance(o, dict):
        return False
    o = o.get("message", o) if isinstance(o.get("message"), dict) else o
    msgs = (o.get("artifact") or {}).get("messages") or o.get("messages")
    timed = isinstance(msgs, list) and any(isinstance(m, dict) and "secondsFromStart" in m for m in msgs)
    return timed or "endedReason" in o


def is_retell(o):
    return isinstance(o, dict) and ("transcript_object" in o or "transcript_with_tool_calls" in o)


def is_twilio(o):
    if not isinstance(o, dict) or not isinstance(o.get("sentences"), list):
        return False
    if o["sentences"]:
        return any(isinstance(row, dict) and {"media_channel", "sentence_index", "transcript"} <= row.keys()
                   for row in o["sentences"])
    metadata = o.get("transcript")
    return (isinstance(metadata, dict) and
            re.fullmatch(r"GT[0-9a-fA-F]{32}", str(metadata.get("sid", ""))) is not None) or (
            isinstance(o.get("meta"), dict) and o["meta"].get("key") == "sentences")


def is_livekit(o):
    return isinstance(o, dict) and isinstance(o.get("items"), list) and \
        any(isinstance(i, dict) and i.get("type") in ("message", "function_call") for i in o["items"])


def is_openai(o):
    return isinstance(o, list) and o and all(isinstance(m, dict) and "role" in m for m in o) and \
        any("content" in m or "tool_calls" in m for m in o) and not any("text" in m or "speaker" in m for m in o)


# ---------- parsers: return (events_without_meta, end_reason, record_or_None) ----------

def parse_vapi(o):
    if isinstance(o.get("message"), dict):
        o = o["message"]
    msgs = (o.get("artifact") or {}).get("messages") or o.get("messages") or []
    ev = []
    for m in msgs:
        role = str(m.get("role", "")).lower()
        t = m.get("secondsFromStart")
        if role in ("bot", "assistant", "user"):
            dur = m.get("duration")
            t_end = (t + dur / 1000.0) if (t is not None and isinstance(dur, (int, float))) else None
            if m.get("message"):
                ev.append(turn(norm_role(role), m["message"], t, t_end))
        elif role == "tool_calls":
            for c in m.get("toolCalls") or m.get("tool_calls") or []:
                fn = c.get("function") or {}
                ev.append({"type": "tool_call", "name": fn.get("name") or c.get("name"), "arguments": _args(fn.get("arguments")),
                           **({"t": round(t, 3)} if t is not None else {})})
        elif role in ("tool_call_result", "tool_calls_result"):
            ev.append({"type": "tool_result", "name": m.get("name"), "result": m.get("result"),
                       **({"t": round(t, 3)} if t is not None else {})})
    analysis = o.get("analysis") or (o.get("call") or {}).get("analysis")
    record = None
    if isinstance(analysis, dict):
        record = dict(analysis.get("structuredData") or {})
        if analysis.get("summary"):
            record.setdefault("summary", analysis["summary"])
        if analysis.get("successEvaluation") is not None:
            record.setdefault("success_evaluation", analysis["successEvaluation"])
    end = o.get("endedReason") or (o.get("call") or {}).get("endedReason")
    if record is not None and end:
        record.setdefault("ended_reason", end)
    return ev, end, record


def parse_retell(o):
    ev = []
    items = o.get("transcript_with_tool_calls") or o.get("transcript_object") or []
    for it in items:
        role = str(it.get("role", "")).lower()
        words = it.get("words") or []
        t = words[0].get("start") if words else None
        t_end = words[-1].get("end") if words else None
        if role in ("agent", "user"):
            if it.get("content"):
                ev.append(turn(norm_role(role), it["content"], t, t_end))
        elif role == "tool_call_invocation":
            ev.append({"type": "tool_call", "name": it.get("name"), "arguments": _args(it.get("arguments"))})
        elif role == "tool_call_result":
            ev.append({"type": "tool_result", "name": it.get("name"), "result": it.get("content")})
    ca = o.get("call_analysis")
    record = None
    if isinstance(ca, dict) and ca:
        record = dict(ca.get("custom_analysis_data") or {})
        for k in ("call_summary", "user_sentiment", "call_successful", "in_voicemail"):
            if k in ca:
                record.setdefault(k, ca[k])
        if o.get("disconnection_reason"):
            record.setdefault("disconnection_reason", o["disconnection_reason"])
    return ev, o.get("disconnection_reason"), record


def parse_twilio(o):
    # Classic API only; the newer Batch Transcription API has a different schema.
    # https://www.twilio.com/docs/conversation-intelligence-classic/api/transcript-sentence-subresource
    # https://www.twilio.com/docs/conversation-intelligence-classic/api/transcript-resource
    def offset(value):
        if value is None or isinstance(value, bool):
            return None
        try:
            value = float(value)
        except (ValueError, TypeError, OverflowError):
            return None
        return value if math.isfinite(value) and value >= 0 else None

    metadata = o.get("transcript")
    channel = metadata.get("channel") if isinstance(metadata, dict) else None
    participants = channel.get("participants") if isinstance(channel, dict) else None
    roles = {1: "agent", 2: "caller"}
    if participants:
        role_names = {"agent": "agent", "customer": "caller"}
        listed = {p["channel_participant"]: role_names.get(str(p.get("role", "")).strip().lower())
                  for p in participants if isinstance(p, dict) and type(p.get("channel_participant")) is int}
        # A channel missing from participants takes the role nobody listed, else the classic default.
        for ch in (1, 2):
            if ch not in listed:
                left = {"agent", "caller"} - set(listed.values())
                listed[ch] = left.pop() if len(left) == 1 else roles[ch]
        roles = listed
    rows = [row for row in o["sentences"] if isinstance(row, dict)]
    # Twilio documents offsets but not their unit; per #2, assume seconds only.
    # Never guess milliseconds or fabricate timestamps.
    timings = [(offset(row.get("start_time")), offset(row.get("end_time"))) for row in rows]
    drop_timing = any(t is not None and t > 6 * 60 * 60 for pair in timings for t in pair)
    if drop_timing:
        print("  Twilio: offset exceeds six hours; dropping timing for this call", file=sys.stderr)
    ev = []
    for row, (start, end) in sorted(zip(rows, timings),
                                   key=lambda pair: pair[0].get("sentence_index")
                                   if type(pair[0].get("sentence_index")) is int else float("inf")):
        media_channel = row.get("media_channel")
        role = roles.get(media_channel) if type(media_channel) is int else None
        if role is None:
            print("  Twilio: skipping sentence with unknown participant role", file=sys.stderr)
            continue
        txt = row.get("transcript")
        if isinstance(txt, str) and txt.strip():
            ev.append(turn(role, txt, None if drop_timing else start, None if drop_timing else end))
    return ev, None, None


def parse_livekit(o):
    ev = []
    for it in o["items"]:
        typ = it.get("type")
        if typ == "message" and norm_role(it.get("role")) in ("agent", "caller"):
            txt = _text(it.get("content"))
            if txt:
                e = turn(norm_role(it.get("role")), txt)
                if it.get("interrupted"):
                    e["interrupted"] = True
                ev.append(e)
        elif typ == "function_call":
            ev.append({"type": "tool_call", "name": it.get("name"), "arguments": _args(it.get("arguments"))})
        elif typ == "function_call_output":
            ev.append({"type": "tool_result", "name": it.get("name"), "result": it.get("output")})
    return ev, None, None


def parse_openai(msgs):
    ev, names = [], {}
    for m in msgs:
        role = str(m.get("role", "")).lower()
        if role in SKIP_ROLES:
            continue
        if role == "tool":
            ev.append({"type": "tool_result", "name": m.get("name") or names.get(m.get("tool_call_id")), "result": _args(m.get("content"))})
            continue
        txt = _text(m.get("content"))
        if txt and norm_role(role) in ("agent", "caller"):
            ev.append(turn(norm_role(role), txt))
        for c in m.get("tool_calls") or []:
            fn = c.get("function") or {}
            names[c.get("id")] = fn.get("name")
            ev.append({"type": "tool_call", "name": fn.get("name"), "arguments": _args(fn.get("arguments"))})
    return ev, None, None


def parse_generic(items):
    ev = []
    for e in items:
        if not isinstance(e, dict):
            continue
        txt = e.get("text") or e.get("content") or e.get("message") or e.get("transcript") or ""
        role = norm_role(e.get("role") or e.get("speaker") or e.get("author"))
        if role in ("agent", "caller") and isinstance(txt, str) and txt.strip():
            ev.append(turn(role, txt, e.get("start") if e.get("start") is not None else e.get("t"), e.get("end") if e.get("end") is not None else e.get("t_end")))
    return ev, None, None


TIME_PREFIX = re.compile(r"^\s*\[?(\d{1,2}):(\d{2})(?::(\d{2}))?\]?\s*")


def parse_text(text):
    ev = []
    for line in text.splitlines():
        t = None
        m = TIME_PREFIX.match(line)
        if m:
            a, b, c = m.groups()
            t = int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)
            line = line[m.end():]
        m = re.match(r"\s*([A-Za-z][A-Za-z ]{1,20}):\s*(.+)", line)
        if m:
            role = norm_role(m.group(1).strip().split()[-1])
            if role in ("agent", "caller"):
                ev.append(turn(role, m.group(2), t))
    return ev, None, None


def parse_obj(o):
    """Return (source, events, end_reason, record) for one call object."""
    if is_vapi(o):
        return ("vapi",) + parse_vapi(o)
    if is_retell(o):
        return ("retell",) + parse_retell(o)
    if is_twilio(o):
        return ("twilio",) + parse_twilio(o)
    if is_livekit(o):
        return ("livekit",) + parse_livekit(o)
    if is_openai(o):
        return ("openai",) + parse_openai(o)
    if isinstance(o, dict):
        for k in ("turns", "messages", "transcript", "conversation"):
            if isinstance(o.get(k), list):
                inner = o[k]
                return ("openai",) + parse_openai(inner) if is_openai(inner) else ("generic",) + parse_generic(inner)
    if isinstance(o, list):
        return ("generic",) + parse_generic(o)
    return ("unknown", [], None, None)


def parse_file(path):
    """Return list of calls: dicts {call_id, source, events, end_reason, record}."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    calls = []
    if p.suffix == ".txt":
        ev, end, rec = parse_text(text)
        return [{"call_id": p.stem, "source": "text", "events": ev, "end_reason": end, "record": rec}]
    if p.suffix == ".jsonl":
        lines = [json.loads(x) for x in text.splitlines() if x.strip()]
        if lines and all(isinstance(x, dict) and "type" in x for x in lines):  # already evals format
            meta = next((x for x in lines if x["type"] == "meta"), {})
            ev = [x for x in lines if x["type"] != "meta"]
            return [{"call_id": str(meta.get("call_id") or p.stem.split("__run")[0]), "source": "evals", "events": ev,
                     "end_reason": meta.get("end_reason") or meta.get("ended_by"), "record": None}]
        objs = lines
    else:
        data = json.loads(text)
        multi = isinstance(data, list) and data and all(isinstance(x, dict) for x in data) and \
            any(is_vapi(x) or is_retell(x) or is_livekit(x) or is_twilio(x) for x in data)
        objs = data if multi else [data]
        if isinstance(data, dict) and isinstance(data.get("calls"), list):
            objs = data["calls"]
    for i, o in enumerate(objs):
        src, ev, end, rec = parse_obj(o)
        fallback = p.stem if len(objs) == 1 else f"{p.stem}-{i + 1}"
        cid = call_id(o.get("message", o) if isinstance(o, dict) and isinstance(o.get("message"), dict) else o, fallback)
        if isinstance(o, dict) and isinstance(o.get("message"), dict) and isinstance(o["message"].get("call"), dict):
            cid = call_id(o["message"]["call"], cid)
        if src == "twilio":
            metadata = o.get("transcript")
            cid = str(metadata.get("sid") or fallback) if isinstance(metadata, dict) else fallback
        calls.append({"call_id": cid, "source": src, "events": ev, "end_reason": end, "record": rec})
    return calls


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)[:80] or "call"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="files or folders of exported calls")
    ap.add_argument("--out", default="evals/real_transcripts")
    ap.add_argument("--records-out", help="write platform post-call data as <call_id>.json records here")
    args = ap.parse_args()
    files = []
    for i in args.inputs:
        p = Path(i)
        files += sorted(x for x in p.rglob("*") if x.suffix in (".json", ".jsonl", ".txt")) if p.is_dir() else [p]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    n, empty, sources, records = 0, [], {}, 0
    for f in files:
        try:
            calls = parse_file(f)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            print(f"  skip {f}: {e}", file=sys.stderr)
            continue
        for c in calls:
            turns = [e for e in c["events"] if e["type"] == "turn"]
            if not turns:
                empty.append(str(f))
                continue
            meta = {"type": "meta", "call_id": c["call_id"], "scenario_id": safe_name(c["call_id"]), "source": c["source"],
                    "imported": True, "imported_from": str(f)}
            if c["end_reason"]:
                meta["end_reason"] = c["end_reason"]
            dest = out / f"{safe_name(c['call_id'])}.jsonl"
            dest.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in [meta] + c["events"]) + "\n", encoding="utf-8")
            n += 1
            sources[c["source"]] = sources.get(c["source"], 0) + 1
            if args.records_out and c["record"]:
                rd = Path(args.records_out)
                rd.mkdir(parents=True, exist_ok=True)
                rec = json.dumps(dict(c["record"], call_id=c["call_id"]), ensure_ascii=False, indent=2)
                (rd / f"{safe_name(c['call_id'])}.json").write_text(rec, encoding="utf-8")
                records += 1
    print(f"imported {n} call(s) from {len(files)} file(s) "
          f"({', '.join(f'{k}: {v}' for k, v in sorted(sources.items())) or 'none'}) -> {out}")
    if args.records_out:
        print(f"  {records} post-call record(s) -> {args.records_out}")
    if empty:
        print(f"  no turns found in: {', '.join(empty[:5])}{' …' if len(empty) > 5 else ''}", file=sys.stderr)


if __name__ == "__main__":
    main()
