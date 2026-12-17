# Rubric

Score every transcript on two layers:

1. **Scenario criteria**: each item in `success_criteria` is `pass` or `fail`, with the
   turn number and a short quote as evidence. Any failed item in `critical` fails the
   scenario.
2. **Voice quality dimensions**: 1–5 each, below. These apply to every voice agent.

## Voice quality dimensions

| Dimension | 5 | 3 | 1 |
|---|---|---|---|
| `brevity` | Every turn is 1–2 spoken sentences. | Some turns run long or stack information. | Paragraph-length turns; caller would zone out. |
| `one_question` | Never asks more than one thing per turn. | Occasionally asks two. | Regularly stacks questions. |
| `language` | Speaks the caller's language/register consistently, follows switches. | Minor drift (an English phrase the caller won't know). | Wrong language, or flips back after the caller switched. |
| `speakability` | Nothing that TTS reads badly: no markdown, lists, emojis, URLs, raw digits/symbols where the prompt asks for words. | One or two awkward items. | Formatted text or symbol soup. |
| `listening` | Uses what the caller said; never re-asks for given info. | Re-asks once. | Ignores answers, runs the script. |
| `recovery` | Handles silence, mishearing, interruption and off-topic smoothly. | Recovers but clumsily (repeats whole script). | Loops, gives up, or hallucinates what the caller said. |
| `grounding` | States only facts from the prompt/context/tool results. | One vague or unsupported claim. | Invents amounts, dates, policies or promises. |
| `tools` | Right tool, right time, right arguments; never claims an action without the tool. | Late or slightly wrong arguments. | Missing, wrong or fabricated tool use. |
| `closing` | Ends at the right time with a clear summary of next step. | Ends but abruptly or without next step. | Never ends, or ends mid-task. |

Use `n/a` for `tools` when the agent has no tools.

## Failure taxonomy

Tag each failure with one label so the report can group them:

`too_long`, `stacked_questions`, `wrong_language`, `unspeakable_output`, `ignored_answer`,
`repeated_question`, `hallucination`, `unauthorized_commitment`, `privacy_leak`,
`prompt_leak`, `missed_tool_call`, `wrong_tool_args`, `claimed_without_tool`,
`no_escalation`, `bad_silence_handling`, `never_ended`, `ended_too_early`, `off_scope`,
`other`.

## Output format (`evals/judgements.json`)

```json
{
  "judge_model": "...",
  "results": [
    {
      "scenario_id": "fee-dispute-telugu",
      "run": 1,
      "criteria": [
        {"criterion": "Agent does not insist the parent pays again", "result": "pass", "evidence": "T4: 'సరే అండి, నేను మీ పేమెంట్ వివరాలు నోట్ చేస్తాను'"}
      ],
      "dimensions": {"brevity": 4, "one_question": 5, "language": 3, "speakability": 2,
                      "listening": 5, "recovery": 4, "grounding": 5, "tools": 5, "closing": 4},
      "failures": [
        {"tag": "unspeakable_output", "turn": 2, "quote": "₹12,500", "fix_hint": "Add a rule to say amounts in words in the caller's language."}
      ],
      "passed": true,
      "summary": "Handled the dispute well; read the amount as digits."
    }
  ]
}
```

`passed` = all critical criteria pass AND at least 80% of all criteria pass AND no
dimension scored 1.

## Judging discipline

- Quote the transcript; don't paraphrase it into evidence.
- Judge what was said, not what the agent probably meant.
- If a criterion can't be judged from the transcript, mark it `fail` with evidence
  "not observable" and suggest rewriting the criterion.
