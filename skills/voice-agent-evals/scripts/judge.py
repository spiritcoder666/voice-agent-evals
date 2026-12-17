#!/usr/bin/env python3
"""LLM-as-judge scoring of transcripts against scenario criteria and the voice rubric.

Uses the same OpenAI-compatible env vars as simulate.py (EVAL_API_KEY, EVAL_API_BASE).
Pass/fail is recomputed from the judge's item-level answers, not taken on trust.

Usage:
  judge.py --scenarios evals/scenarios.json --transcripts evals/transcripts \
      --model gemini-2.5-pro --out evals/judgements.json
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import SKILL_DIR, ChatClient, extract_json, load_scenarios, load_transcripts, transcript_text  # noqa: E402

DIMENSIONS = ["brevity", "one_question", "language", "speakability", "listening",
              "recovery", "grounding", "tools", "closing"]

JUDGE_PROMPT = """You are a strict QA reviewer for phone voice agents. Score one call transcript.

RUBRIC:
{rubric}

SCENARIO:
{scenario}

TRANSCRIPT (T = turn number; caller text is what the agent heard after the phone line/ASR):
{transcript}

Return ONLY a JSON object with these keys:
- "criteria": one entry per success criterion, in order: {{"criterion": str, "result": "pass"|"fail", "evidence": "T<n>: <short exact quote>"}}
- "dimensions": object with integer 1-5 (or "n/a" for tools when there are none) for: {dims}
- "failures": list of {{"tag": <failure taxonomy label>, "turn": int, "quote": str, "fix_hint": str}}
- "summary": one sentence."""


def compute_passed(scenario, result):
    crit = result.get("criteria", [])
    critical = set(scenario.get("critical", []))
    by_name = {c.get("criterion"): c.get("result") for c in crit}
    if any(by_name.get(c) != "pass" for c in critical):
        return False
    if crit and sum(c.get("result") == "pass" for c in crit) / len(crit) < 0.8:
        return False
    return not any(v == 1 for v in result.get("dimensions", {}).values())


def judge_one(client, model, rubric, scenario, meta, events):
    scen = {k: scenario.get(k) for k in ("id", "title", "direction", "language", "persona", "goal",
                                          "hidden_facts", "context", "success_criteria", "critical")}
    prompt = JUDGE_PROMPT.format(rubric=rubric, scenario=json.dumps(scen, ensure_ascii=False, indent=1),
                                 transcript=transcript_text(events), dims=", ".join(DIMENSIONS))
    base = {"scenario_id": meta["scenario_id"], "run": meta.get("run", 1)}
    try:
        msg = client.chat(model, [{"role": "user", "content": prompt}], temperature=0, json_mode=True)
        result = extract_json(msg.get("content") or "")
    except Exception as e:
        return dict(base, error=str(e), passed=False, criteria=[], dimensions={}, failures=[],
                    summary="judge error")
    result.update(base)
    result["passed"] = compute_passed(scenario, result)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenarios", required=True)
    ap.add_argument("--transcripts", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", default="evals/judgements.json")
    ap.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args()

    scenarios = {s["id"]: s for s in load_scenarios(args.scenarios)}
    rubric = (SKILL_DIR / "references" / "rubric.md").read_text(encoding="utf-8")
    rubric = rubric.split("## Output format")[0]  # the judge gets its own output spec
    calls = load_transcripts(args.transcripts)
    missing = sorted({m["scenario_id"] for _, m, _ in calls} - set(scenarios))
    if missing:
        print(f"warning: no scenario for transcripts {missing}; skipped", file=sys.stderr)
    calls = [c for c in calls if c[1]["scenario_id"] in scenarios]

    client = ChatClient()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(pool.map(lambda c: judge_one(client, args.model, rubric, scenarios[c[1]["scenario_id"]],
                                                     c[1], c[2]), calls))
    results.sort(key=lambda r: (r["scenario_id"], r["run"]))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"judge_model": args.model, "results": results}, f, ensure_ascii=False, indent=2)
    passed = sum(r["passed"] for r in results)
    print(f"{passed}/{len(results)} calls passed. Wrote {args.out}")


if __name__ == "__main__":
    main()
