"""Shared helpers for voice-agent-evals scripts. Standard library only."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent


def die(msg, code=2):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_scenarios(path):
    data = load_json(path)
    scenarios = data["scenarios"] if isinstance(data, dict) else data
    ids = set()
    for s in scenarios:
        for key in ("id", "persona", "goal", "success_criteria"):
            if key not in s:
                die(f"scenario {s.get('id', '?')} is missing '{key}'")
        if s["id"] in ids:
            die(f"duplicate scenario id {s['id']}")
        ids.add(s["id"])
    return scenarios


def load_tools(path):
    if not path:
        return []
    data = load_json(path)
    tools = data["tools"] if isinstance(data, dict) and "tools" in data else data
    out = []
    for t in tools:
        if "function" not in t:  # allow bare {"name", "description", "parameters"}
            t = {"type": "function", "function": t}
        out.append(t)
    return out


def read_jsonl(path):
    events = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as e:
                die(f"{path}:{n}: invalid JSON ({e})")
    return events


def write_jsonl(path, events):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def load_transcripts(directory):
    """Return list of (path, meta, events) for every *.jsonl in directory."""
    paths = sorted(Path(directory).glob("*.jsonl"))
    if not paths:
        die(f"no .jsonl transcripts in {directory}")
    out = []
    for p in paths:
        events = read_jsonl(p)
        meta = next((e for e in events if e.get("type") == "meta"), {})
        if "scenario_id" not in meta:
            stem = p.stem
            meta = dict(meta, scenario_id=stem.split("__run")[0],
                        run=int(stem.split("__run")[1]) if "__run" in stem else 1)
        out.append((p, meta, events))
    return out


def transcript_text(events):
    """Human-readable numbered transcript used by judges."""
    lines, n = [], 0
    for e in events:
        t = e.get("type")
        if t == "turn":
            n += 1
            lines.append(f"T{n} {e['role'].upper()}: {e['text']}")
        elif t == "tool_call":
            lines.append(f"   [tool call] {e['name']}({json.dumps(e.get('arguments', {}), ensure_ascii=False)})")
        elif t == "tool_result":
            lines.append(f"   [tool result] {e['name']} -> {json.dumps(e.get('result'), ensure_ascii=False)}")
        elif t == "meta" and e.get("ended_by"):
            pass
    ended = next((e.get("ended_by") for e in events if e.get("type") == "meta"), None)
    if ended:
        lines.append(f"[call ended by: {ended}]")
    return "\n".join(lines)


def render_prompt(prompt, context):
    """Fill {{key}} and Python-format {key} placeholders and append a call-context block.

    Single-brace {key} is only replaced when key is in context, so JSON examples and
    other braces in the prompt are left alone.
    """
    context = context or {}

    def sub(m):
        key = m.group(1)
        return str(context[key]) if key in context else m.group(0)

    filled = re.sub(r"\{\{\s*([\w.]+)\s*\}\}", sub, prompt)
    filled = re.sub(r"(?<!\{)\{([A-Za-z_]\w*)\}(?!\})", sub, filled)
    if context:
        block = "\n".join(f"- {k}: {v}" for k, v in context.items())
        filled += f"\n\nCall context:\n{block}\n"
    return filled


class ChatClient:
    """Minimal OpenAI-compatible /chat/completions client."""

    def __init__(self, base=None, key=None, timeout=120, retries=4):
        self.base = (base or os.environ.get("EVAL_API_BASE") or "https://api.openai.com/v1").rstrip("/")
        self.key = key or os.environ.get("EVAL_API_KEY") or os.environ.get("OPENAI_API_KEY")
        if not self.key:
            die("set EVAL_API_KEY (and EVAL_API_BASE for non-OpenAI providers)")
        self.timeout = timeout
        self.retries = retries

    def chat(self, model, messages, tools=None, temperature=0.7, json_mode=False):
        body = {"model": model, "messages": messages, "temperature": temperature}
        if tools:
            body["tools"] = tools
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = json.dumps(body).encode()
        delay = 2.0
        for attempt in range(self.retries + 1):
            req = urllib.request.Request(
                self.base + "/chat/completions", data=data, method="POST",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read().decode())["choices"][0]["message"]
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")[:500]
                if e.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    time.sleep(delay)
                    delay *= 2
                    continue
                if e.code == 400 and json_mode:
                    # provider may not support response_format; retry without it
                    body.pop("response_format", None)
                    data = json.dumps(body).encode()
                    json_mode = False
                    continue
                raise RuntimeError(f"HTTP {e.code} from {self.base}: {detail}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < self.retries:
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise RuntimeError(f"cannot reach {self.base}: {e}") from None


def extract_json(text):
    """Parse a JSON object from model output that may be fenced or wrapped in prose."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise


# ---------------------------------------------------------------- findings / modules
SEVERITIES = ["critical", "high", "medium", "low", "info"]
SEVERITY_PENALTY = {"critical": 40, "high": 20, "medium": 8, "low": 3, "info": 0}
MODULES = ["intent", "prompt", "conversation", "tools", "pipeline", "live", "vad",
           "telephony", "recordings", "safety", "latency"]


def finding(module, fid, title, severity, *, evidence=None, impact="", fix="",
            confidence="high", origin="static"):
    """One finding. evidence: list of {source, location, quote}."""
    assert severity in SEVERITIES, severity
    return {"id": f"{module}.{fid}", "module": module, "title": title, "severity": severity,
            "confidence": confidence, "origin": origin, "evidence": evidence or [],
            "impact": impact, "fix": fix}


def ev(source, location="", quote=""):
    return {"source": str(source), "location": str(location), "quote": str(quote)[:300]}


def module_result(module, findings, *, status="evaluated", summary="", metrics=None,
                  inputs=None, origin="static"):
    return {"module": module, "status": status, "origin": origin, "summary": summary,
            "findings": findings, "metrics": metrics or {}, "inputs": inputs or []}


def score_findings(findings):
    return max(0, 100 - sum(SEVERITY_PENALTY[f["severity"]] for f in findings))


def write_module(out_dir, result, suffix="static"):
    out = Path(out_dir) / "modules"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{result['module']}.{suffix}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return path


def estimate_tokens(text):
    """Rough token estimate: Latin ~4 chars/token, Indic scripts ~2 chars/token."""
    indic = sum(1 for ch in text if 0x0900 <= ord(ch) <= 0x0DFF)
    return round((len(text) - indic) / 4 + indic / 2)
