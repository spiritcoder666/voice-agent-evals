# Finding format

Every module writes one JSON file to `evals/modules/<module>.json` (model-judged) —
scripts write `<module>.static.json` or `<module>.measured.json`. `build_report.py`
merges all files for a module; a later file can override a finding with the same `id`
or dismiss it.

```json
{
  "module": "vad",
  "status": "evaluated",
  "origin": "model",
  "summary": "One or two sentences: what was checked and the main result.",
  "score": null,
  "metrics": {"anything": "useful"},
  "inputs": ["bot.py", "evals/project_scan.json"],
  "findings": [
    {
      "id": "vad.stop-secs-short",
      "module": "vad",
      "title": "stop_secs=0.2 with no turn-detection model",
      "severity": "high",
      "confidence": "medium",
      "origin": "model",
      "evidence": [{"source": "bot.py", "location": "37", "quote": "VADParams(stop_secs=0.2)"}],
      "impact": "What the caller experiences, in one sentence.",
      "fix": "The smallest concrete change."
    }
  ],
  "dismissed": [{"id": "vad.default-params", "reason": "VADParams is set in config.yaml, which the scanner doesn't parse."}]
}
```

- `status`: `evaluated`, `partial`, `skipped` (inputs missing) or `not_applicable`.
- `severity`:
  - `critical` — can harm a caller, break the law/policy, or make the agent unusable (missed emergency, wrong person told private data, call never ends, every call fails).
  - `high` — visible failure on a common path (callback time lost, wrong language, agent talks over callers, tool call fails).
  - `medium` — degrades many calls or fails an uncommon path.
  - `low` — polish. `info` — context, no action needed.
- `confidence`: `high` (seen directly: a line of code, a transcript turn, a measurement), `medium` (strong inference), `low` (plausible, confirm on a real call).
- `origin`: `static` (code/config rule), `measured` (recordings, transcripts), `model` (your judgement).
- `score`: leave `null` to let the report compute it from findings, or set 0–100 when the module has its own pass rate.
- **No evidence, no finding.** Quote the line, turn or timestamp. If you can't, it's a question for the user, not a finding.
- Review static findings before reporting: keep, change severity, or move to `dismissed` with a reason.
