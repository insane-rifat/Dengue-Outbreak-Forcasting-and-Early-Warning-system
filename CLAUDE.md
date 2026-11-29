# Rules for working on DengueWatch Bangladesh

- Never invent or fabricate a data value. Test data must be labelled SYNTHETIC and stay in tests.
- Missing is never zero. A missing report or week stays NULL / "missing" / incomplete.
- Never overwrite an original forecast or a revised figure; add a new version instead.
- Collection must be idempotent: running twice adds nothing.
- Never say a feature works without a passing test that can be rerun (`cd backend && python -m pytest -q`).
- Every tunable number goes in config/settings.toml.
- Ask the project owner before adding a dependency, changing the architecture, or changing public-facing text.
- Public text never claims causes ("because of rain") and always carries the decision-support disclaimer.
- The person is a student: explain changes in simple English (what, why, how to run, how to verify).
