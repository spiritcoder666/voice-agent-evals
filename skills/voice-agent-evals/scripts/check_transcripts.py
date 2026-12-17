#!/usr/bin/env python3
"""Deterministic voice-quality checks on agent turns in JSONL transcripts.

Checks each agent turn for: length, stacked questions, markdown/emoji/URLs, raw digits
and currency symbols, script/language mismatch, and repeated turns (loops). Checks each
call for how it ended. No API calls.

Usage:
  check_transcripts.py evals/transcripts --languages te,en --max-words 35 --out evals/checks.json
"""
import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import load_transcripts  # noqa: E402

# language code -> script name used by script_of()
LANG_SCRIPT = {
    "en": "Latin", "hi": "Devanagari", "mr": "Devanagari", "ne": "Devanagari", "sa": "Devanagari",
    "te": "Telugu", "ta": "Tamil", "kn": "Kannada", "ml": "Malayalam", "bn": "Bengali",
    "as": "Bengali", "gu": "Gujarati", "pa": "Gurmukhi", "or": "Oriya", "ur": "Arabic",
}
SCRIPT_RANGES = [
    (0x0900, 0x097F, "Devanagari"), (0x0980, 0x09FF, "Bengali"), (0x0A00, 0x0A7F, "Gurmukhi"),
    (0x0A80, 0x0AFF, "Gujarati"), (0x0B00, 0x0B7F, "Oriya"), (0x0B80, 0x0BFF, "Tamil"),
    (0x0C00, 0x0C7F, "Telugu"), (0x0C80, 0x0CFF, "Kannada"), (0x0D00, 0x0D7F, "Malayalam"),
    (0x0600, 0x06FF, "Arabic"),
]

MARKDOWN = re.compile(r"\*\*|__|^\s*#{1,6}\s|^\s*[-*•]\s|^\s*\d+[.)]\s|`|\[[^\]]+\]\([^)]+\)", re.MULTILINE)
URL = re.compile(r"https?://|www\.|\b\w+\.(com|in|org|net|io)\b", re.IGNORECASE)
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2705]")
DIGITS = re.compile(r"[0-9\u0966-\u096F\u0C66-\u0C6F\u0BE6-\u0BEF]|₹|%|\bRs\.?\s|\bINR\b")
QUESTION = re.compile(r"[?？]")
MARKERS = re.compile(r"\[(silence|inaudible|hangs up|call connected)\]", re.IGNORECASE)


def script_of(ch):
    cp = ord(ch)
    for lo, hi, name in SCRIPT_RANGES:
        if lo <= cp <= hi:
            return name
    if ch.isalpha() and unicodedata.name(ch, "").startswith("LATIN"):
        return "Latin"
    return None


def dominant_script(text):
    counts = Counter(s for s in map(script_of, MARKERS.sub("", text)) if s)
    return counts.most_common(1)[0][0] if counts else None


def normalize(text):
    return re.sub(r"\W+", " ", text.lower()).strip()


def check_call(meta, events, opts):
    flags = []
    agent_turns = []
    turn_no = 0
    seen = {}
    allowed = opts["allowed_scripts"]
    for e in events:
        if e.get("type") != "turn":
            continue
        turn_no += 1
        if e["role"] != "agent":
            continue
        text = e["text"]
        words = len(text.split())
        agent_turns.append(words)
        q = (text[:80] + "...") if len(text) > 80 else text

        if words > opts["max_words"]:
            flags.append({"tag": "too_long", "turn": turn_no, "detail": f"{words} words", "quote": q})
        if len(QUESTION.findall(text)) > 1:
            flags.append({"tag": "stacked_questions", "turn": turn_no, "quote": q})
        for rx, what in ((MARKDOWN, "markdown"), (URL, "url"), (EMOJI, "emoji")):
            m = rx.search(text)
            if m:
                flags.append({"tag": "unspeakable_output", "turn": turn_no, "detail": what, "quote": m.group(0).strip() or q})
        if not opts["allow_digits"]:
            m = DIGITS.search(text)
            if m:
                start = max(0, m.start() - 15)
                flags.append({"tag": "unspeakable_output", "turn": turn_no, "detail": "digits/symbols",
                              "quote": text[start:m.end() + 20]})
        if allowed:
            script = dominant_script(text)
            if script and script not in allowed:
                flags.append({"tag": "wrong_language", "turn": turn_no,
                              "detail": f"{script} script, expected {'/'.join(sorted(allowed))}", "quote": q})
        key = normalize(text)
        if len(key) > 15 and key in seen:
            flags.append({"tag": "repeated_question", "turn": turn_no,
                          "detail": f"same as turn {seen[key]}", "quote": q})
        seen.setdefault(key, turn_no)

    ended_by = meta.get("ended_by", "unknown")
    if ended_by == "max_turns":
        flags.append({"tag": "never_ended", "turn": turn_no, "detail": "hit max_turns"})
    if ended_by == "error":
        flags.append({"tag": "other", "turn": turn_no, "detail": "simulation error"})
    if not agent_turns:
        flags.append({"tag": "other", "turn": 0, "detail": "agent never spoke"})

    tool_calls = [{"name": e["name"], "arguments": e.get("arguments", {})}
                  for e in events if e.get("type") == "tool_call"]
    notes = [e["text"] for e in events if e.get("type") == "note"]
    return {
        "scenario_id": meta["scenario_id"], "run": meta.get("run", 1), "ended_by": ended_by,
        "turns": turn_no, "agent_turns": len(agent_turns),
        "avg_agent_words": round(sum(agent_turns) / len(agent_turns), 1) if agent_turns else 0,
        "max_agent_words": max(agent_turns, default=0),
        "tool_calls": tool_calls, "flags": flags, "notes": notes,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("transcripts", help="directory of .jsonl transcripts")
    ap.add_argument("--languages", default="", help="allowed language codes, e.g. te,en (empty = skip check)")
    ap.add_argument("--no-romanized", action="store_true",
                    help="treat Latin script as wrong unless 'en' is listed (default: romanized Indic allowed)")
    ap.add_argument("--max-words", type=int, default=35)
    ap.add_argument("--allow-digits", action="store_true", help="don't flag digits/currency symbols")
    ap.add_argument("--out", default="evals/checks.json")
    args = ap.parse_args()

    allowed = set()
    for code in filter(None, (c.strip() for c in args.languages.split(","))):
        if code not in LANG_SCRIPT:
            sys.exit(f"error: unknown language code '{code}'. Known: {', '.join(sorted(LANG_SCRIPT))}")
        allowed.add(LANG_SCRIPT[code])
    if allowed and not args.no_romanized:
        allowed.add("Latin")  # Hinglish/Tenglish are usually romanized

    opts = {"max_words": args.max_words, "allow_digits": args.allow_digits, "allowed_scripts": allowed}
    results = [dict(check_call(meta, events, opts), file=str(p))
               for p, meta, events in load_transcripts(args.transcripts)]
    tags = Counter(f["tag"] for r in results for f in r["flags"])
    summary = {"calls": len(results), "calls_with_flags": sum(1 for r in results if r["flags"]),
               "flag_counts": dict(tags.most_common())}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"settings": {"languages": args.languages, "max_words": args.max_words,
                                "allow_digits": args.allow_digits},
                   "summary": summary, "results": results}, f, ensure_ascii=False, indent=2)

    print(f"{summary['calls']} calls, {summary['calls_with_flags']} with flags")
    for tag, n in tags.most_common():
        print(f"  {tag}: {n}")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
