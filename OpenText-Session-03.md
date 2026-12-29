# Session 3 | From a customer question to a verified answer

**Starting point**  Commit `23c0b3f` passed 194 offline tests per Python version.  The user confirmed Anthropic API access.  OpenText search authentication and the authorized response format remain unverified.  This document proposes the next exercise.  It is not a transcript or a test report.

## Demonstration

A customer asks “Where are the manuals for one of the Content Server add-ons?”  The assistant asks which product.  The customer answers “The mobile one.”  Return the exact APP0438 documentation link with the sign-in notice and the directory source.  Do not ask for a version or claim the linked content was read.

For a second conversation, try “Mobile lets me sign in but files will not open after the upgrade. Six people see E42.”  If the product is ambiguous, clarify it.  With no authorized search evidence, offer the verified resource plus a draft for support.  Explain what could not be checked.  Ask a version question only in a separate scenario with relevant version-sensitive evidence.  Let the user edit the draft.  No submission.

## Proposed design

1. **Browser**.  Serve one local HTML page and a small Python API from the same process.  Show the conversation, source links, sign-in requirements and an editable handoff when applicable.  Display model mode and search mode independently.  Provide a fresh conversation action.  Keep API keys and authoritative state on the server.  Use public or synthetic examples only.
2. **Interpretation**.  Start with configurable `claude-haiku-5-5` through Anthropic's Messages API.  Give the model the current message, minimal context for the pending question and the confirmed product names.  Request a constrained JSON result.  Permit only the fields of `ParsedIntent`.  Reject unexpected keys, wrong types, unsupported enum values and contradictory updates before applying state.  Leave unknown facts absent.  Handle refusal, incomplete output, timeout and missing credentials explicitly.  Do not advance the conversation on extraction failure.
3. **Application**.  Reuse `apply_intent` and the registry.  The application resolves the product, decides what to ask and renders verified links and drafts.  The model cannot set URLs, evidence flags, search status, entitlement or actions.  Keep the model call separate from retrieval.  Do not send private tickets, secrets, raw logs or retrieved article text to the extraction model.
4. **Sources**.  Label the current three-product directory snapshot with its observation date.  Cite the source product page from the recorded observations.  Do not claim live directory coverage.  Keep search at `NOT_ATTEMPTED` when unconfigured.  Represent denied, unavailable and empty results distinctly.  Use synthetic outcomes only in explicitly marked scenarios.  An authorized OpenText response is required to finish live search and A10.  No speculative authentication, browser session reuse or fabricated vendor fields.
5. **Evaluation**.  Run deterministic tests with a fake provider.  Keep model access opt-in and out of CI.  For an authorized run record the exact model, synthetic input case ID, expected and actual product, action, link correctness, time and token counts.  Compare with the existing exact-name lookup.  Use a stronger model only if it improves the observed misses enough to justify the cost.  Count correct clarifications and safe handoffs separately from resolved issues.

## First prompt for Claude Code

> Read CLAUDE.md, OpenText-Session-03.md, src/conversation.py, src/registry.py and docs/acceptance.md.  Trace the two examples in this brief from the browser through the existing policy.  Identify the smallest changes needed to get the first conversation working end to end with an Anthropic adapter and an explicit offline test double.  Explain how a follow-up like “the mobile one” preserves the original goal, how the server rejects invented products or links and what the user sees when search is unconfigured or the model fails.  Propose a minimal file list, a dependency choice and the first failing tests.  Separate the live API work still blocked by OpenText.  Stop after the design review.  Do not edit files, inspect credentials, call external APIs, commit or push.

## Implementation sequence after review

