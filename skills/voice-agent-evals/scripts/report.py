#!/usr/bin/env python3
"""Merge deterministic checks and judge results into a Markdown report.

Usage:
  report.py --checks evals/checks.json --judgements evals/judgements.json --out evals/report.md
  # compare against a previous prompt version:
  report.py ... --baseline-judgements old/judgements.json --baseline-checks old/checks.json
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

DIMENSIONS = ["brevity", "one_question", "language", "speakability", "listening",
              "recovery", "grounding", "tools", "closing"]


def load(path):
    if not path:
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def per_scenario(judgements):
    out = defaultdict(list)
    for r in (judgements or {}).get("results", []):
        out[r["scenario_id"]].append(r)
    return out


def status(runs):
    p = sum(r.get("passed", False) for r in runs)
    if p == len(runs):
        return "PASS"
    return "FAIL" if p == 0 else "FLAKY"


def esc(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def build(checks, judgements, base_checks, base_judgements):
    lines = ["# Voice agent eval report", ""]
    scen = per_scenario(judgements)
    check_results = (checks or {}).get("results", [])

    # Headline
    if scen:
        runs = [r for rs in scen.values() for r in rs]
        passed_calls = sum(r.get("passed", False) for r in runs)
        statuses = Counter(status(rs) for rs in scen.values())
        lines += [f"**{statuses['PASS']}/{len(scen)} scenarios pass** "
                  f"({passed_calls}/{len(runs)} calls; {statuses['FLAKY']} flaky, {statuses['FAIL']} failing)."]
        if judgements.get("judge_model"):
            lines.append(f"Judge: {judgements['judge_model']}.")
    if checks:
        s = checks["summary"]
        lines.append(f"Automatic checks: {s['calls_with_flags']}/{s['calls']} calls had at least one flag.")
    lines.append("")

    # Baseline comparison
    if base_judgements and scen:
        old = per_scenario(base_judgements)
        lines += ["## Compared with baseline", "", "| Scenario | Before | After |", "|---|---|---|"]
        for sid in sorted(set(old) | set(scen)):
            b = status(old[sid]) if sid in old else "—"
            a = status(scen[sid]) if sid in scen else "—"
            mark = " ✅" if (b != "PASS" and a == "PASS") else (" ⚠️" if (b == "PASS" and a != "PASS") else "")
            lines.append(f"| {esc(sid)} | {b} | {a}{mark} |")
        lines.append("")
    if base_checks and checks:
        bc, ac = base_checks["summary"]["flag_counts"], checks["summary"]["flag_counts"]
        lines += ["| Check flag | Before | After |", "|---|---|---|"]
        for tag in sorted(set(bc) | set(ac)):
            lines.append(f"| {tag} | {bc.get(tag, 0)} | {ac.get(tag, 0)} |")
        lines.append("")

    # Top failure patterns
    tags = Counter()
    examples = {}
    for r in check_results:
        for f in r["flags"]:
            tags[f["tag"]] += 1
            examples.setdefault(f["tag"], (r["scenario_id"], f.get("turn"), f.get("quote") or f.get("detail", ""), None))
    for rs in scen.values():
        for r in rs:
            for f in r.get("failures", []):
                tags[f.get("tag", "other")] += 1
                ex = examples.get(f.get("tag"))
                if not ex or ex[3] is None:
                    examples[f.get("tag", "other")] = (r["scenario_id"], f.get("turn"), f.get("quote", ""),
                                                       f.get("fix_hint"))
    if tags:
        lines += ["## Top failure patterns", "", "| Pattern | Count | Example | Suggested fix |", "|---|---|---|---|"]
        for tag, n in tags.most_common(8):
            sid, turn, quote, fix = examples.get(tag, ("", "", "", None))
            lines.append(f"| `{tag}` | {n} | {esc(sid)} T{turn}: “{esc(quote)[:90]}” | {esc(fix or '')} |")
        lines.append("")

    # Dimension averages
    dims = defaultdict(list)
    for rs in scen.values():
        for r in rs:
            for d, v in r.get("dimensions", {}).items():
                if isinstance(v, (int, float)):
                    dims[d].append(v)
    if dims:
        lines += ["## Voice quality (1–5, mean over calls)", "", "| Dimension | Score |", "|---|---|"]
        for d in DIMENSIONS:
            if dims.get(d):
                v = sum(dims[d]) / len(dims[d])
                lines.append(f"| {d} | {v:.1f}{' ⚠️' if v < 3.5 else ''} |")
        lines.append("")

    # Per scenario
    if scen:
        lines += ["## Scenarios", "", "| Scenario | Result | Failed criteria | Summary |", "|---|---|---|---|"]
        for sid in sorted(scen):
            rs = scen[sid]
            failed = sorted({c["criterion"] for r in rs for c in r.get("criteria", []) if c.get("result") != "pass"})
            summ = next((r.get("summary") for r in rs if not r.get("passed")), rs[0].get("summary", ""))
            lines.append(f"| {esc(sid)} | {status(rs)} ({sum(r.get('passed', False) for r in rs)}/{len(rs)}) | "
                         f"{esc('; '.join(failed)) or '—'} | {esc(summ or '')} |")
        lines.append("")

    # Call stats
    if check_results:
        lines += ["## Call stats", "", "| Call | Turns | Avg agent words | Max | Ended by | Tools |",
                  "|---|---|---|---|---|---|"]
        for r in sorted(check_results, key=lambda x: (x["scenario_id"], x["run"])):
            tools = ", ".join(t["name"] for t in r["tool_calls"]) or "—"
            lines.append(f"| {esc(r['scenario_id'])} #{r['run']} | {r['turns']} | {r['avg_agent_words']} | "
                         f"{r['max_agent_words']} | {r['ended_by']} | {esc(tools)} |")
        lines.append("")

    notes = sorted({n for r in check_results for n in r.get("notes", []) if not n.startswith("error")})
    if notes:
        lines += ["## Prompt gaps noted during simulation", ""] + [f"- {n}" for n in notes] + [""]

    errors = [r for rs in scen.values() for r in rs if r.get("error")]
    errors += [r for r in check_results if r["ended_by"] == "error"]
    if errors:
        lines += ["## Errors", "", f"{len(errors)} calls or judgements errored; re-run them before trusting the numbers.", ""]

    lines += ["---", "Text simulation; does not measure ASR, VAD, latency or barge-in timing."]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checks")
    ap.add_argument("--judgements")
    ap.add_argument("--baseline-checks")
    ap.add_argument("--baseline-judgements")
    ap.add_argument("--out", default="evals/report.md")
    args = ap.parse_args()
    if not (args.checks or args.judgements):
        ap.error("give --checks and/or --judgements")
    md = build(load(args.checks), load(args.judgements), load(args.baseline_checks), load(args.baseline_judgements))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(md, encoding="utf-8")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
