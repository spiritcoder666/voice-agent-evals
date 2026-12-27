# Changelog

All notable changes to voice-agent-evals. Versions follow [semantic versioning](https://semver.org);
the format follows [Keep a Changelog](https://keepachangelog.com).

## [1.3.0] - Unreleased

Everything worth checking before production, for any voice agent, and it asks before it judges.

### Added
- **Twilio classic import**: Sentences responses with optional transcript participant mapping,
  ordered turns, and defensive handling of offsets (assumed seconds, not independently verified).
  A channel missing from `participants` takes the remaining role.
- **Persona** `early-answerer`: a synthetic Hinglish scenario for clarifying premature answers.
- **Design review** (`references/design-review.md`, `evals/decisions.json`): quotes this agent's own
  choices and asks "is this intentional?", with options, pros and cons. Confirmed choices leave the
  verdict (critical findings never do); open high-stakes questions hold it at INCOMPLETE.
- **`wiring` module** (`check_wiring.py`): unauthenticated or unencrypted media sockets, barge-in that
  never clears the provider's buffer, call state shared between callers, blocking calls in async code,
  missing disconnect cleanup, Twilio stream query strings, hard-coded secrets (never printed), and
  turn-taking settings that Pipecat 1.x silently ignores. Python and JavaScript/TypeScript.
- **`platform` module** (`check_platform.py`): Vapi, Retell and ElevenLabs exports, with prompt extraction.
- **`operations` module** and a 25-line go/no-go list (`references/production-checklist.md`).
- **`score_stt.py`**: WER, CER and name/number accuracy by accent or noise group.
- **References**: dated, sourced provider and platform facts, calling rules by country, and what changes by agent type.
- `/voice-eval questions`, a symptom table, `--platform-config`, `--fail-on incomplete`; CI also runs on Windows.

- **Community files**: code of conduct, security policy (private vulnerability reporting), accessibility
  statement, citation file, issue forms (bug, wrong or missing finding, real-call failure, feature) and a
  pull request template.
- **Pull request automation** (works with GitHub's default `pull_request_target` block: unprivileged `pull_request`
  checks, then a `workflow_run` triage job that never runs PR code): labels from changed files, a Conventional Commits title check, a welcome note for
  first-time contributors, `/assign` and `/unassign` on issues, Dependabot for workflow actions, and test runs
  that cancel when a newer commit is pushed.
- **Sample report** (`examples/sample-report/`) from the bundled test bot, README badges, and a social preview image (`docs/assets/social-preview.png`).

### Changed
- **New verdict INCOMPLETE.** With no critical or high findings, a report is READY FOR PILOT only if intent,
  prompt, conversation and safety were judged. A clean scripts-only CI run is now INCOMPLETE; it still passes
  `--fail-on critical` and `high`.
- The prompt playbook works line by line from the agent's purpose. Keyword-lint misses are medium at most.
- Script-only scores are marked as such; modules with nothing to check are "skipped", not 100.

### Fixed
- A reviewer's re-graded severity was overwritten by the script's original finding.
- An empty evaluation produced READY FOR PILOT; it is now an error.
- False "no VAD" findings for LiveKit projects and prompt-only runs, and false short-pause findings on Pipecat 1.x.
- Scripts and tests on Windows with non-English text.

## [1.2.0] - 2026-12-27

Real calls in the loop, and the skill now connects to more harnesses.

### Added
- **Real call import** (`import_transcripts.py`): Vapi call objects and end-of-call reports, Retell
  calls (word timings, tool calls), LiveKit session history, OpenAI-style message lists (Pipecat
  context dumps), generic JSON and `Agent: / Caller:` text become standard transcripts with turn
  timing, tool calls and the end reason. Platform post-call data (Retell `call_analysis`, Vapi
  `analysis`) is written as records for the post-call check.
- **Replay regression suites** (`make_replay.py`): each real caller becomes a scenario replayed
  against a new prompt, `adaptive` or `strict`, checking the agent still reaches the same outcome.
  Supported by the in-harness simulation protocol, the caller subagent and `simulate.py`.
- **Timing from call logs** (`analyze_timing.py`): reply gaps from platform timestamps, split into
  plain replies and replies that waited on a tool; per-stage timing lines (STT, LLM, TTS, tool) with
  the slowest stage named; dead air in recordings matched to the tool call that caused it.
- **Outcome coverage** in the report: end reasons the prompt defines that no simulated or real call reached.
- **HTML report** (`build_report.py --html`, `html_report.py`): one self-contained page, no scripts or external assets.
- **Replay mode** for `/voice-eval replay <exports>`.
- **Harness adapters**: Codex plugin (`.codex-plugin/`, `.agents/plugins/`) and a Gemini CLI
  `/voice-eval` command (`.gemini/commands/`).
- **Personas**: Tanglish, Kanglish, Marathi, Bengali and Spanglish code-mixed callers.
- **Docs**: architecture, harness setup, getting started; `AGENTS.md`, `CONTRIBUTING.md`.
- **Release workflow**: pushing a `vX.Y.Z` tag creates the GitHub release with that version's notes from this file (`scripts/release_notes.py`).
- `SKILL.md` gains common rationalizations, red flags and a verification checklist for the evaluator.

### Changed
- `check_postcall.py` reads transcripts through the shared importer, so it accepts every supported format.
- `audit.py` runs timing analysis whenever `--transcripts` is given.
- The GitHub Action uploads the HTML report and takes an `artifact-name` input; a self-test workflow
  runs the action on the fixture bot (report, PR comment, outputs and the `fail-on` gate) on every change.

## [1.1.0] - 2026-12-27

### Added
- **GitHub Action** (`action.yml`, `examples/voice-agent-evals.yml`): static audit on pull requests,
  verdict as a PR comment and job summary, report artifact, fail on `critical` or `high`.
- **Post-call data check** (`check_postcall.py`, `audit.py --records`): compares each post-call
  record with its transcript. Flags a family member logged as a wrong number (critical), a callback
  time nobody said, a time said but not captured, enum values outside the schema, empty required
  fields and numbers never spoken. Keyword rules for English, Hindi, Telugu and Tamil.
- `build_report.py --fail-on critical|high|never` and `evals/summary.md` for CI.
- **Mono recording warning**: a finding plus a banner under the verdict, with how to get dual-channel recordings.
- **Personas**: changes their mind halfway, family member giving a callback time, asks to repeat a
  number, background noise or a second speaker.

### Fixed
- Prompt length lint counts estimated tokens (limit about 8k) instead of words, so long
  romanized-Indic prompts are no longer flagged early, and every lint finding carries real evidence.

## [1.0.0] - 2026-12-19

### Added
- Full evaluation, one module or all at once: intent, prompt, conversations, tools and post-call
  schema, cascaded pipelines, live speech-to-speech models, VAD and turn-taking, telephony, call
  recordings, safety and latency.
- Deterministic scripts: project scanner (AST, skips secrets), config rules, prompt lint, tool and
  schema cross-checks, recording measurements (PCM, μ-law, A-law), transcript checks, merged report with verdict.
- Swarm mode with module auditor, caller, agent-under-test and judge subagents; `/voice-eval`
  command; plugin marketplace metadata.
- Before/after comparison with `--baseline`.

## [0.1.0] - 2026-12-17

### Added
- Initial release: simulated-call testing of a voice agent prompt with code-mixed and Indian-language
  personas, an independent judge and a per-scenario report.

[1.3.0]: https://github.com/spiritcoder666/voice-agent-evals/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/spiritcoder666/voice-agent-evals/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/spiritcoder666/voice-agent-evals/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/spiritcoder666/voice-agent-evals/compare/v0.1.0...v1.0.0
[0.1.0]: https://github.com/spiritcoder666/voice-agent-evals/releases/tag/v0.1.0
