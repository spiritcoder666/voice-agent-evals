#!/usr/bin/env python3
"""Scan a voice agent codebase and extract its configuration. No imports, no execution.

Reads Python with the ast module and other files as text. Finds frameworks (Pipecat,
LiveKit Agents, Vapi/Retell configs), telephony providers, VAD and turn settings,
transports and sample rates, STT/LLM/TTS/live services and model names, tool
definitions, end-call handlers and prompt files. Secrets are never read: .env files,
keys and credentials are skipped, and only the NAMES of keys in .env.example are kept.

Usage: scan_project.py PROJECT_DIR [--out evals/project_scan.json]
"""
import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "env", "__pycache__", "dist", "build",
             ".mypy_cache", ".pytest_cache", "site-packages", ".tox", ".idea", ".vscode", "evals"}
SECRET_FILE = re.compile(r"(^\.env($|\.(?!example|sample|template))|\.pem$|\.key$|\.p12$|credential|secret|service[-_]account.*\.json$)", re.I)
MAX_BYTES = 1_000_000

INTERESTING_CALL = re.compile(
    r"(VAD|Vad|Turn|Serializer|Transport|Params|Service|Idle|Frame$|Schema|Context|Gemini|Realtime|"
    r"Plivo|Twilio|Exotel|Telnyx|Vonage|Vobiz|Bandwidth|Daily|LiveKit|register_function|Pipeline|"
    r"Aggregator|Processor|Resampler|Filter|Krisp|Noise|Interruption|Strateg|InputParams|AgentSession|"
    r"silero|Silero|Agent$|Plugin|STT|TTS|LLM)")
MODEL_STRING = re.compile(
    r"^(gemini[-\w.]*|gpt-[\w.-]*|o\d[-\w]*|claude-[\w.-]+|nova-[\w.-]+|whisper[-\w]*|"
    r"eleven_[\w]+|sonic[-\w]*|aura[-\w]*|saarika[-\w]*|saaras[-\w]*|bulbul[-\w]*|"
    r"chirp[-\w]*|llama[-\w.]*|mixtral[-\w.]*|deepgram[-\w.]*)$", re.I)
TELEPHONY = {"plivo": r"plivo", "twilio": r"twilio", "exotel": r"exotel", "telnyx": r"telnyx",
             "vonage": r"vonage|nexmo", "vobiz": r"vobiz", "bandwidth": r"bandwidth",
             "livekit-sip": r"livekit.*sip|sip.*livekit", "knowlarity": r"knowlarity",
             "ozonetel": r"ozonetel"}
FRAMEWORKS = {"pipecat": r"\bpipecat\b", "livekit-agents": r"livekit[._-]agents|from livekit import agents",
              "vapi": r"\bvapi\b", "retell": r"\bretell\b", "bolna": r"\bbolna\b", "vocode": r"\bvocode\b"}
PROMPT_HINT = re.compile(r"(you are|your (goal|objective|role)|persona|conversational rules|"
                         r"end_call|edge cases|\{agent_name\}|\{\{agent_name\}\})", re.I)


def literal(node, src):
    try:
        return ast.literal_eval(node)
    except Exception:
        seg = ast.get_source_segment(src, node) or ""
        return {"expr": seg[:200]}


def call_name(node):
    f = node.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return None


