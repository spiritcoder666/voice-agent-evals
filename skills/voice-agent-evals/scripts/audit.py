#!/usr/bin/env python3
"""Run every deterministic check in one go (no API key, no network).

Given whatever you have — a project folder, a prompt, tool definitions, a post-call
schema, call recordings, transcripts — runs the matching checks and writes module
results to <out>/modules/*.static.json / *.measured.json, plus <out>/audit_plan.md
listing what the coding agent still has to judge (intent, conversation, safety, and
a review of every static finding).

Usage:
  audit.py [--project DIR] [--prompt FILE] [--tools FILE] [--post-call FILE]
           [--recordings DIR] [--transcripts DIR] [--languages te,en] [--out evals]
"""
import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from _common import ev, finding, module_result, write_module  # noqa: E402
import lint_prompt  # noqa: E402

LINT_SEV = {"high": "high", "medium": "medium", "low": "low"}


def run(script, *args):
    cmd = [sys.executable, str(HERE / script), *map(str, args)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    if out:
        print("    " + out.replace("\n", "\n    "))
    if p.returncode != 0:
        print(f"    ! {script} exited {p.returncode}")
    return p.returncode == 0


def extract_prompt(scan, out_dir):
    for c in scan.get("prompts", []):
        path = Path(scan["root"]) / c["file"]
        if c["kind"] == "file":
            try:
                return path.relative_to(Path.cwd())
            except ValueError:
                return path
        try:
            src = path.read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(src)):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.lineno == c["line"] and len(node.value) == c["chars"]:
                    dest = Path(out_dir) / "agent_prompt.extracted.md"
                    dest.write_text(node.value, encoding="utf-8")
                    print(f"    extracted prompt from {c['file']}:{c['line']} -> {dest}")
                    return dest
        except Exception:
            continue
    return None


def prompt_module(prompt_path, out_dir):
    text = Path(prompt_path).read_text(encoding="utf-8")
    found, placeholders, words = lint_prompt.lint(text)
    F = [finding("prompt", f["id"], f["message"], LINT_SEV.get(f["severity"], "low"), fix=f["fix"], confidence="medium",
                 evidence=[ev(prompt_path, quote="rule not found (keyword search)")],
                 impact="Phone agents without this rule commonly fail in live calls.") for f in found]
    res = module_result("prompt", F, metrics={"words": words, "placeholders": placeholders}, inputs=[str(prompt_path)],
                        summary=f"{words} words, {len(placeholders)} placeholder(s). Keyword lint only: the prompt module review must confirm each finding.")
    write_module(out_dir, res)
    print(f"  prompt     {len(F)} lint finding(s)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project")
    ap.add_argument("--prompt")
    ap.add_argument("--tools")
    ap.add_argument("--post-call")
    ap.add_argument("--recordings")
    ap.add_argument("--agent-channel", default="auto")
    ap.add_argument("--transcripts")
    ap.add_argument("--languages", default="")
    ap.add_argument("--out", default="evals")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    done, prompt = [], args.prompt
    scan_path = out / "project_scan.json"

    if args.project:
        print("[1] Scanning project")
        run("scan_project.py", args.project, "--out", scan_path)
        scan = json.loads(scan_path.read_text(encoding="utf-8"))
        if not prompt:
            p = extract_prompt(scan, out)
            if p:
                prompt = str(p)
                print(f"    using prompt: {prompt}")
        print("[2] Config rules (vad, telephony, live, pipeline, latency)")
        run("check_config.py", scan_path, *(["--prompt", prompt] if prompt else []), "--out", out)
        done += ["vad", "telephony", "live", "pipeline", "latency"]
    if prompt:
        print("[3] Prompt lint")
        prompt_module(prompt, out)
        done.append("prompt")
        if args.tools or args.project:
            print("[4] Prompt <-> tools <-> post-call")
            extra = []
            if args.tools:
                extra += ["--tools", args.tools]
            if args.project:
                extra += ["--scan", scan_path]
            if args.post_call:
                extra += ["--post-call", args.post_call]
            run("check_tools.py", "--prompt", prompt, *extra, "--out", out)
            done.append("tools")
    if args.recordings:
        print("[5] Recordings")
        run("analyze_audio.py", args.recordings, "--agent-channel", args.agent_channel, "--out", out)
        done.append("recordings")
    if args.transcripts:
        print("[6] Transcript checks")
        langs = ["--languages", args.languages] if args.languages else []
        run("check_transcripts.py", args.transcripts, *langs, "--out", out / "checks.json")
        done.append("conversation (checks only)")

    todo = ["intent (always first)", "prompt (review lint + contradictions)", "conversation (simulate + judge)",
            "safety", "review every static finding in: " + (", ".join(done) or "none")]
    plan = ["# Audit plan", "", "## Done by scripts (deterministic)", ""] + [f"- {d}" for d in done or ["nothing — no inputs given"]] + \
           ["", "## For the coding agent (judgement)", ""] + [f"- {t}" for t in todo] + \
           ["", "Each module writes evals/modules/<module>.json in the finding format, then run build_report.py."]
    (out / "audit_plan.md").write_text("\n".join(plan) + "\n", encoding="utf-8")
    print(f"\nDeterministic checks done: {', '.join(done) or 'none'}. Plan: {out / 'audit_plan.md'}")


if __name__ == "__main__":
    main()
