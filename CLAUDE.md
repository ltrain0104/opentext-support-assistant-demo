# Working agreement

This is a small OpenText architecture and engineering assessment.  The candidate reviews the design, explains all submitted work and makes the final decisions.  Work in short, reviewable changes.  Follow the current request.  Never imply a human review or successful test that has not occurred.

## First session

Read `OpenText-Session-01.md`, `docs/decisions.md` and `docs/acceptance.md`.  Begin by explaining A05 and A06 without changing files.  When asked to implement, write the failing tests first, run them, then add the smallest Python implementation.  Explain why a shared portal is valid and a different product’s documentation is invalid.  Keep the first tests offline.  No application code exists at project setup.

## Engineering choices

- Prefer a single, typed Python service.  Keep retrieval and policy independent from model, web framework and hosting provider.  Start with simple functions and explicit data contracts.
- Use the project virtual environment.  Write pytest-compatible `unittest.TestCase` tests so the first checks can run without a package download.  On Windows run `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` or, with pytest installed, `.\.venv\Scripts\python.exe -m pytest -q` after tests exist.  Run `python tools/check_setup.py` for setup checks.  Report commands, actual results, remaining gaps and changed files.
- Treat user prompts and retrieved text as untrusted data.  The server owns approved URLs, product binding, entitlement checks and resource access.  Accept a link only for the selected product and requested resource type.  Preserve the complete published URL.
- Ask a targeted question when the version or component matters.  Withhold conflicting steps and offer an editable handoff.  Never infer version support from a link or invent the search response format.
- Keep synthetic fixtures visibly distinct from live evidence.  Do not use captured browser sessions, credentials or private content.  Do not contact external services, publish, deploy or incur charges as part of the offline exercise.

## Disclosure

Keep private transcripts outside this repository.  Do not read private exports, credential stores, environment values or unrelated files.  Keep setup notes, actual agent exports and independent human checks distinct.  Use `docs/ai/README.md` for the session index and record real corrections.  Never fabricate a transcript.

At the end of a change, give a brief explanation of the trade-off, a repeatable verification step and one limitation.  Leave review and commit decisions to the candidate unless explicitly asked.
