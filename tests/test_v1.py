#!/usr/bin/env python3
"""Tests for the full-audit scripts: scan, config rules, tool cross-checks, audio, audit, report.

Run: python3 -m unittest discover -s tests   (no network, no API key, no dependencies)
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "voice-agent-evals"
S = SKILL / "scripts"
FX = ROOT / "tests" / "fixtures" / "pipecat_plivo_bot"
sys.path.insert(0, str(S))
sys.path.insert(0, str(ROOT / "tests"))
import audio_fixtures  # noqa: E402


def run(*args, check=True):
    p = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    if check and p.returncode:
        raise AssertionError(f"{args[0]} failed:\n{p.stdout}\n{p.stderr}")
    return p


def ids(path):
    return {f["id"] for f in json.loads(Path(path).read_text())["findings"]}


class TestAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.rec = audio_fixtures.write_fixtures(cls.tmp / "rec")
        (cls.tmp / "pair").mkdir()
        for n in ("agent_only.wav", "caller_only.wav"):
            shutil.move(str(cls.rec / n), str(cls.tmp / "pair" / n))
        cls.ev = cls.tmp / "evals"
        cls.fx = cls.tmp / "bot"
        shutil.copytree(FX, cls.fx)
        # fake secrets the scanner must skip without reading (not committed: .env is gitignored)
        (cls.fx / ".env").write_text("PLIVO_AUTH_TOKEN=supersecret-do-not-read\nGOOGLE_API_KEY=AIza-fake-secret\n")
        run(S / "audit.py", "--project", cls.fx, "--post-call", cls.fx / "post_call_schema.json",
            "--recordings", cls.rec, "--out", cls.ev)

    def test_scan_skips_secrets(self):
        scan = (self.ev / "project_scan.json").read_text()
        self.assertNotIn("supersecret", scan)
        self.assertNotIn("AIza-fake", scan)
        data = json.loads(scan)
        self.assertIn(".env", data["skipped_secret_files"])
        self.assertIn("PLIVO_AUTH_TOKEN", data["env_keys"])
        self.assertEqual([f["name"] for f in data["frameworks"]], ["pipecat"])
        self.assertIn("plivo", [t["name"] for t in data["telephony"]])
        self.assertEqual([t["name"] for t in data["tools"]], ["end_call"])

    def test_vad_rules(self):
        got = ids(self.ev / "modules" / "vad.static.json")
        self.assertTrue({"vad.stop-secs-short", "vad.start-secs-long", "vad.confidence-high", "vad.min-volume-high"} <= got, got)

    def test_telephony_rules(self):
        got = ids(self.ev / "modules" / "telephony.static.json")
        self.assertTrue({"telephony.no-hangup", "telephony.farewell-cut", "telephony.no-idle", "telephony.no-amd"} <= got, got)

    def test_live_and_pipeline(self):
        live = json.loads((self.ev / "modules" / "live.static.json").read_text())
        self.assertEqual(live["status"], "evaluated")
        self.assertIn("live.no-transcripts", {f["id"] for f in live["findings"]})
        pipe = json.loads((self.ev / "modules" / "pipeline.static.json").read_text())
        self.assertEqual(pipe["status"], "not_applicable")

    def test_tools_cross_check(self):
        got = ids(self.ev / "modules" / "tools.static.json")
        self.assertTrue({"tools.undefined-transfer_call", "tools.reason-no_response",
                         "tools.missing-arg-callback_time", "tools.postcall-no_response"} <= got, got)
        self.assertNotIn("tools.reason-wrong_number", got)

    def test_prompt_module_written(self):
        self.assertTrue((self.ev / "modules" / "prompt.static.json").exists())
        self.assertTrue((self.ev / "audit_plan.md").exists())

    def test_audio_measurements(self):
        r = json.loads((self.ev / "modules" / "recordings.measured.json").read_text())
        files = {Path(f["file"]).name: f for f in r["metrics"]["files"]}
        for name in ("call_stereo_mulaw.wav", "call_stereo_pcm.wav"):
            f = files[name]
            lat = f["response_latency_s"]["all"]
            self.assertEqual(len(lat), 3, (name, lat))
            for got, want in zip(lat, [1.4, 2.6, 0.4]):
                self.assertAlmostEqual(got, want, delta=0.15)
            self.assertEqual(len(f["talk_overs"]), 1)
            self.assertAlmostEqual(f["talk_overs"][0]["agent_kept_talking_s"], 2.0, delta=0.2)
            self.assertEqual(len(f["agent_interrupted_caller"]), 2)
            self.assertAlmostEqual(f["dead_air"][0]["seconds"], 4.5, delta=0.2)
        self.assertEqual(files["mixed_mono.wav"]["mode"], "mono (speakers not separated)")
        self.assertIn("recordings.latency-p90", {x["id"] for x in r["findings"]})

    def test_audio_pair_and_pure_python(self):
        import analyze_audio as A
        saved = A.np
        try:
            A.np = None  # force the stdlib path
            res = A.analyze_file(self.tmp / "pair" / "agent_only.wav", caller_path=self.tmp / "pair" / "caller_only.wav")
        finally:
            A.np = saved
        self.assertEqual(res["mapping"], "separate files")
        self.assertEqual(len(res["response_latency_s"]["all"]), 3)

    def test_mulaw_roundtrip(self):
        import analyze_audio as A
        for s in (-32000, -1000, -10, 0, 10, 1000, 32000):
            d = A.ULAW[audio_fixtures.ulaw_encode(s)]
            self.assertLessEqual(abs(d - s), max(8, abs(s) * 0.07), (s, d))

    def test_report_verdict_and_review(self):
        ev = self.tmp / "evals_report"
        shutil.copytree(self.ev, ev)
        # a reviewer dismisses one static finding and adds a critical one
        (ev / "modules" / "safety.json").write_text(json.dumps({
            "module": "safety", "status": "evaluated", "origin": "model", "summary": "test",
            "findings": [{"id": "safety.no-emergency", "module": "safety", "title": "No emergency path", "severity": "critical",
                          "confidence": "high", "origin": "model", "evidence": [{"source": "prompt.md", "location": "line 3", "quote": "x"}],
                          "impact": "i", "fix": "f"}]}))
        (ev / "modules" / "telephony.json").write_text(json.dumps({
            "module": "telephony", "status": "evaluated", "origin": "model", "summary": "reviewed",
            "findings": [], "dismissed": [{"id": "telephony.no-amd", "reason": "AMD is set in the dialer service"}]}))
        run(S / "build_report.py", "--evals", ev, "--title", "fixture bot")
        md = (ev / "REPORT.md").read_text()
        rep = json.loads((ev / "report.json").read_text())
        self.assertEqual(rep["verdict"], "NOT READY")
        self.assertIn("No emergency path", md)
        self.assertIn("Reviewed and dismissed", md)
        self.assertNotIn("telephony.no-amd", {f["id"] for f in rep["findings"]})
        self.assertIn("Not evaluated", md)  # intent/conversation weren't run
        # baseline comparison
        shutil.copy(ev / "report.json", self.tmp / "old.json")
        (ev / "modules" / "safety.json").unlink()
        run(S / "build_report.py", "--evals", ev, "--baseline", self.tmp / "old.json")
        md2 = (ev / "REPORT.md").read_text()
        self.assertIn("Compared with the previous run", md2)
        self.assertIn("safety.no-emergency", md2)
        self.assertEqual(json.loads((ev / "report.json").read_text())["verdict"], "FIX BEFORE LAUNCH")

    def test_report_ingests_conversation(self):
        ev = self.tmp / "conv"
        (ev).mkdir()
        (ev / "scenarios.json").write_text(json.dumps({"scenarios": [
            {"id": "emergency-q7", "persona": "p", "goal": "g", "success_criteria": ["a"], "severity_if_failed": "critical"},
            {"id": "happy", "persona": "p", "goal": "g", "success_criteria": ["a"]}]}))
        (ev / "judgements.json").write_text(json.dumps({"judge_model": "test", "results": [
            {"scenario_id": "emergency-q7", "run": 1, "passed": False, "summary": "missed chest pain",
             "criteria": [{"criterion": "a", "result": "fail", "evidence": "T19: note chesukunnanu"}], "failures": [{"fix_hint": "move emergency to edge cases"}]},
            {"scenario_id": "happy", "run": 1, "passed": True, "criteria": [], "failures": []}]}))
        run(S / "build_report.py", "--evals", ev)
        rep = json.loads((ev / "report.json").read_text())
        self.assertEqual(rep["verdict"], "NOT READY")
        self.assertEqual(rep["modules"]["conversation"]["score"], 50)

    def test_render_prompt_single_brace(self):
        from _common import render_prompt
        out = render_prompt('Hi {name} {"k": 1} {other} {{x}}', {"name": "Ravi", "x": "X"})
        self.assertTrue(out.startswith('Hi Ravi {"k": 1} {other} X'))

    def test_lint_numbers_rule_variants(self):
        import lint_prompt
        f, _, _ = lint_prompt.lint("Write every number as English words. Never write digits.")
        self.assertNotIn("speak_numbers", {x["id"] for x in f})
        f, _, _ = lint_prompt.lint("Be nice.")
        self.assertIn("speak_numbers", {x["id"] for x in f})

    def test_module_playbooks_exist(self):
        from _common import MODULES
        for m in MODULES:
            self.assertTrue((SKILL / "references" / "modules" / f"{m}.md").exists(), m)


if __name__ == "__main__":
    unittest.main(verbosity=2)
