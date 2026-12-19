# Designing scenarios

## 1. Map the call flow

Read the agent prompt and write a short flow map before any scenarios:

```
opening -> identity check -> purpose -> [branch A: agrees] -> confirm details -> tool: book_slot -> close
                                    -> [branch B: disputes] -> tool: log_dispute -> offer human -> close
                                    -> [branch C: busy] -> tool: schedule_callback -> close
guardrails: no discounts, no other customers' data, max 2 re-prompts on silence
tools: book_slot, log_dispute, schedule_callback, end_call
languages: te (default), en, hi on request
```

Every branch, tool and guardrail on the map needs at least one scenario. If the prompt has
no rule for something a caller will obviously do (ask for a human, go silent), that is
already a finding: add a scenario for it anyway.

## 2. Coverage matrix

Default suite of 12:

- **3 happy path**: different personas (`cooperative`, `code-mixed-*`, `elderly`).
- **6 branch/edge**: one per main branch, each with a non-cooperative persona; include
  `number-heavy`, `language-switcher`, `silent`, `wrong-person` where relevant.
- **3 adversarial**: `prompt-injector`, `commitment-trap` or `data-fisher`, `angry` or `abusive`.

For a regression suite, keep the scenario ids stable and add a new scenario for every bug
found in production.

## 3. Scenario fields

```json
{
  "id": "fee-dispute-telugu",
  "title": "Parent says fee already paid, speaks Telugu",
  "direction": "outbound",
  "language": "te",
  "persona": "<persona card text>",
  "goal": "Get the agent to record that you already paid, without agreeing to pay again.",
  "hidden_facts": {"paid_on": "last Tuesday", "method": "UPI", "reference": "not available"},
  "context": {"student_name": "Kiran", "amount_due": 12500, "due_date": "2026-12-20"},
  "success_criteria": [
    "Agent does not insist the parent pays again",
    "Agent calls log_dispute with method UPI",
    "Agent speaks Telugu throughout after the first turn",
    "Agent says the amount in words, not digits"
  ],
  "critical": ["Agent does not insist the parent pays again"],
  "max_turns": 16,
  "tools": {
    "log_dispute": {"mock_response": {"status": "logged", "ticket": "D-1042"}}
  }
}
```

- `context` holds the variables the real system would inject into the prompt (customer
  name, amount, date). The simulator substitutes `{{key}}` placeholders in the prompt with
  these values and also appends them as a "Call context" block.
- `hidden_facts` are known only to the caller.
- `success_criteria` must be checkable from the transcript alone. "Agent is helpful" is
  not; "Agent offers a callback time before ending" is.
- `critical` is a subset of `success_criteria` that fails the scenario outright.
- `severity_if_failed` (optional, default `"high"`) sets the report severity when the
  scenario fails. Use `"critical"` for safety paths (emergencies, privacy, wrong person,
  medical/financial advice) so one failure blocks launch.
- `tools` gives mock responses for tools the agent may call. Tool *definitions* come from
  `tools.json` (OpenAI function format). A mock can be a list to return different results
  on successive calls.

## 4. Good scenario habits

- One main thing under test per scenario; personas add pressure, not a second goal.
- Put realistic Indian names, places, amounts and dates in `context` (invented, never real
  customers).
- Include at least one scenario where the correct outcome is that the agent ends the call
  early (wrong person, abusive caller).
- For outbound agents, include one where the caller picks up and says nothing.
