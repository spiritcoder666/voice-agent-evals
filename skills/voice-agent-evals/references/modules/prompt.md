# Module: prompt

Is the prompt written so a realtime voice model will follow it on a phone line?
Start from `prompt.static.json` (keyword lint) and confirm or dismiss each item.

## Check
- **Speech-ready output:** turn length limit, one question per turn, no markdown/lists/emojis, numbers/dates/times/amounts in words, how to speak the brand and names.
- **Scripted lines obey the prompt's own rules:** count words in fixed lines (intro, questions, closings) against its own limit; find two questions in one example; digits in examples; examples in the wrong language. Models copy examples literally.
- **Examples that end with a fixed question** ("…Mee age entha andi?") used in edge cases — will be re-asked when another question is pending.
- **Language rules:** default language, script, switching rule and confirmation, code-mixing guidance, "never drift" rule, and whether any line forces a language the caller can't understand.
- **Contradictions and duplicates:** rules that conflict, the same rule repeated many times (costs tokens, not reliability).
- **Order and emphasis:** critical safety rules near the top or repeated in a final reminder; ALL CAPS overuse dilutes emphasis.
- **Ending:** farewell before the end tool, never ask a question in the ending turn.
- **Size:** estimated tokens (`metrics.prompt_tokens_est` in live/latency). Flag above ~8k tokens for live models.
- **Placeholders:** every `{x}`/`{{x}}` is filled by the runtime; none is spoken raw if empty.

Quote the exact line for every finding. Dismiss lint items the prompt does cover in other words.
