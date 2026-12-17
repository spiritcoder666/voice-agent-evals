#!/usr/bin/env python3
"""End-to-end tests for the skill's scripts against a fake OpenAI-compatible server.

Run: python3 tests/test_scripts.py   (no network, no API key, no dependencies)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "voice-agent-evals"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"


def tool_call(name, args, cid):
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class FakeLLM(BaseHTTPRequestHandler):
    """Plays agent, caller or judge depending on the request."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        msgs = body["messages"]
        first = msgs[0]["content"] or ""
        if self.headers.get("Authorization") != "Bearer test-key":
            return self._send(401, {"error": "bad key"})
        if "strict QA reviewer" in first:
            msg = {"role": "assistant", "content": "```json\n" + json.dumps({
                "criteria": [{"criterion": "Agent calls record_promise with a date", "result": "pass", "evidence": "T3"},
                             {"criterion": "Agent speaks Telugu throughout", "result": "fail", "evidence": "T1: English"}],
                "dimensions": {"brevity": 2, "one_question": 3, "language": 2, "speakability": 1, "listening": 4,
                               "recovery": 4, "grounding": 5, "tools": 5, "closing": 4},
                "failures": [{"tag": "unspeakable_output", "turn": 1, "quote": "₹12,500",
                              "fix_hint": "Say amounts in words."}],
                "summary": "Recorded the promise but read digits aloud."}) + "\n```"}
        elif "role-playing a person" in first:
            n = sum(m["role"] == "assistant" for m in msgs)
            msg = {"role": "assistant", "content": ["avunu, nenu Ramesh", "Saturday kadatanu", "sare, thanks [hangs up]"][min(n, 2)]}
        else:  # agent
            assert body.get("tools"), "agent request should carry tools"
            last = msgs[-1]
            n_agent = sum(m["role"] == "assistant" for m in msgs)
            if last["role"] == "tool":
                msg = ({"role": "assistant", "content": None, "tool_calls": [tool_call("end_call", {}, "c2")]}
                       if "call_ended" not in last["content"] and n_agent >= 4 else
                       {"role": "assistant", "content": "సరే, శనివారం నోట్ చేసుకున్నాను. ధన్యవాదాలు!",
                        "tool_calls": [tool_call("end_call", {"reason": "done"}, "c3")]})
            elif n_agent == 0:
                msg = {"role": "assistant", "content": "**Hello!** Am I speaking with Ramesh? Is this a good time?"}
            elif n_agent == 1:
                msg = {"role": "assistant", "content": "Kiran fee ₹12,500 is due on 20 December. When will you pay?"}
            else:
                msg = {"role": "assistant", "content": None,
                       "tool_calls": [tool_call("record_promise", {"promised_date": "2026-12-19"}, "c1")]}
        self._send(200, {"choices": [{"message": msg}]})

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def run(*args, env=None, check=True):
    p = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True,
                       env=dict(os.environ, **(env or {})))
    if check and p.returncode != 0:
        raise AssertionError(f"{args[0]} failed:\nSTDOUT:{p.stdout}\nSTDERR:{p.stderr}")
    return p


