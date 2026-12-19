#!/usr/bin/env python3
"""Cross-check the prompt against the tool definitions and the post-call schema.

Finds: end-call reasons the prompt uses that the tool's enum doesn't allow; arguments
the prompt tells the model to pass that the tool doesn't define; tools the prompt
mentions that don't exist; defined tools the prompt never mentions; and end reasons
the post-call schema doesn't know about.

Usage:
  check_tools.py --prompt PROMPT [--tools tools.json | --scan evals/project_scan.json]
                 [--post-call schema.json|schema.py] [--out evals]
"""
import argparse
import ast
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ev, finding, load_tools, module_result, write_module  # noqa: E402

REASON_RX = re.compile(r"(?:end_call_reason|reason)\s*[:=]?\s*[`\"']([a-z][a-z0-9_]{2,})[`\"']")
BACKTICK_RX = re.compile(r"`([a-z][a-z0-9_]{2,})`")


def line_of(text, needle):
    i = text.find(needle)
    return text.count("\n", 0, i) + 1 if i >= 0 else 0


def tools_from(args):
    tools = []
    if args.tools:
        for t in load_tools(args.tools):
            fn = t["function"]
            tools.append({"name": fn["name"], "properties": (fn.get("parameters") or {}).get("properties") or {},
                          "required": (fn.get("parameters") or {}).get("required") or [], "where": args.tools})
    if args.scan:
        scan = json.load(open(args.scan, encoding="utf-8"))
        for t in scan.get("tools", []):
            if t["name"] and not any(x["name"] == t["name"] for x in tools):
                props = t.get("properties") if isinstance(t.get("properties"), dict) else {}
                tools.append({"name": t["name"], "properties": props, "required": t.get("required") or [],
                              "where": f"{t['file']}:{t['line']}"})
    return tools


def enum_values(prop):
    if not isinstance(prop, dict):
        return None
    if isinstance(prop.get("enum"), list):
        return [str(v) for v in prop["enum"]]
    return None


