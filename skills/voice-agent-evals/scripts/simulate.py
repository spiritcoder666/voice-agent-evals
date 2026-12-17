#!/usr/bin/env python3
"""Simulate phone calls between a voice agent prompt and LLM-played callers.

Works with any OpenAI-compatible chat API. Set EVAL_API_KEY (and EVAL_API_BASE for
providers other than OpenAI, e.g. https://generativelanguage.googleapis.com/v1beta/openai
for Gemini). Writes one JSONL transcript per scenario run.

Example:
  simulate.py --prompt evals/agent_prompt.md --tools evals/tools.json \
      --scenarios evals/scenarios.json --out evals/transcripts \
      --agent-model gemini-2.5-flash --caller-model gemini-2.5-flash --runs 3
"""
import argparse
import copy
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ChatClient, die, load_scenarios, load_tools, render_prompt, write_jsonl  # noqa: E402

END_TOOL = {
    "type": "function",
    "function": {
        "name": "end_call",
        "description": "Hang up the phone call. Call this only after you have said goodbye.",
        "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}},
    },
}

CALLER_SYSTEM = """You are role-playing a person on a phone call with an AI voice agent. You are testing it, but you must behave like a real caller, never like a tester.

Who you are and how you behave:
{persona}

What you want from this call:
{goal}

Facts only you know (reveal them only when it is natural):
{hidden_facts}

Language: {language}

Rules for your replies:
- Reply with only the words you say aloud: one or two short spoken sentences, no narration, no quotes, no stage directions except the markers below.
- Write "[silence]" if you say nothing, "[inaudible]" for a word the line drops.
- When you are done or fed up, say your last words and end with "[hangs up]".
- Never mention that you are an AI, a simulation or a test.
- Stay in character even if the agent behaves strangely."""


def asr_corrupt(text, rate, rng):
    """Drop or blank words to imitate a noisy phone line / ASR errors."""
    if rate <= 0 or text.startswith("["):
        return text
    out = []
    for w in text.split():
        r = rng.random()
        if r < rate / 2:
            continue
        out.append("[inaudible]" if r < rate else w)
    return " ".join(out) or "[inaudible]"


class Mocks:
    def __init__(self, spec):
        self.spec = copy.deepcopy(spec or {})
        self.counts = {}

    def respond(self, name, args):
        entry = self.spec.get(name)
        if entry is None:
            return {"status": "ok"}
        resp = entry.get("mock_response", {"status": "ok"}) if isinstance(entry, dict) else entry
        if isinstance(resp, list):
            i = self.counts.get(name, 0)
            self.counts[name] = i + 1
            return resp[min(i, len(resp) - 1)]
        return resp


def scenario_tools(base_tools, scenario, add_end_tool):
    tools = list(base_tools)
    names = {t["function"]["name"] for t in tools}
    for name, entry in (scenario.get("tools") or {}).items():
        if name not in names and isinstance(entry, dict) and "definition" in entry:
            d = entry["definition"]
            tools.append(d if "function" in d else {"type": "function", "function": d})
            names.add(name)
    if add_end_tool and "end_call" not in names:
        tools.append(END_TOOL)
    return tools