- Test the contract first.  Use the real policy and registry with a fake extractor.  Include malformed responses, a proposed URL, a wrong product, two isolated sessions, a lifecycle follow-up and an unconfigured search.  Verify exact URLs and the Mobile sign-in note.
- Add one provider adapter and one thin local browser interface.  Make the model name configurable.  Read `ANTHROPIC_API_KEY` only in the server runtime when live interpretation is enabled.  No key in source, screenshots, transcripts, browser requests or logs.  Never silently fall back to a simulated answer.
- Run the complete offline suite and workspace check.  Start a separate, explicitly enabled live-model evaluation using synthetic questions when authorized.  Keep real model results separate from simulated retrieval.  Revisit the directory integration and authenticated search mapping before claiming the assignment is complete.
- Capture the actual session and corrections using the [disclosure routine](docs/ai/README.md#capture-routine).  Record the candidate's decisions and remaining limitations.

## Design review and implementation guidance

These recommendations follow the first Claude Code review.  The candidate should review them before starting implementation.

### Decisions for the demo

| Question | Recommendation | Reason |
|---|---|---|
| What does “Mobile” mean? | On a first turn ask for the product.  Accept “the mobile one” only when the previous question and the known Content Server family make the choice unique. | The snapshot has three entries.  It cannot establish uniqueness across the full catalog. |
| Where does the search explanation belong? | Keep `NOT_ATTEMPTED` in policy.  The server presenter knows whether search is configured.  Show “Knowledge base search is not configured for this demo” for unresolved troubleshooting. | A routine link lookup needs no search.  A denied search and an empty result already have separate meanings. |
| Which credentials? | Explicit live mode with server-side `ANTHROPIC_API_KEY` only.  Fail clearly if missing.  No fallback to developer login or the scripted extractor. | A reviewer can tell which mode is running and reproduce it. |
| Which server? | FastAPI with Uvicorn on loopback, one worker and same-origin HTML, CSS and JavaScript.  Keep the policy and registry independent of the framework. | Typed request validation and testable routes justify the dependency for a service that will later be packaged.  A single worker keeps the in-memory session store consistent for the demo. |

### First implementation target

Prove the two conversations below through the real registry and policy with a scripted extractor before wiring up a browser or live model.  An offline success verifies orchestration.  Evaluation of the model's language understanding needs separate live runs.

1. **Manuals.** Start with an ambiguous request for manuals.  Verify that the captured goal survives “the mobile one” and returns the exact APP0438 documentation URL, sign-in notice and source product page.  Track the actual outstanding question on the server.  The current policy can ask for the product while `product_clarification_pending` is false.  A product-only reply must preserve the requested resource.  When an extracted resource contradicts the outstanding goal, ask the user to confirm a change.  Test both a spurious portal selection and an intentional switch to the portal.  A corrected goal must be possible.
2. **Troubleshooting.** Exercise initial ambiguity with both a null product and a tentative canonical name.  On `23c0b3f` only the null case retained the symptom, successful sign-in, E42 and six affected users.  Both should preserve validated issue facts until first identification.  A switch away from an already confirmed product must remain isolated.  Once the customer selects Mobile, return the verified resource and a safe handoff without asking for a version when evidence is unavailable.  Include the search explanation.  The current symptom category does not capture “after upgrade” separately.  Record this limitation.

### Integration boundaries

- Derive the supported candidate names from the registry.  Allow a null result for missing, ambiguous or out-of-scope products.  Do not force a guess.  An explicit unknown product must not fall back to the previous product.  Distinguish a valid uncertainty response from invalid provider output.  Reject an invented enum value or URL without changing state.  Normalize recognized names to their canonical form.  A known but incorrect product can pass schema validation.  Include that risk in the live evaluation.
- Provide the last clarification, the relevant confirmed goal and selected product as minimal, server-controlled context.  Extract only facts present in the new turn.  Validate all fields strictly, including true Booleans, integer counts, allowed values and contradictions.  Reuse the registry's verified resource links.  Expose the observed date and directory source from the fixture.  Use the exact product page recorded in Session 1 for attribution.  Keep source pages distinct from support destinations.
- Start with configurable `claude-haiku-5-5` and low effort for intent extraction.  Use the official Anthropic SDK with JSON schema output.  Handle refusal, truncation, timeout, invalid output and rate limits.  A failed turn leaves the previous state unchanged.  Show configured mode separately from the last request error.  Use bounded timeouts and retries.  Never log message bodies, keys, raw model replies or editable draft contents.
- Keep a random, expiring server-managed session per conversation.  Serialize turns per session, bound input and session sizes, verify local host and origin, require JSON on writes, and render text safely.  A reset invalidates the prior session.  Keep draft edits in the browser and offer no submission route.  Warn that live mode sends message text to Anthropic.  Use only synthetic examples.
- Keep existing standard-library tests runnable.  Pin dependencies in the project environment and add a separate CI check with the SDK and web dependencies installed.  Mock provider traffic there, including SDK error and response handling.  Keep CI free of credentials and live requests.  Test through the HTTP interface as well as the service.  Avoid importing optional dependencies into the existing core test path.

### Completion evidence

Report the failing tests before corrections, final counts, changed files, exact launch command, local URL, two browser walkthroughs and remaining gaps.  Include a model failure, two isolated sessions and a fresh conversation.  Keep synthetic retrieval outcomes visibly separate.  A09 and A12–A14 can be exercised with synthetic records now.  A10 and provider-specific mapping still need authorized OpenText access.  Do not claim these integrations from a successful scripted demo.

## References

[Python HTTP server limitations](https://docs.python.org/3/library/http.server.html) · [FastAPI request validation](https://fastapi.tiangolo.com/tutorial/body/) · [Claude Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview) · [Effort settings](https://platform.claude.com/docs/en/build-with-claude/effort)

[Model overview](https://platform.claude.com/docs/en/models/overview) · [Constrained JSON output](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) · [Pricing](https://platform.claude.com/docs/en/about-claude/pricing) · [OpenText product directory](https://my.opentext.com/support/products/) · [Assignment search endpoint](https://my.opentext.com/api/web/support/search-results?start=1&maxResults=5&text=*)
