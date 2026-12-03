# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Run it locally
```
git clone https://github.com/Harshaaalll/Voice_Agent_Audit.git
cd Voice_Agent_Audit
pip install -e ".[dev]"
vaa gen --n 120 && vaa run      # mock backend, no API key needed
```

## Run the tests
```
pytest tests/test_checks_robust.py        # run per file
```
On machines with little RAM the whole suite in one process can hang (`tests/test_policychecks_adversarial.py` has a slow fuzz test). CI runs `pytest -q` on the full suite.

## Open a pull request
1. Branch from `main`, make one change, add or update tests.
2. Confirm the relevant tests pass.
3. Describe what changed and why. Label any numbers as mock-backend or unreviewed.

Do not commit secrets (`.env` is gitignored). Everything in `data/` is synthetic.

## Reporting issues
Use the issue templates. Questions go in GitHub Discussions. I aim to reply to new issues within a day (best effort, one maintainer).