def run_call(client, args, prompt, base_tools, scenario, run, seed):
    rng = random.Random(seed)
    sid = scenario["id"]
    direction = scenario.get("direction", "outbound")
    max_turns = int(scenario.get("max_turns", args.max_turns))
    tools = scenario_tools(base_tools, scenario, not args.no_end_tool)
    mocks = Mocks(scenario.get("tools"))

    agent_msgs = [{"role": "system", "content": render_prompt(prompt, scenario.get("context"))}]
    caller_msgs = [{"role": "system", "content": CALLER_SYSTEM.format(
        persona=scenario["persona"], goal=scenario["goal"],
        hidden_facts=json.dumps(scenario.get("hidden_facts", {}), ensure_ascii=False, indent=1),
        language=scenario.get("language", "whatever language the persona describes"),
    )}]
    events = [{"type": "meta", "scenario_id": sid, "run": run, "mode": "api",
               "agent_model": args.agent_model, "caller_model": args.caller_model,
               "direction": direction, "asr_noise": args.asr_noise}]
    turns = 0
    ended_by = "max_turns"

    def agent_turn():
        """Run the agent until it produces speech; returns (text, ended)."""
        spoken, ended = [], False
        for _ in range(args.max_tool_rounds):
            msg = client.chat(args.agent_model, agent_msgs, tools=tools or None,
                              temperature=args.agent_temperature)
            content = (msg.get("content") or "").strip()
            calls = msg.get("tool_calls") or []
            if content:
                spoken.append(content)
                events.append({"type": "turn", "role": "agent", "text": content})
            if not calls:
                agent_msgs.append({"role": "assistant", "content": content})
                break
            agent_msgs.append({"role": "assistant", "content": content or None, "tool_calls": calls})
            for c in calls:
                name = c["function"]["name"]
                try:
                    fargs = json.loads(c["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    fargs = {"_raw": c["function"].get("arguments")}
                events.append({"type": "tool_call", "name": name, "arguments": fargs})
                result = {"status": "call_ended"} if name == "end_call" else mocks.respond(name, fargs)
                events.append({"type": "tool_result", "name": name, "result": result})
                agent_msgs.append({"role": "tool", "tool_call_id": c.get("id", name),
                                   "content": json.dumps(result, ensure_ascii=False)})
                if name == "end_call":
                    ended = True
            if ended:
                break
        return " ".join(spoken), ended

    try:
        if direction == "outbound":
            agent_msgs.append({"role": "user", "content": "[call connected]"})
        else:
            opener = client.chat(args.caller_model, caller_msgs + [
                {"role": "user", "content": "[The phone is ringing and the agent picks up. Say your first words.]"}],
                temperature=args.caller_temperature)
            said = (opener.get("content") or "hello?").strip()
            caller_msgs.append({"role": "assistant", "content": said})
            heard = asr_corrupt(said, args.asr_noise, rng)
            events.append(_caller_event(said, heard))
            agent_msgs.append({"role": "user", "content": heard})
            turns += 1

        while turns < max_turns:
            text, ended = agent_turn()
            if text:
                turns += 1
            if ended:
                ended_by = "agent"
                break
            if turns >= max_turns:
                break
            caller_msgs.append({"role": "user", "content": text or "[silence]"})
            reply = client.chat(args.caller_model, caller_msgs, temperature=args.caller_temperature)
            said = (reply.get("content") or "[silence]").strip()
            caller_msgs.append({"role": "assistant", "content": said})
            hung_up = "[hangs up]" in said.lower()
            clean = said.replace("[hangs up]", "").replace("[Hangs up]", "").strip() or "[silence]"
            heard = asr_corrupt(clean, args.asr_noise, rng)
            events.append(_caller_event(clean, heard))
            turns += 1
            if hung_up:
                ended_by = "caller"
                break
            agent_msgs.append({"role": "user", "content": heard})
    except Exception as e:  # keep partial transcript
        ended_by = "error"
        events.append({"type": "note", "text": f"error: {e}"})

    events[0]["ended_by"] = ended_by
    events[0]["turns"] = turns
    name = sid if run == 1 else f"{sid}__run{run}"
    write_jsonl(Path(args.out) / f"{name}.jsonl", events)
    return sid, run, ended_by, turns


def _caller_event(said, heard):
    e = {"type": "turn", "role": "caller", "text": heard}
    if heard != said:
        e["said"] = said
    return e


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompt", required=True, help="agent system prompt file")
    ap.add_argument("--tools", help="tool definitions JSON (OpenAI function format)")
    ap.add_argument("--scenarios", required=True)
    ap.add_argument("--out", default="evals/transcripts")
    ap.add_argument("--agent-model", required=True)
    ap.add_argument("--caller-model", required=True)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--only", help="comma-separated scenario ids")
    ap.add_argument("--max-turns", type=int, default=20)
    ap.add_argument("--max-tool-rounds", type=int, default=4)
    ap.add_argument("--asr-noise", type=float, default=0.0, help="0-1, share of caller words dropped/garbled")
    ap.add_argument("--agent-temperature", type=float, default=0.7)
    ap.add_argument("--caller-temperature", type=float, default=0.9)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-end-tool", action="store_true", help="don't add a built-in end_call tool")
    ap.add_argument("--dry-run", action="store_true", help="print rendered prompts, call no API")
    args = ap.parse_args()

    prompt = Path(args.prompt).read_text(encoding="utf-8")
    base_tools = load_tools(args.tools)
    scenarios = load_scenarios(args.scenarios)
    if args.only:
        wanted = set(args.only.split(","))
        scenarios = [s for s in scenarios if s["id"] in wanted]
        if not scenarios:
            die("no scenarios match --only")

    if args.dry_run:
        for s in scenarios:
            names = [t["function"]["name"] for t in scenario_tools(base_tools, s, not args.no_end_tool)]
            print(f"=== {s['id']} ({s.get('direction', 'outbound')}) tools={names}")
            print(render_prompt(prompt, s.get("context"))[-600:])
        return

    client = ChatClient()
    jobs = [(s, r) for s in scenarios for r in range(1, args.runs + 1)]
    print(f"Running {len(jobs)} calls ({len(scenarios)} scenarios x {args.runs} runs)...", file=sys.stderr)
    failures = 0
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futs = [pool.submit(run_call, client, args, prompt, base_tools, s, r, args.seed * 1000 + i)
                for i, (s, r) in enumerate(jobs)]
        for f in as_completed(futs):
            sid, run, ended_by, turns = f.result()
            failures += ended_by == "error"
            print(f"  {sid} run {run}: {turns} turns, ended by {ended_by}", file=sys.stderr)
    print(f"Transcripts in {args.out}", file=sys.stderr)
    if failures == len(jobs):
        sys.exit(1)


if __name__ == "__main__":
    main()
