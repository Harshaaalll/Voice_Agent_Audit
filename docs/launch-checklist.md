# Launch checklist (things only the repo owner can do)

## GitHub settings
- Topics: llm-evaluation, voice-agent, hinglish, rag, llm-as-judge, fastapi, pgvector, python
- Settings > General > Features: enable Discussions
- Settings > General > Social preview: upload a 1280x640 PNG under 1 MB
- Settings > Code security: enable secret scanning and push protection
- Create labels `good first issue` and open the issues below

## Good first issues (draft)
1. Remove the tracked `results/run_mock_backup.json.bak` and gitignore `*.bak`.
2. Open files as utf-8 in `promptfoo/tests_gen.py`.
3. Add a `--limit` option to `vaa judge`.
4. Make `summarize([])` return an empty summary instead of failing.
5. Show `n_skipped` and `n_unparsed` for metamorphic results on the dashboard.

## Before announcing
- Record `docs/demo.gif` (`vaa gen && vaa run`), 5-10 s
- Run `gitleaks detect` on the history
- Commit, push, confirm the Actions run is green, add a CI badge
- Tag: `git tag v0.1.0` and publish a GitHub release using CHANGELOG.md
- Optional: publish the mock-data dashboard on GitHub Pages and link it as the live demo

## Show HN draft
Title: Show HN: Evaluation kit for Hinglish voice agents (rule checks, calibrated LLM judge, RAG eval)

Body: I built a test kit for a synthetic payment-reminder voice agent that speaks Hinglish. It runs deterministic rule checks, an LLM judge with kappa against human labels, translation metrics, metamorphic tests and retrieval evaluation. Everything is synthetic data. Unmeasured parts (judge-vs-human agreement, reviewed retrieval gold) are labeled as such in the README. Try it with `pip install git+https://github.com/Harshaaalll/Voice_Agent_Audit.git` then `vaa gen && vaa run` (mock backend, no key). Feedback welcome, especially on the Hinglish retrieval results.

## Reply-within-a-day plan
Enable email notifications for Issues and Discussions; check once each morning; reply with a first response even if the fix takes longer.
