#!/usr/bin/env python3
"""Tests for real-call import, replay, timing, outcome coverage and the HTML report."""
import io
import json
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
S = ROOT / "skills" / "voice-agent-evals" / "scripts"
sys.path.insert(0, str(S))
import analyze_timing  # noqa: E402
import html_report  # noqa: E402
import import_transcripts as it  # noqa: E402
import make_replay  # noqa: E402
import simulate  # noqa: E402

VAPI = {"id": "vapi-1", "endedReason": "assistant-ended-call",
        "artifact": {"messages": [
            {"role": "system", "message": "prompt", "time": 0, "secondsFromStart": 0},
            {"role": "bot", "message": "Hello, am I speaking with Ravi?", "secondsFromStart": 1.2, "duration": 2000},
            {"role": "user", "message": "Yes. Is my order shipped?", "secondsFromStart": 4.0, "duration": 1500},
            {"role": "tool_calls", "toolCalls": [{"id": "t1", "type": "function", "function": {"name": "lookup_order", "arguments": "{\"id\": \"42\"}"}}],
             "secondsFromStart": 6.0},
            {"role": "tool_call_result", "name": "lookup_order", "result": "shipped", "secondsFromStart": 10.0},
            {"role": "bot", "message": "Yes, it shipped yesterday.", "secondsFromStart": 10.5, "duration": 1800},
            {"role": "user", "message": "Thanks, bye.", "secondsFromStart": 13.0, "duration": 800},
            {"role": "bot", "message": "Bye!", "secondsFromStart": 16.4, "duration": 500}]},
        "analysis": {"summary": "Order status given", "structuredData": {"order_id": "42", "outcome": "resolved"}}}

RETELL = {"call_id": "retell-1", "disconnection_reason": "agent_hangup",
          "transcript_with_tool_calls": [
              {"role": "agent", "content": "Hi, this is Sunrise School.", "words": [{"word": "Hi,", "start": 0.5, "end": 0.8}, {"word": "School.", "start": 1.6, "end": 2.0}]},
              {"role": "user", "content": "I'm his wife, he's not home.", "words": [{"word": "I'm", "start": 3.0, "end": 3.2}, {"word": "home.", "start": 4.1, "end": 4.4}]},
              {"role": "tool_call_invocation", "tool_call_id": "a", "name": "end_call", "arguments": "{\"reason\": \"wrong_number\"}"},
              {"role": "agent", "content": "Sorry, wrong number.", "words": [{"word": "Sorry,", "start": 5.0, "end": 5.3}]}],
          "call_analysis": {"call_summary": "wrong number", "custom_analysis_data": {"call_outcome": "wrong_number"}}}

LIVEKIT = {"items": [
    {"id": "1", "type": "message", "role": "assistant", "content": ["Namaste, Pilloo se bol rahe hain."], "interrupted": False},
    {"id": "2", "type": "message", "role": "user", "content": ["haan boliye"]},
    {"id": "3", "type": "function_call", "name": "end_call", "arguments": "{\"reason\": \"callback_requested\"}"},
    {"id": "4", "type": "function_call_output", "name": "end_call", "output": "ok"}]}

OPENAI = [{"role": "system", "content": "prompt"}, {"role": "assistant", "content": "Hello?"},
          {"role": "user", "content": [{"type": "text", "text": "Call me tomorrow at 5"}]},
          {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "end_call", "arguments": "{\"reason\": \"callback_requested\", \"callback_time\": \"tomorrow 5 pm\"}"}}]},
          {"role": "tool", "tool_call_id": "c1", "content": "{\"ok\": true}"}]


TWILIO = {
    "transcript": {"sid": "GT" + "0" * 32, "channel": {"participants": [
        {"channel_participant": 1, "role": "customer"},
        {"channel_participant": 2, "role": "AGENT"}]}},
    "sentences": [
        {"media_channel": 1, "sentence_index": 1, "start_time": 3.6, "end_time": None,
         "transcript": "Please tell me the fictional order status."},
        {"media_channel": 2, "sentence_index": 0, "start_time": "0.48", "end_time": "2.9",
         "transcript": "Welcome to the sample shop."}]}


def run(*args, check=True):
    p = subprocess.run([sys.executable, *map(str, args)], capture_output=True, encoding="utf-8")
    if check and p.returncode:
        raise AssertionError(f"{args[0]} failed:\n{p.stdout}\n{p.stderr}")
    return p


class TestImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = cls.tmp = Path(tempfile.mkdtemp())
        ex = t / "exports"
        ex.mkdir()
        (ex / "vapi.json").write_text(json.dumps({"message": {"type": "end-of-call-report", **VAPI}}), encoding="utf-8")
        (ex / "retell.json").write_text(json.dumps([RETELL]), encoding="utf-8")
        (ex / "lk.json").write_text(json.dumps(LIVEKIT), encoding="utf-8")
        (ex / "pipecat.json").write_text(json.dumps(OPENAI), encoding="utf-8")
        (ex / "call7.txt").write_text("[00:01] Agent: Hello\n[00:04] Caller: who is this?\n", encoding="utf-8")
        cls.out, cls.rec = t / "real", t / "records"
        run(S / "import_transcripts.py", ex, "--out", cls.out, "--records-out", cls.rec)

    def read(self, name):
        return [json.loads(x) for x in (self.out / name).read_text(encoding="utf-8").splitlines()]

    def test_all_formats_detected(self):
        srcs = {self.read(f.name)[0]["source"] for f in self.out.glob("*.jsonl")}
        self.assertEqual(srcs, {"vapi", "retell", "livekit", "openai", "text"})

    def test_twilio_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.json"
            p.write_text(json.dumps(TWILIO), encoding="utf-8")
            out = Path(tmp) / "out"
            run(S / "import_transcripts.py", p, "--out", out)
            events = [json.loads(line) for line in
                      (out / (TWILIO["transcript"]["sid"] + ".jsonl")).read_text(encoding="utf-8").splitlines()]
            self.assertEqual(events[0]["source"], "twilio")
            self.assertEqual(events[0]["call_id"], TWILIO["transcript"]["sid"])
            self.assertEqual(events[1:], [
                {"type": "turn", "role": "agent", "text": "Welcome to the sample shop.", "t": 0.48, "t_end": 2.9},
                {"type": "turn", "role": "caller", "text": "Please tell me the fictional order status.", "t": 3.6}])

    def test_twilio_bare_and_multiple_calls(self):
        bare = {"sentences": TWILIO["sentences"], "meta": {"key": "sentences"}}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.json"
            p.write_text(json.dumps(bare), encoding="utf-8")
            call = it.parse_file(p)[0]
            self.assertEqual(call["call_id"], "sample")
            self.assertEqual(call["source"], "twilio")
            self.assertEqual([e["role"] for e in call["events"]], ["caller", "agent"])
            p.write_text(json.dumps([TWILIO, bare]), encoding="utf-8")
            self.assertEqual([c["call_id"] for c in it.parse_file(p)],
                             [TWILIO["transcript"]["sid"], "sample-2"])

    def test_twilio_empty_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "empty.json"
            obj = {"transcript": TWILIO["transcript"], "sentences": []}
            p.write_text(json.dumps(obj), encoding="utf-8")
            call = it.parse_file(p)[0]
            self.assertEqual((call["source"], call["call_id"], call["events"]),
                             ("twilio", TWILIO["transcript"]["sid"], []))
            out = Path(tmp) / "out"
            run(S / "import_transcripts.py", p, "--out", out)
            self.assertEqual(list(out.glob("*.jsonl")), [])
        self.assertTrue(it.is_twilio({"sentences": [], "meta": {"key": "sentences"}}))
        self.assertFalse(it.is_twilio({"sentences": [], "transcript": {"sid": "generic"}}))

    def test_twilio_implausible_offsets(self):
        obj = json.loads(json.dumps(TWILIO))
        obj["sentences"][0]["end_time"] = "21600.1"
        with mock.patch("sys.stderr", new_callable=io.StringIO) as warning:
            source, events, _, _ = it.parse_obj(obj)
        self.assertEqual(source, "twilio")
        self.assertEqual(len(events), 2)
        self.assertTrue(all("t" not in e and "t_end" not in e for e in events))
        self.assertIn("timing", warning.getvalue())

    def test_twilio_offset_boundary_and_invalid_values(self):
        obj = json.loads(json.dumps(TWILIO))
        obj["sentences"][0].update(start_time="NaN", end_time=21600)
        obj["sentences"][1].update(start_time=None, end_time=-1)
        _, events, _, _ = it.parse_obj(obj)
        self.assertNotIn("t", events[0])
        self.assertNotIn("t_end", events[0])
        self.assertNotIn("t", events[1])
        self.assertEqual(events[1]["t_end"], 21600)

    def test_twilio_unknown_roles_and_generic_detection(self):
        obj = json.loads(json.dumps(TWILIO))
        obj["transcript"]["channel"]["participants"][0]["role"] = "Observer"
        with mock.patch("sys.stderr", new_callable=io.StringIO) as warning:
            source, events, _, _ = it.parse_obj(obj)
        self.assertEqual(source, "twilio")
        self.assertEqual([e["role"] for e in events], ["agent"])
        self.assertIn("role", warning.getvalue())
        self.assertFalse(it.is_twilio({"sentences": [{"role": "agent", "text": "Hi"}]}))
        self.assertFalse(it.is_twilio({"sentences": [{"audioChannelIndex": 1, "sentenceIndex": 0,
                                                    "startTimeSeconds": 0, "text": "Hi"}]}))

    def test_twilio_one_participant_listed(self):
        obj = json.loads(json.dumps(TWILIO))
        obj["transcript"]["channel"]["participants"] = [{"channel_participant": 2, "role": "Agent"}]
        _, events, _, _ = it.parse_obj(obj)
        self.assertEqual([(e["role"], e["text"]) for e in events],
                         [("agent", "Welcome to the sample shop."), ("caller", "Please tell me the fictional order status.")])

    def test_vapi_turns_timing_tools(self):
        ev = self.read("vapi-1.jsonl")
        self.assertEqual(ev[0]["end_reason"], "assistant-ended-call")
        turns = [e for e in ev if e["type"] == "turn"]
        self.assertEqual([t["role"] for t in turns], ["agent", "caller", "agent", "caller", "agent"])
        self.assertEqual(turns[1]["t_end"], 5.5)
        call = next(e for e in ev if e["type"] == "tool_call")
        self.assertEqual((call["name"], call["arguments"], call["t"]), ("lookup_order", {"id": "42"}, 6.0))

    def test_retell_words_and_record(self):
        ev = self.read("retell-1.jsonl")
        caller = next(e for e in ev if e["type"] == "turn" and e["role"] == "caller")
        self.assertEqual((caller["t"], caller["t_end"]), (3.0, 4.4))
        rec = json.loads((self.rec / "retell-1.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["call_outcome"], "wrong_number")

    def test_openai_content_parts_and_tool(self):
        ev = self.read("pipecat.jsonl")
        self.assertIn("tomorrow at 5", [e for e in ev if e["type"] == "turn"][1]["text"])
        self.assertEqual(next(e for e in ev if e["type"] == "tool_result")["name"], "end_call")

    def test_text_timestamps(self):
        ev = self.read("call7.jsonl")
        self.assertEqual([e.get("t") for e in ev if e["type"] == "turn"], [1, 4])

    def test_postcall_on_imported(self):
        ev = self.tmp / "ev"
        run(S / "check_postcall.py", "--records", self.rec, "--transcripts", self.out, "--out", ev)
        ids = {f["id"] for f in json.loads((ev / "modules" / "tools.postcall.json").read_text(encoding="utf-8"))["findings"]}
        self.assertIn("tools.postcall-wrong-number-family-retell-1", ids)

    def test_replay(self):
        out = self.tmp / "replay.json"
        run(S / "make_replay.py", self.out, "--out", out, "--outcome-critical")
        sc = {s["id"]: s for s in json.loads(out.read_text(encoding="utf-8"))["scenarios"]}
        r = sc["replay-retell-1"]
        self.assertEqual(r["script"], ["I'm his wife, he's not home."])
        self.assertEqual(r["direction"], "outbound")
        self.assertEqual(r["hidden_facts"]["real_outcome"], "wrong_number")   # end_call reason wins over platform reason
        self.assertTrue(r["critical"])
        self.assertTrue(all(s["id"].startswith("replay-") for s in sc.values()))

    def test_timing_from_logs(self):
        calls = analyze_timing.load_calls(self.out)
        F, m = analyze_timing.analyze(calls)
        self.assertEqual(m["tool_replies"], 1)           # vapi: 5.5 -> 10.5 with lookup_order between
        self.assertEqual(m["tool_p50_s"], 5.0)
        self.assertIn("latency.tool-silence", {f["id"] for f in F})
        self.assertEqual([g for g, *_ in analyze_timing.reply_gaps(calls["vapi-1"]["events"])], [5.0, 2.6])  # 10.5-5.5, 16.4-13.8

    def test_timing_dead_air_during_tool(self):
        calls = analyze_timing.load_calls(self.out)
        rec = {"metrics": {"files": [{"file": "/x/vapi-1.wav", "dead_air": [{"from": 6.2, "seconds": 3.6}]}]}}
        F, m = analyze_timing.analyze(calls, rec)
        self.assertEqual(m["dead_air_during_tools"], 1)


class TestStagesCoverageHtml(unittest.TestCase):
    def test_stage_timing(self):
        calls = {"c": {"file": Path("c.jsonl"), "events": [], "timing": [
            {"type": "timing", "stt_ms": 300, "llm_ttfb_ms": 1400, "tts_ttfb_ms": 250},
            {"type": "timing", "stt_ms": 320, "llm_ttfb_ms": 1600, "tts_ttfb_ms": 260}]}}
        F, m = analyze_timing.analyze(calls)
        self.assertEqual(m["slowest_stage"], "llm_ttfb_ms")
        self.assertIn("latency.stage-llm_ttfb_ms", {f["id"] for f in F})

    def test_coverage_and_html(self):
        ev = Path(tempfile.mkdtemp())
        (ev / "modules").mkdir()
        (ev / "modules" / "tools.static.json").write_text(json.dumps({"module": "tools", "status": "evaluated", "findings": [],
                                                                       "metrics": {"end_reasons_in_prompt": ["feedback_completed", "wrong_number", "abusive_user"]}}), encoding="utf-8")
        tr = ev / "transcripts"
        tr.mkdir()
        (tr / "a.jsonl").write_text("\n".join(json.dumps(x) for x in [
            {"type": "meta", "scenario_id": "a"}, {"type": "turn", "role": "agent", "text": "hi"},
            {"type": "tool_call", "name": "end_call", "arguments": {"reason": "feedback_completed"}}]), encoding="utf-8")
        run(S / "build_report.py", "--evals", ev, "--html", "--title", "<script>x</script>")
        rep = json.loads((ev / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["outcome_coverage"]["never_reached"], ["wrong_number", "abusive_user"])
        md = (ev / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("Never reached", md)
        page = (ev / "REPORT.html").read_text(encoding="utf-8")
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        self.assertNotIn("<script>x", page)                    # escaped
        self.assertNotIn("http", page.split("<body>")[0])      # no external assets
        self.assertIn("Outcome coverage", page)


class TestStrictReplaySim(unittest.TestCase):
    def test_strict_script_used_verbatim(self):
        class Fake:
            def __init__(self):
                self.n = 0

            def chat(self, model, msgs, tools=None, temperature=None):
                if model == "caller":
                    raise AssertionError("strict replay must not call the caller model")
                self.n += 1
                return {"content": f"agent line {self.n}"}
        out = Path(tempfile.mkdtemp())
        args = types.SimpleNamespace(agent_model="agent", caller_model="caller", max_turns=20, no_end_tool=True,
                                     max_tool_rounds=3, agent_temperature=0, caller_temperature=0, asr_noise=0, out=str(out))
        sc = {"id": "replay-x", "persona": "p", "goal": "g", "success_criteria": ["c"], "script": ["first", "second"], "script_mode": "strict"}
        sid, _, ended, _ = simulate.run_call(Fake(), args, "prompt", [], sc, 1, 0)
        ev = [json.loads(x) for x in (out / "replay-x.jsonl").read_text(encoding="utf-8").splitlines()]
        said = [e["text"] for e in ev if e.get("type") == "turn" and e["role"] == "caller"]
        self.assertEqual(said[:2], ["first", "second"])
        self.assertEqual(ended, "caller")

    def test_replay_scenarios_validate(self):
        calls = [{"call_id": "A b/c", "source": "text", "events": [
            {"type": "turn", "role": "caller", "text": "hello?"}, {"type": "turn", "role": "agent", "text": "hi"},
            {"type": "turn", "role": "caller", "text": "[silence]"}], "end_reason": None}]
        sc, skipped = make_replay.build(calls, "adaptive", {}, False, 0)
        self.assertEqual(sc[0]["id"], "replay-a-b-c")
        self.assertEqual(sc[0]["direction"], "inbound")
        self.assertEqual(sc[0]["script"], ["hello?"])        # markers dropped
        self.assertEqual(sc[0]["critical"], [])
        schema = json.loads((S / "schemas" / "scenario.schema.json").read_text(encoding="utf-8"))
        allowed = set(schema["properties"]["scenarios"]["items"]["properties"])
        self.assertLessEqual(set(sc[0]), allowed)


if __name__ == "__main__":
    unittest.main()