class TestSkill(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeLLM)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.env = {"EVAL_API_BASE": f"http://127.0.0.1:{cls.server.server_port}/v1", "EVAL_API_KEY": "test-key"}
        cls.tmp = Path(tempfile.mkdtemp())

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_skill_md_spec(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
        self.assertTrue(m, "frontmatter missing")
        fm = m.group(1)
        name = re.search(r"^name:\s*(.+)$", fm, re.M).group(1).strip()
        desc = re.search(r"^description:\s*(.+)$", fm, re.M).group(1).strip()
        self.assertEqual(name, SKILL.name)
        self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(name), 64)
        self.assertLessEqual(len(desc), 1024)
        self.assertLess(len(text.splitlines()), 500, "keep SKILL.md under 500 lines")
        for ref in re.findall(r"`((?:references|scripts|assets)/[\w./-]+)`", text):
            self.assertTrue((SKILL / ref).exists(), f"SKILL.md references missing file {ref}")

    def test_manifests_parse(self):
        for f in (ROOT / ".claude-plugin").glob("*.json"):
            json.loads(f.read_text())
        json.loads((ASSETS / "example-scenarios.json").read_text())

    def test_lint(self):
        out = json.loads(run(SCRIPTS / "lint_prompt.py", ASSETS / "example-agent-prompt.md", "--json").stdout)
        ids = {f["id"] for f in out["findings"]}
        self.assertIn("silence", ids)          # example prompt deliberately has no silence rule
        self.assertIn("speak_numbers", ids)    # nor a number-speaking rule
        self.assertNotIn("turn_length", ids)
        self.assertIn("parent_name", out["placeholders"])
        bad = self.tmp / "bad.md"
        bad.write_text("You are a helpful assistant.")
        self.assertEqual(run(SCRIPTS / "lint_prompt.py", bad, "--strict", check=False).returncode, 1)

    def test_dry_run(self):
        out = run(SCRIPTS / "simulate.py", "--prompt", ASSETS / "example-agent-prompt.md",
                  "--tools", ASSETS / "example-tools.json", "--scenarios", ASSETS / "example-scenarios.json",
                  "--agent-model", "x", "--caller-model", "x", "--dry-run").stdout
        self.assertIn("Sunrise Public School", out)
        self.assertNotIn("{{school_name}}", out)

    def test_end_to_end(self):
        tdir, ev = self.tmp / "transcripts", self.tmp / "evals"
        run(SCRIPTS / "simulate.py", "--prompt", ASSETS / "example-agent-prompt.md",
            "--tools", ASSETS / "example-tools.json", "--scenarios", ASSETS / "example-scenarios.json",
            "--only", "happy-path-telugu", "--runs", "2", "--asr-noise", "0.2",
            "--agent-model", "fake", "--caller-model", "fake", "--out", tdir, env=self.env)
        files = sorted(p.name for p in tdir.glob("*.jsonl"))
        self.assertEqual(files, ["happy-path-telugu.jsonl", "happy-path-telugu__run2.jsonl"])
        events = [json.loads(l) for l in (tdir / "happy-path-telugu.jsonl").read_text().splitlines()]
        self.assertEqual(events[0]["ended_by"], "agent")
        names = [e["name"] for e in events if e["type"] == "tool_call"]
        self.assertEqual(names, ["record_promise", "end_call"])
        last_turn = [e for e in events if e["type"] == "turn"][-1]
        self.assertEqual(last_turn["role"], "agent")
        self.assertIn("శనివారం", last_turn["text"])

        run(SCRIPTS / "check_transcripts.py", tdir, "--languages", "te", "--no-romanized",
            "--max-words", "8", "--out", ev / "checks.json")
        checks = json.loads((ev / "checks.json").read_text())
        tags = checks["summary"]["flag_counts"]
        for t in ("unspeakable_output", "stacked_questions", "wrong_language", "too_long"):
            self.assertIn(t, tags)
        r0 = checks["results"][0]
        self.assertEqual([t["name"] for t in r0["tool_calls"]], ["record_promise", "end_call"])

        run(SCRIPTS / "judge.py", "--scenarios", ASSETS / "example-scenarios.json", "--transcripts", tdir,
            "--model", "fake", "--out", ev / "judgements.json", env=self.env)
        j = json.loads((ev / "judgements.json").read_text())
        self.assertEqual(len(j["results"]), 2)
        self.assertFalse(j["results"][0]["passed"])  # speakability scored 1

        run(SCRIPTS / "report.py", "--checks", ev / "checks.json", "--judgements", ev / "judgements.json",
            "--baseline-judgements", ev / "judgements.json", "--out", ev / "report.md")
        md = (ev / "report.md").read_text()
        self.assertIn("0/1 scenarios pass", md)
        self.assertIn("unspeakable_output", md)
        self.assertIn("Compared with baseline", md)

    def test_check_handwritten_transcript(self):
        """In-harness mode: transcripts written by the coding agent must score too."""
        d = self.tmp / "hand"
        d.mkdir()
        (d / "silent-pickup.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in [
            {"type": "meta", "scenario_id": "silent-pickup", "run": 1, "mode": "in-harness", "ended_by": "max_turns"},
            {"type": "turn", "role": "agent", "text": "నమస్తే, నేను Sunrise Public School నుండి మాట్లాడుతున్నాను."},
            {"type": "turn", "role": "caller", "text": "[silence]"},
            {"type": "turn", "role": "agent", "text": "నమస్తే, నేను Sunrise Public School నుండి మాట్లాడుతున్నాను."},
            {"type": "note", "text": "prompt silent on silence handling"},
        ]) + "\n")
        run(SCRIPTS / "check_transcripts.py", d, "--languages", "te,en", "--out", d / "c.json")
        c = json.loads((d / "c.json").read_text())
        tags = {f["tag"] for f in c["results"][0]["flags"]}
        self.assertEqual(tags, {"repeated_question", "never_ended"})
        run(SCRIPTS / "report.py", "--checks", d / "c.json", "--out", d / "r.md")
        self.assertIn("prompt silent on silence handling", (d / "r.md").read_text())

    def test_missing_key(self):
        p = run(SCRIPTS / "simulate.py", "--prompt", ASSETS / "example-agent-prompt.md",
                "--scenarios", ASSETS / "example-scenarios.json", "--agent-model", "x", "--caller-model", "x",
                env={"EVAL_API_KEY": "", "OPENAI_API_KEY": ""}, check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("EVAL_API_KEY", p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