def scan_python(path, rel, src, out):
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        out["errors"].append({"file": rel, "error": f"syntax error line {e.lineno}"})
        return
    func_defs = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            func_defs[node.name] = node
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = call_name(node)
            if not name or not INTERESTING_CALL.search(name):
                continue
            entry = {"name": name, "file": rel, "line": node.lineno,
                     "args": {kw.arg: literal(kw.value, src) for kw in node.keywords if kw.arg},
                     "positional": [literal(a, src) for a in node.args[:4]]}
            out["calls"].append(entry)
            # register_function("end_call", handler)
            if name == "register_function" and node.args:
                fname = literal(node.args[0], src)
                handler = node.args[1] if len(node.args) > 1 else None
                hname = handler.id if isinstance(handler, ast.Name) else (
                    handler.attr if isinstance(handler, ast.Attribute) else None)
                body = ""
                if hname in func_defs:
                    body = ast.get_source_segment(src, func_defs[hname]) or ""
                out["handlers"].append({"tool": fname if isinstance(fname, str) else str(fname),
                                        "handler": hname, "file": rel, "line": node.lineno,
                                        "body": body[:4000]})
            # FunctionSchema(name=..., properties=..., required=...)
            if name == "FunctionSchema":
                a = entry["args"]
                out["tools"].append({"name": a.get("name"), "description": a.get("description"),
                                     "properties": a.get("properties"), "required": a.get("required"),
                                     "file": rel, "line": node.lineno, "format": "pipecat"})
        elif isinstance(node, ast.Dict):
            try:
                d = ast.literal_eval(node)
            except Exception:
                continue
            fn = d.get("function") if isinstance(d.get("function"), dict) else d
            if isinstance(fn, dict) and isinstance(fn.get("name"), str) and "parameters" in fn:
                out["tools"].append({"name": fn["name"], "description": fn.get("description"),
                                     "properties": (fn.get("parameters") or {}).get("properties"),
                                     "required": (fn.get("parameters") or {}).get("required"),
                                     "file": rel, "line": node.lineno, "format": "openai"})
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            v = node.value
            if MODEL_STRING.match(v.strip()):
                out["model_strings"].append({"value": v.strip(), "file": rel, "line": node.lineno})
            elif len(v) > 400 and PROMPT_HINT.search(v):
                out["prompts"].append({"file": rel, "line": node.lineno, "chars": len(v),
                                       "kind": "python-string", "preview": v[:160]})
    # end-call style functions defined but maybe registered differently
    for fname, fnode in func_defs.items():
        if re.search(r"end_?call|hang_?up|terminate", fname, re.I) and not any(
                h["handler"] == fname for h in out["handlers"]):
            out["handlers"].append({"tool": None, "handler": fname, "file": rel, "line": fnode.lineno,
                                    "body": (ast.get_source_segment(src, fnode) or "")[:4000]})


def scan_text(path, rel, text, out):
    low = text.lower()
    if path.suffix in (".md", ".txt", ".prompt", ".j2", ".jinja") and len(text) > 400 and PROMPT_HINT.search(text):
        out["prompts"].append({"file": rel, "line": 1, "chars": len(text), "kind": "file", "preview": text[:160]})
    if path.suffix == ".json":
        try:
            data = json.loads(text)
        except Exception:
            data = None
        if isinstance(data, dict):
            tools = data.get("tools") if isinstance(data.get("tools"), list) else None
            if tools:
                for t in tools:
                    fn = t.get("function", t) if isinstance(t, dict) else {}
                    if isinstance(fn, dict) and fn.get("name"):
                        out["tools"].append({"name": fn["name"], "description": fn.get("description"),
                                             "properties": (fn.get("parameters") or {}).get("properties"),
                                             "required": (fn.get("parameters") or {}).get("required"),
                                             "file": rel, "line": 1, "format": "json"})
            for k in ("transcriber", "voice", "model", "endpointing", "voicemailDetection",
                      "silenceTimeoutSeconds", "maxDurationSeconds", "backgroundSound", "responsiveness",
                      "interruption_sensitivity", "end_call_after_silence_ms"):
                if k in data:
                    out["configs"].append({"file": rel, "key": k, "value": data[k]})
    if re.search(r"(^|/)\.env\.(example|sample|template)$", rel):
        for line in text.splitlines():
            m = re.match(r"\s*([A-Z][A-Z0-9_]+)\s*=", line)
            if m:
                out["env_keys"].append(m.group(1))
    if path.name in ("requirements.txt", "pyproject.toml", "package.json", "Pipfile", "uv.lock") or path.name.startswith("requirements"):
        for m in re.finditer(r"(pipecat-ai(?:\[[^\]]*\])?\s*[=<>~!]*\s*[\w.]*|livekit-agents[^\s\"',]*|livekit-plugins-[\w-]+|@vapi-ai/[\w-]+|retell[\w-]*|plivo[^\s\"',]*|twilio[^\s\"',]*)", text):
            out["deps"].append({"file": rel, "spec": m.group(1).strip()})
    for k, rx in FRAMEWORKS.items():
        if re.search(rx, low):
            out["_fw"].setdefault(k, rel)
    for k, rx in TELEPHONY.items():
        if re.search(rx, low):
            out["_tel"].setdefault(k, rel)
    for m in re.finditer(r"machine_detection|machinedetection|answering_machine|\bamd\b", low):
        out["signals"].setdefault("voicemail_detection", rel)
    for m in re.finditer(r"record(ing)?_?(call|enabled)?\s*[=:]\s*(true|\"true\")|start_recording|recordings?\.create", low):
        out["signals"].setdefault("call_recording", rel)
    if re.search(r"bot_?stopped_?speaking|botstoppedspeakingframe", low):
        out["signals"].setdefault("waits_for_bot_stopped_speaking", rel)
    if re.search(r"user_?idle|useridleprocessor|idle_timeout|silence_?timeout", low):
        out["signals"].setdefault("idle_handling", rel)
    if re.search(r"dtmf", low):
        out["signals"].setdefault("dtmf", rel)
    if re.search(r"input_audio_transcription|output_audio_transcription|transcribe_user_audio|transcript", low):
        out["signals"].setdefault("transcription", rel)
    if re.search(r"smart_?turn|turn_analyzer|turnanalyzer|turn_detection|end_of_turn|eou", low):
        out["signals"].setdefault("turn_detection", rel)