def postcall_values(path):
    """Collect every string enum value in a JSON schema or a Python file with dict literals."""
    text = Path(path).read_text(encoding="utf-8")
    vals = set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "enum" and isinstance(v, list):
                    vals.update(str(x) for x in v)
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    try:
        walk(json.loads(text))
    except json.JSONDecodeError:
        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Dict):
                    try:
                        walk(ast.literal_eval(node))
                    except Exception:
                        pass
        except SyntaxError:
            pass
    return vals, text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--tools")
    ap.add_argument("--scan")
    ap.add_argument("--post-call")
    ap.add_argument("--out", default="evals")
    args = ap.parse_args()
    prompt = Path(args.prompt).read_text(encoding="utf-8")
    tools = tools_from(args)
    F = []
    reasons = sorted(set(REASON_RX.findall(prompt)))
    mentioned = set(BACKTICK_RX.findall(prompt))
    tool_names = {t["name"] for t in tools}
    end_tool = next((t for t in tools if t["name"] in ("end_call", "endCall", "hang_up")), None)
    metrics = {"tools_defined": sorted(tool_names), "end_reasons_in_prompt": reasons}

    if not tools:
        F.append(finding("tools", "no-tools", "No tool definitions supplied, so the prompt can't be cross-checked", "info",
                         impact="Mismatches between prompt and tool schema are a common cause of failed or silent tool calls.",
                         fix="Pass --tools (OpenAI function JSON) or --scan from scan_project.py."))
    else:
        # tools the prompt calls by name that don't exist
        for name in sorted(mentioned):
            if re.search(r"(_call|^book|^schedule|^record|^log|^check|^get|^send|^transfer|^update|^create)", name) \
                    and name not in tool_names and name not in reasons:
                F.append(finding("tools", f"undefined-{name}", f"Prompt refers to tool `{name}`, which is not defined", "high",
                                 evidence=[ev(args.prompt, f"line {line_of(prompt, '`' + name + '`')}", f"`{name}`")],
                                 impact="The model will try to call a tool that doesn't exist, or say it did something it can't.",
                                 fix=f"Define `{name}` or remove it from the prompt."))
        for t in tools:
            if t["name"] not in prompt:
                F.append(finding("tools", f"unused-{t['name']}", f"Tool `{t['name']}` is defined but the prompt never says when to use it", "low",
                                 evidence=[ev(t["where"], quote=t["name"])],
                                 impact="Unexplained tools get called at the wrong time or never.", fix="Add one line on when to call it, or remove it."))
        if end_tool:
            props = end_tool["properties"]
            reason_key = next((k for k in props if "reason" in k), None)
            allowed = enum_values(props.get(reason_key)) if reason_key else None
            metrics["end_call_enum"] = allowed
            if reasons and reason_key is None:
                F.append(finding("tools", "no-reason-param", "Prompt passes an end-call reason but end_call has no reason parameter", "high",
                                 evidence=[ev(end_tool["where"], quote=json.dumps(props)[:200])],
                                 impact="The reason is dropped, so post-call analysis can't tell completed calls from wrong numbers or emergencies.",
                                 fix="Add an end_call_reason (string, enum) parameter."))
            if allowed:
                for r in reasons:
                    if r not in allowed:
                        F.append(finding("tools", f"reason-{r}", f"End reason `{r}` is used in the prompt but not in end_call's enum", "high",
                                         evidence=[ev(args.prompt, f"line {line_of(prompt, r)}", r), ev(end_tool["where"], quote=f"enum={allowed}")],
                                         impact="The call can fail validation or the model picks a wrong reason, misclassifying the call.",
                                         fix=f"Add `{r}` to the enum."))
                for a in allowed:
                    if a not in reasons and a not in prompt:
                        F.append(finding("tools", f"enum-unused-{a}", f"Enum value `{a}` is never described in the prompt", "low",
                                         evidence=[ev(end_tool["where"], quote=a)], impact="The model doesn't know when to use it.",
                                         fix="Describe when to use it or remove it."))
            for arg in sorted(set(re.findall(r"`([a-z]+_[a-z_]+)`", prompt))):
                if arg in reasons or arg in tool_names or arg == reason_key:
                    continue
                if re.search(r"(time|date|slot|number|name|amount|reason|summary|notes?)$", arg) and arg not in props:
                    ctx = prompt[max(0, prompt.find(arg) - 120): prompt.find(arg) + 40]
                    if "end_call" in ctx or "invoke" in ctx or "include" in ctx:
                        F.append(finding("tools", f"missing-arg-{arg}", f"Prompt tells end_call to include `{arg}`, which end_call doesn't define", "high",
                                         evidence=[ev(args.prompt, f"line {line_of(prompt, arg)}", arg), ev(end_tool["where"], quote=", ".join(props) or "no properties")],
                                         impact="The value the business needs (e.g. callback time) is lost.",
                                         fix=f"Add `{arg}` to end_call's parameters."))
    if args.post_call:
        vals, pc_text = postcall_values(args.post_call)
        metrics["post_call_enum_values"] = sorted(vals)
        for r in reasons:
            if r not in vals and r not in pc_text:
                F.append(finding("tools", f"postcall-{r}", f"End reason `{r}` is missing from the post-call schema", "medium",
                                 evidence=[ev(args.post_call, quote="enums: " + ", ".join(sorted(vals))[:200])],
                                 impact="Calls ending this way are misclassified or fail post-call validation.",
                                 fix=f"Add `{r}` to the post-call outcome enum."))
    res = module_result("tools", F, metrics=metrics, inputs=[x for x in (args.prompt, args.tools, args.scan, args.post_call) if x],
                        summary=f"{len(tools)} tool(s); {len(reasons)} end reason(s) in prompt")
    path = write_module(args.out, res)
    print(f"tools: {len(F)} finding(s). Wrote {path}")


if __name__ == "__main__":
    main()
