# Session 4 | From a startup check to a customer question

This proposed brief was prepared with Codex.  Keep the actual Claude Code conversation separately.  Preserve the candidate's own decisions, including any disagreement with this plan.

## Start with a review

Read CLAUDE.md, docs/acceptance.md, docs/product-sources.md and the current working tree including relevant untracked project files.  Leave existing edits intact.  Do not open private exports, secrets or browser data.  Do not commit, publish, submit a ticket or call a paid model.

Trace “How do I compare two folders in StarTeam before merging them?” through the current app.  Identify which parts come from a real request, a checked-in directory record, model interpretation, keyword matching and a reviewed answer.  Explain why port 8001 rejected this question.  Check what happens if StarTeam disappears from the first five search results, the product is ambiguous or a customer asks about a different version.

Before editing, recommend the smallest change that makes retrieval depend on the confirmed question.  Compare a short-lived, user-authorized search with a bounded snapshot.  Explain authentication, session isolation, concurrency, data sent to each provider, cost and when to withhold an answer.  Ask me to choose the trade-off that matters most.

## Evidence already available

- The assignment names the [product directory](https://my.opentext.com/support/products/) and [search request](https://my.opentext.com/api/web/support/search-results?start=1&maxResults=5&text=*).  The signed-in startup check found the StarTeam manual.  The guide opened separately.  A Knowledge article required additional entitlement.
- Codex implemented the combined launch.  Read the [live browser results](docs/acceptance.md#live-browser-check).  Three Anthropic calls succeeded.  The second OpenText startup returned results without an approved match.  The app then asked which product the customer meant even though they explicitly named StarTeam.  Reproduce this with a failing offline test.  Keep product recognition independent of guide availability and withhold unsupported instructions.
- The approved article text is summarized locally.  The current app performs no new OpenText search after startup.  The visible model status alone cannot verify a successful API call.

## Proposed implementation after discussion

1. Write a failing offline test that can distinguish two different questions about the same product.  Change the result order and remove the expected guide.  A fixed first page or a hardcoded answer should fail this test.
2. Build a narrow read-only search adapter and a synthetic version for CI.  Verify query semantics before relying on them.  Keep the endpoint server-controlled and send only approved product and topic terms.  Never pass a raw incident, secret, browser token or unrestricted URL to the search tool.
3. Bind evidence to the confirmed product, topic and applicable version.  Include a real citation for supported claims.  Treat summaries and HTML as untrusted.  Ask a targeted follow-up when needed.  Withhold unsupported steps and offer an editable draft for unresolved issues.
4. Exercise denied access, empty results, conflicting versions, another product's manual, malicious result text, timeout and isolation between two sessions.  Prove one session cannot inherit the other user's access.  Keep ordinary offline startup independent of credentials and network.
5. List the exact files changed, tests run, failures, fixes and open gaps.  Record model usage, elapsed time and the origin of each answer separately for any authorized live evaluation.  Update A10 only if its stated criteria are met.

## Capture

Use a separate terminal for application startup and hidden key entry.  In the Claude Code terminal use `/export` to save a private copy outside the repository after the review and again after implementation.  Use distinct filenames.  Compare the exports against the visible exchange.  Redact copies before sharing and identify any missing output.  Preserve the separate Codex exchange.  A summary or this brief cannot substitute for the actual session.