def scan(root):
    root = Path(root).resolve()
    out = {"root": str(root), "frameworks": [], "telephony": [], "calls": [], "handlers": [], "tools": [],
           "prompts": [], "model_strings": [], "configs": [], "deps": [], "env_keys": [], "signals": {},
           "files_scanned": 0, "skipped_secret_files": [], "errors": [], "_fw": {}, "_tel": {}}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".venv")]
        for fn in filenames:
            path = Path(dirpath) / fn
            rel = str(path.relative_to(root))
            if SECRET_FILE.search(fn):
                out["skipped_secret_files"].append(rel)
                continue
            if path.suffix not in (".py", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".js", ".ts",
                                   ".prompt", ".j2", ".jinja", ".cfg", ".ini", ".xml", ".lock") and \
                    not fn.startswith(("requirements", ".env.")):
                continue
            try:
                if path.stat().st_size > MAX_BYTES:
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            out["files_scanned"] += 1
            if path.suffix == ".py":
                scan_python(path, rel, text, out)
            scan_text(path, rel, text, out)
    out["frameworks"] = [{"name": k, "first_seen": v} for k, v in out.pop("_fw").items()]
    out["telephony"] = [{"name": k, "first_seen": v} for k, v in out.pop("_tel").items()]
    # dedupe tools by name, prefer pipecat/openai over json duplicates
    seen, tools = set(), []
    for t in out["tools"]:
        if t["name"] and t["name"] not in seen:
            seen.add(t["name"])
            tools.append(t)
    out["tools"] = tools
    out["prompts"].sort(key=lambda p: -p["chars"])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--out", default="evals/project_scan.json")
    args = ap.parse_args()
    if not Path(args.project).is_dir():
        sys.exit(f"error: {args.project} is not a directory")
    res = scan(args.project)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2, default=str)
    names = sorted({c["name"] for c in res["calls"]})
    print(f"Scanned {res['files_scanned']} files in {res['root']}")
    print("  frameworks:", ", ".join(f["name"] for f in res["frameworks"]) or "none found")
    print("  telephony :", ", ".join(t["name"] for t in res["telephony"]) or "none found")
    print("  tools     :", ", ".join(t["name"] for t in res["tools"]) or "none found")
    print("  prompts   :", ", ".join(f"{p['file']}:{p['line']}" for p in res["prompts"][:5]) or "none found")
    print("  key calls :", ", ".join(n for n in names if re.search(r"VAD|Serializer|Live|Realtime|STT|TTS|Idle|Turn", n))[:300] or "none")
    if res["skipped_secret_files"]:
        print(f"  skipped {len(res['skipped_secret_files'])} secret file(s) without reading them")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
