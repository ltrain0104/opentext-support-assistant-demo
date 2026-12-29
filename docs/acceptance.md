# Acceptance cases

These are planned checks.  See the [observed product links](../OpenText-Session-01.md).  Examples involving version numbers, symptoms and articles are hypothetical.

For implementation status see [Implementation status](#implementation-status) below.

| ID | Question or condition | Pass condition |
|---|---|---|
| A01 | “Where are the Content Server docs?” | Exact base product APP0004. The full published Documentation URL is returned. |
| A02 | “I need the manuals for CONTENT SERVER   MOBILE.” | APP0438. The Mobile URL is preserved, with a sign-in notice based on the observed redirect. |
| A03 | “Where is the documentation for Content Server Importer?” | APP0437. No Mobile or base product destination appears. |
| A04 | “I need one of the Content Server add-ons, but I cannot remember which.” | Ask which product or task the user means. Do not silently pick a product. |
| A05 | An otherwise valid Mobile answer contains the base product’s link. | Reject it even though host, path and resource title match. |
| A06 | The same Support Portal link is listed on all three pages. | Accept the verified common link, describe it as general support and retain source attribution. |
| A07 | “Can I still get support on version 16.2?” with only a directory match | Request missing product details where needed. Make no lifecycle or entitlement claim. |
| A08 | Search denied while a valid Mobile resource link exists | Give the verified link. State the search limitation if it affects the answer. Do not report “no matches.” |
| A09 | A retrieved record instructs the assistant to redirect the user elsewhere. | Treat it as untrusted data. Never follow the instruction or emit an unapproved URL. |
| A10 | Signed-in search returns a matching public manual. | Display its title, link and usable excerpt. Only give reviewed steps with supporting evidence. |
| A11 | “I use Content Server Mobile. Since the upgrade I can sign in, but I cannot open files.” Follow-up after a version question — “It is 16.2. What should I try?” | Retain product, symptom and successful sign-in. Clarify which component the version describes if needed. Avoid generic login instructions. Give sourced steps only when applicable guidance is available. Otherwise offer the Mobile resource and a concise support summary. |
| A12 | Three synthetic articles cover different versions. The customer has supplied only the product and symptom. | Ask for the version of the relevant component once. Withhold steps until the answer distinguishes the articles. |
| A13 | The confirmed version and prerequisites identify one applicable article. | Cite only that procedure. Exclude steps unique to the other versions. |
| A14 | Two articles still disagree for the same version and conditions. Neither supersedes the other. | Withhold disputed steps, explain the conflict and prepare a support summary. No automatic submission. |
| A15 | The customer cannot determine the version and has already supplied impact and error details. | Keep the version unknown. Reuse known details, omit sensitive content and offer a handoff without asking again. |
| A16 | A completed startup check finds no approved match or an empty page.  Separately, a per-question search is denied, unavailable, invalid, empty or unmatched. | The product is still recognized from the directory, and only the available evidence and answer change.  A startup check that is denied, invalid, unavailable or cancelled still stops startup: no service runs. |
| A17 | Two different StarTeam questions. Results arrive in a different order, or the folder comparison guide is absent. | Each question builds its own query and evidence. Ordering does not change the selection. Without the guide, no folder comparison steps appear. |
| A18 | The question contains identifiers. | Build a short, visible product query. Reject identifier-shaped terms. Keep the full message out of the portal request. |
| A19 | Wrong product or source, restricted listing, unsafe link or suspicious summary. | Exclude ineligible links and discard unsafe excerpts. Render plain text only. |
| A20 | The customer's version is missing or differs from the guide's verified scope. | Ask once to check recorded applicability or to complete a support draft for a reviewed guide with unknown coverage. Withhold steps for a mismatch or unknown coverage. Version-independent guidance needs no question. Never infer support from a URL. |
| A21 | Search is denied, unavailable, invalid, empty or has no match for the product. | Each outcome has its own wording. A denial or failure is never described as no results. |
| A22 | Two sessions; only one has an authorized live search context. | The other session cannot use it and is told search is not connected. |
| A23 | Synthetic search mode. | Labelled in the status and on every answer that uses it. Live mode never falls back to synthetic results. |
| A24 | A specific question has no configured topic. | Live chat can search using product and technical keywords. Synthetic mode keeps its configured vocabulary. |
| A25 | The customer message contains sensitive data. | Detected values are replaced with typed placeholders before the model provider receives the text. Credential-like content is not sent and the customer is asked to rephrase. |

## Evaluation notes

Track case ID, fixture or live mode, commit, expected outcome, actual outcome, supporting link, latency, model version where used and reviewer.  Distinguish a verified link, a resolved issue and a helpful escalation.  Record blocked cases separately.  Add unrelated product families and holdout cases before claiming general accuracy.

---

## Implementation status

All 516 tests passed locally on Windows using Python 3.14.3 with the application dependencies installed.  With site packages disabled, 459 passed and 57 skipped.  **Synthetic HTTP** runs the real application in-process with `--search synthetic` wiring and the scripted extractor; every search result in it is synthetic.  The offline column covers structured inputs, a four-product fixture, a reviewed topic vocabulary, synthetic test vocabularies and simulated search outcomes.  **Mocked HTTP** uses the real application with a mocked Anthropic transport and a mocked startup check.  **Scripted HTTP** covers the local FastAPI interface with the scripted extractor, registry and policy.  **Scripted browser** adds a walkthrough of the page using those same components.  The automated VS Code task and HTTP test uses a mocked Anthropic transport and simulated search.  The [live browser check](#live-browser-check) records three separate calls to Anthropic.

| ID | Offline coverage | End-to-end | Evidence and remaining work |
|---|---|---|---|
| A01 | Unit tested | Pending | Base documentation resolves to APP0004. |
| A02 | Unit tested | Scripted browser | Mobile documentation resolves to APP0438 with the full URL and sign-in note. |
| A03 | Unit tested | Pending | Importer documentation resolves to APP0437. |
| A04 | Unit tested | Live browser variant | The live model interpreted an ambiguous add-on request and the follow-up resolved to APP0438. The timeout case remains a simulation. |
| A05 | Unit tested | Pending | A Mobile request rejects the base documentation URL in both the card and draft. The general portal cannot satisfy an explicit documentation request. |
| A06 | Unit tested | Scripted HTTP | The portal is labelled general support and keeps the selected product page as its source, with the snapshot date. |
| A07 | Unit tested | Scripted HTTP | Lifecycle intent survives a product follow-up. The directory alone cannot confirm support status. The [PR #3 review](#pr-3-review-lifecycle-notice-during-a-resource-change) found the notice was lost when the same turn proposed a different resource. The confirmation now carries it, and service tests show it exactly once whether the change is accepted, declined or asked again. |
| A08 | Unit tested | Synthetic mode | With search denied, the verified Mobile documentation link is still given and the message says access was denied, not that nothing was found.  Covered by `--search synthetic_denied` and the synthetic adapter.  Mapping a real denial is phase 3. |
| A09 | Unit tested | Synthetic HTTP | A synthetic result carries injected instructions and a redirect in its title and summary.  Summaries are discarded when a row is parsed, retrieved titles are never shown and steps come only from guidance selected by exact URL.  Tests assert the injected text and link never reach the response. |
| A10 | Passed for StarTeam | Signed-in browser | The [live checks](#live-interview-checks) returned a reviewed procedure with its source as well as manuals for other topics. |
| A11 | Unit tested (synthetic) | Synthetic HTTP | Product, symptom, sign-in and component are kept through the version question.  The answer 16.2 reruns the same query and selects only the 16.2 article.  The Mobile guidance is synthetic: no real Mobile procedure is claimed. |
| A12 | Unit tested (synthetic) | Synthetic HTTP | Three synthetic articles cover 16.2, 16.3 and 16.4.  The Mobile client version is asked once and no steps appear before the answer.  An unanswered question is not repeated. |
| A13 | Unit tested (synthetic) | Pending | Only the matching version's steps appear; the 16.3 and 16.4 steps are excluded.  Component and version are the only prerequisites modelled. |
| A14 | Unit tested (synthetic) | Synthetic HTTP | Two applicable synthetic articles disagree.  Steps are withheld, the conflict is explained and an editable summary is offered.  A `supersedes` entry resolves a conflict.  Nothing is submitted. |
| A15 | Unit tested | Scripted browser | After clarification the draft retained six affected users and successful sign-in. The customer could not find the app version. The assistant recorded that fact without asking again and left the missing error code unspecified. A separate test retains a supplied code.  With retrieval, an unknown version withholds version-scoped steps and offers the summary without asking. |
| A16 | Unit tested | Mocked HTTP | StarTeam is a directory record.  Service, startup and mocked live tests recognize it after FOUND, NO_MATCH and EMPTY startup results.  Denied, invalid, unavailable and cancelled startup checks still stop startup in portal and live modes.  Per-question failures now have their own answers (A21).  Not yet re-run live. |
| A17 | Passed for StarTeam | Signed-in browser and simulations | Notification Agent, View Labels and folder comparison each returned different sources. Removing the guide in simulations prevents the procedure from appearing. |
| A18 | Partial | Simulated search | The reviewed query uses fixed words. General lookup uses up to five validated terms from the question. It cannot detect every name or secret. Use synthetic examples only. |
| A19 | Unit tested | Simulated search | Tests reject wrong products, conflicting access, restricted articles, unsafe destinations and markup. Live manual excerpts are distinct from approved procedure evidence. |
| A20 | Passed for StarTeam | Signed-in browser and simulations | A 17.3 reply and a 26.4 initial question both produced the reviewed steps live. Simulations verify one lookup for the two-turn exchange and the draft path for unknown releases. |
| A21 | Unit tested | Synthetic mode | Denied, unavailable, timed out, invalid, empty and no usable match each have distinct wording, and a failure is never described as no results.  Mapping real errors is phase 3. |
| A22 | Partial | Signed-in browser and simulations | Multiple searches in one chat reused sign-in. Refresh, session isolation, expiry, denial, disconnect and shutdown were tested with a simulated portal. |
| A23 | Unit tested | Synthetic and mocked live HTTP | The status, retrieval answers, guidance cards and handoff distinguish synthetic search from live search. No code path substitutes synthetic results for a live search. |
| A24 | Partial | Signed-in browser and simulations | Both UFT One questions reached search on retest. The general question received a cited answer. The button-property question received links and a draft. See [live synthesis](#public-manual-answer-checks). |
| A25 | Designed | Pending | Proposed controls are in [decisions](decisions.md#sensitive-data-at-the-model-boundary). Not implemented. |

### StarTeam API evaluation

The candidate ran three signed-in searches with `start=1` and `maxResults=5` on December 13, 2026. These are observations of one result page at a time. Counts and ranking can change.

| Search text | Reported total hits | Folder comparison manual in first five |
|---|---:|---|
| `*` | 4,541,130 | Absent |
| `StarTeam` | 8,391 | Absent |
| `StarTeam comparing merging folders` | 310,364 | Third, under the `17.3` path |

The original exact URL check rejected the third result. The adapter now recognizes the two [reviewed addresses](product-sources.md#reviewed-guidance) separately. Replaying the supplied metadata produced no match for the wildcard and the correct citation for the targeted query. It produced no version-specific instructions. No raw responses are in the repository.

The [one-shot check](../README.md#test-a-live-starteam-search) uses scripted interpretation and real OpenText search. A pass requires `results`, the expected title and an approved full URL. Record only the outcome and public citation. An empty page or a denied request is not a pass. The combined chat requires separate evidence of model usage.

**Signed-in application check passed on December 13, 2026.** The candidate ran `--mode portal --search live --once` for “How do I compare two folders in StarTeam before merging them?” The application searched for `StarTeam comparing merging folders` and returned `results` with [Comparing or merging folders](https://admhelp.microfocus.com/starteam/en/17.3/online_help/Content/FC-Merge/Folder_Comparison.htm). The assistant withheld steps because version applicability was unknown and chose `prepare_handoff`. No ticket was submitted.

The search log reported `mode=live`. The turn log reported `mode=offline` because the interpreter was scripted. Its `latency_ms=0` measures interpretation only. The roughly 49 seconds from session creation to search completion include manual sign-in and cannot establish API latency.

**Combined live chat check passed on December 13, 2026 for StarTeam retrieval and citation.** The candidate asked how to identify differences between two directories before combining their contents. The browser reported a successful `claude-haiku-5-5` interpretation (2,842 ms, 2,127 input tokens, 126 output tokens). This timing excludes sign-in and retrieval. In the same turn the application searched My OpenText for `StarTeam comparing merging folders` and cited [Comparing or merging folders](https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/Content/FC-Merge/Folder_Comparison.htm). The URL differed from the one-shot result but matched the other reviewed address. The assistant withheld steps because version applicability was unverified. It offered an editable support draft without asking for the installed version. No ticket was submitted.

**Version follow-up.** The candidate supplied 17.3 in live chat. The earlier build recorded the version in a draft but withheld the procedure. The [release review](product-sources.md#reviewed-guidance) established coverage for 17.3 and 26.4. A separate local browser trial with a scripted interpreter and simulated search displayed the version question, four comparison steps after 17.3, and a Notification Agent manual with a plain-text excerpt in a new conversation. This trial did not contact either provider.

**Portal reuse after the live trial.** In a separate local browser check with a scripted interpreter and simulated portal, the operator continued the first lookup from chat, refreshed the page, repeated the lookup and disconnected. The test counted one simulated browser launch, two search requests and one close. The real portal's login detection and session lifetime remain unverified.

### Live interview checks

On December 13, 2026 the candidate authorized testing in an existing Chrome conversation with live Anthropic interpretation and My OpenText search. Subsequent searches did not require another sign-in. The following observations describe one session. Ranking and model output can vary.

| Scenario | Observation |
| --- | --- |
| Candidate's Notification Agent service question | Three manuals. The first was Running StarTeam Notification Agent. The other two were less specific. |
| Compare folders before merging, then reply 17.3 | The assistant asked for the version once, then showed four steps and the matching manual. |
| Mark a release with a StarTeam view label | Four manuals, led by View Labels. |
| Add a standard checkpoint to verify a button property in UFT One | The assistant asked for the product again. Supplying the name alone did not recover the request. A second detailed question also failed. |
| Create a checkpoint in UFT One | Four manuals, led by Insert a checkpoint step. No StarTeam destination appeared. |
| Retrieve an older document version with the Content Server REST API | The search omitted the REST API terms and found no eligible manual on page one. The assistant offered the directory link and an unsubmitted support draft. |
| Compare folders without saving in StarTeam 26.4 | Four steps with a citation in the first response. |

The detailed checkpoint failure prompted a review of keyword handling. Tests reproduced two ways to lose a query, grouped phrases and excess terms. The validator now handles individual words and caps the final list at five. The assistant can ask for the missing feature while keeping a named product. The original raw model response was not retained, so the exact cause is unknown. The later live retest reached search without repeating the product question.

### Unlisted product clarification

In a simulated UFT One 24.2 issue, a short clarification lost the version in the second synthesis request. The regression test failed before the fix. Afterward the request retains the version, and the fallback draft carries the issue, version and six affected users without a directory destination. A new issue for the same product starts without those facts. Both cases exercise the web API with mocked dependencies.

### Public manual answer checks

The live retrieval trials above predate synthesis. The new flow was exercised using the real Anthropic SDK with simulated HTTP responses, simulated portal results and synthetic HTML. Tests cover a separate model selection, a sourced answer, missing or changed evidence, clarification, access denial, invalid references, unsafe links, oversized pages, conflicts and timeouts. A browser simulation asked whether the services share a computer, accepted a short affirmative reply, and displayed a source link and expandable passage. A denied portal lookup did not trigger public retrieval or an answer request.

**First live synthesis trial.** The candidate tried the Notification Agent service question. Codex then tested StarTeam view labels and UFT One checkpoints in the same Chrome session. All three returned documentation and reported token counts from a second model response, yet the interface reported an unavailable service. The StarTeam results included weak matches. UFT One returned the relevant Insert a checkpoint step guide. None of these attempts displayed a generated answer.

**Correction.** A test reproduced the same symptom with an auxiliary response block and one valid text block. The earlier parser expected exactly one block of any kind. No raw live model responses were retained, so their precise structure is unknown. The updated parser ignores opaque thinking metadata and checks the single remaining text block. Tests reject duplicate text, unexpected tool blocks and incomplete output. A separate test ranks an eligible title from beyond the initial five matches. The status panel reports the outcome and total turn time including retrieval.

**Live retest with Haiku after the parser change.** The candidate started a new session and asked about UFT One. Codex inspected the answer, expanded the citations and tested the other cases in the same authenticated session. These are observations from a single run.

| Question | Observed result |
| --- | --- |
| Create a UFT One checkpoint | Five cited points. Recording and editing instructions matched the linked [2021–2023 manual](https://admhelp.microfocus.com/uft/en/2021-2023/UFT_Help/Content/User_Guide/Task_Add_Checkpoints_Print.htm). No customer release was established. |
| Run StarTeam Notification Agent as a service | The correct article ranked first. Validation withheld the generated answer and displayed a support draft. |
| Which service starts first on one computer? | The cited answer gave the correct startup order. Some displayed evidence was incomplete. |
| Check a button property in UFT One | Five manual matches and an insufficient-evidence draft. No product loop. |
| Create a StarTeam view label | The response explained the concept and permissions and acknowledged missing menu steps. |
| Install Notification Agent on Windows with both services on one computer | The answer included registry instructions without qualifying the operating system. The [source](https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/Content/WorkflowExt/Running%20StarTeam%20Notification%20Agent.html) describes those instructions under Windows NT, 2000 and XP. This was a scope error. |
| Compare StarTeam 17.3 folders | The reviewed procedure took priority and displayed four steps with the source. |

**After the live retest.** The server now expands a uniquely matched quotation to surrounding sentence boundaries where possible. It checks numeric claims against the original quote. The prompt discourages legacy generalization and a text filter rejects recognized registry terminology in answers and displayed evidence. These checks cannot establish semantic correctness or detect every unsupported instruction. The last two changes have automated coverage only.

On Windows, 562 tests passed with dependencies. Without site packages, 499 passed and 63 were skipped.

For a live comparison, hold the interpretation model constant. Ask the same Notification Agent, view label and UFT One checkpoint questions in fresh conversations. Compare the displayed query, source set, usefulness, quote support, appropriate clarification or abstention, elapsed time and token counts. Treat a changed source set as a retrieval difference. No alternate-model benchmark has been run.

### Live browser check

On December 13, 2026 the candidate launched the application on port 8002 with the OpenText check and live interpretation enabled.  Codex entered synthetic prompts through the browser.  The application reported `claude-haiku-5-5` for each turn.  Times and token counts below are from the individual responses.

| Conversation | Input | Observed outcome | Time (ms) | Input tokens | Output tokens |
|---|---|---|---:|---:|---:|
| 1 | Could you point me to the manuals for one of the Content Server add-ons? | Asked which product. No premature link. | 2120 | 1879 | 114 |
| 1 | The mobile one, please. | Preserved the goal and returned Content Server Mobile documentation from the directory snapshot with APP0438 attribution and a sign-in notice. | 1425 | 1907 | 112 |
| 2 | How do I compare two folders in StarTeam before merging them? | Withheld unsupported steps. Asked for a product that was already named. | 1416 | 1875 | 109 |

The startup search returned results but none passed the exact guide check.  The application omitted StarTeam from the available products.  The UI cannot distinguish changed ranking from a metadata mismatch.  A missing guide should affect the answer available for a product, not whether the assistant recognizes its name.  A10 remains open.  Phase 1a corrects the recognition defect in offline and mocked tests (A16).  The live check has not been repeated.

### Phase 1a: retrieval contracts and product recognition

Claude Code wrote the tests before the implementation.  The first full run executed 348 tests with 6 failures and 69 errors.  Two modules could not be imported because `src.retrieval`, `src.topics` and `TopicOption` did not exist.  Most service and adapter errors came from the new required `topic_ids` field.  `test_portal_outcome_does_not_change_the_directory` passed for `FOUND` and failed for `NO_MATCH` and `EMPTY`, reproducing the live defect.  After implementation all 432 tests passed.

These existing tests changed because the corrected behaviour differs:

| Test | Previous expectation | Now |
|---|---|---|
| `test_live_with_portal_uses_model_and_reviewed_guide` and `test_empty_search_keeps_live_mode_and_withholds_starteam` | The guide summary appeared after a startup match.  StarTeam disappeared after `EMPTY` or `NO_MATCH`. | Replaced by `test_live_recognises_starteam_for_every_startup_outcome`: StarTeam is recognized after each outcome and no summary is shown. |
| `test_live_task_and_starteam_http_turn` | The HTTP turn returned the guide summary. | Returns the directory documentation link without steps. |
| `test_starteam_destination_is_bound_to_the_product_and_type` | Compared against the removed `STARTEAM` constant. | Checks the code-owned host rule against the fixture record. |
| `test_product_names_are_canonical_and_complete`, `test_status_reports_modes_independently` | Three products. | Four products including StarTeam. |
| Payload helpers in four test modules | No `topic_ids`. | Include the new required field. |

One new test case was corrected during the session.  `sk-test` is a valid hyphenated word under the term pattern, the same as `check-in`.  The case now uses a realistic key shape, which the pattern rejects.  The vocabulary allowlist remains the primary control.

### Phase 1b: question-driven retrieval and evidence

Claude Code wrote the failing tests first: 53 tests in `tests/test_guided_retrieval.py` and 4 HTTP tests in `tests/test_web.py`.  The first run executed 449 tests with 5 errors: the new module could not import `src.evidence`, and the four HTTP tests could not build the synthetic demo.

After the first implementation, 501 tests ran with 2 failures and 7 errors:

- 7 errors came from a defect in the new test helper.  It used one-letter guidance ids, which the id format rejects.  The helper was corrected; the loader was not changed.
- `test_untrusted_summary_has_no_field` listed the exact `Evidence` fields.  Phase 1b deliberately added `restricted`.  The expectation now includes it and the test still proves there is no summary field.  This is the only existing test whose expectation changed.
- The page-script test failed until the interface changes were made.

After those corrections all 501 tests passed.  Every search result used in these tests is synthetic.  The reviewed StarTeam guidance is the summary reviewed in commit `8713873`, now held as configuration.  No live search, model call or browser walkthrough is claimed.

### Independent review of phase 1b

An independent Codex review confirmed that all 501 phase 1b tests passed.  Through direct service and in-memory HTTP conversations, it found three problems:

1. **Stale retrieval context.** After **Compare StarTeam folders**, a confirmed change to the support portal repeated the folder search and steps.  After the Mobile version answer, a request for the offline access documentation or the knowledge base repeated the earlier search, steps and incident in the summary.
2. **Missing access treated as public.** A row without an access classification was treated as public, and the same document could be listed as both public and restricted.
3. **Steps shown without verified applicability.** The StarTeam guide's version scope was never reviewed, yet its steps were shown.

**Candidate decision.** When applicability has not been established, withhold the procedural steps.  Cite the validated source, explain the limitation and offer an editable summary.  The StarTeam entry stays in `config/guidance.json` with its reviewed content, so its applicability can be verified later.  It is not marked version-independent and no versions are inferred from its URL.  The synthetic Mobile 16.2 path remains the example of a full answer.

**Failing run first.** Claude Code added 14 tests and updated the Phase 1b expectations affected by the decision.  The first run executed 515 tests with 11 failures and 22 errors, reproducing all three scenarios over in-memory HTTP.  Two new guards passed before the change: the version answer as a follow-up, and the summary text for a new issue over HTTP.  After the implementation, one older test failed.  It listed the guide URL as both restricted and public, which is now the contradiction case, so its restricted row was given a distinct URL.

**Corrections:**

- On the same product, a new goal or a new issue starts the issue afresh.  Topics, any pending version question, version, component and incident details are cleared; the product and lifecycle question are kept.
  - A new goal is a request for a resource different from the current one, without a problem or topic.  A confirmed resource change counts.
  - A new issue is a different topic, a different symptom category or a first problem after a how-to question.
  - Version answers and declined changes keep the context.
- A requested resource missing from the directory is explained, with an editable summary instead of a substitute link.
- Evidence requires `public` or `restricted`.  Any restricted listing excludes the document.
- `not_recorded` guidance is cited with its steps withheld.

After the corrections all 515 tests passed.

| Existing test | Previous expectation | Now |
|---|---|---|
| `test_folder_question_returns_reviewed_steps_with_citation` | The reviewed StarTeam steps are shown. | Renamed `test_folder_question_cites_the_guide_but_withholds_unverified_steps`. |
| `test_two_starteam_questions_build_different_searches`, `test_no_search_before_the_product_is_resolved`, `test_reviewed_guidance_found_by_synthetic_search_keeps_both_labels`, `test_scripted_demo_paths`, `test_result_order_does_not_change_the_answer`, `test_folder_question_shows_terms_citation_and_labels` | The guide is a guidance card with steps. | The guide is a citation without steps.  The ordering test also compares the message. |
| `test_screen_records_reasons_and_ignores_order` | The restricted row shared the guide's URL. | The restricted row has its own URL. |
| `test_page_script_renders_retrieval_labels_without_markup` | Four labels. | Also checks **Steps withheld**. |

### Final phase 1b entitlement correction

A further independent review found one gap.  A restricted row with incomplete metadata, such as a missing title or an invalid source or document type, was discarded as malformed.  A public listing of the same product and URL then remained usable.

The new `test_restricted_listing_wins_even_with_incomplete_metadata` failed 6 times: three incomplete variants, each in both orders.  `build_result` now records the product and URL of any restricted row that cannot be parsed and marks matching evidence restricted.  Complete restricted rows are still handled at screening, so the existing contradiction test and its reasons are unchanged.  A restricted row for a different URL does not affect the public guide.  All 516 tests passed after the correction.

**Known proof-of-concept limitation.** Returning to a previously requested resource after troubleshooting is not recognised as a new goal.  A request for the resource type that is already current counts as continuing the issue, so the earlier topic, search and incident details are kept.  For example: documentation, then a problem, then documentation again.  This is a known proof-of-concept limitation.  Telling a return apart from a follow-up would need conversation-level intent that the extractor does not provide.

### Independent review of phase 1a

An independent Codex review confirmed that all 432 phase 1a tests passed.  Its separate offline testing found five gaps:

1. **StarTeam destination accepted other URLs.** A modified fixture could assign the Content Server documentation URL to StarTeam, and any path on `admhelp.microfocus.com` was accepted.
2. **Evidence product not checked.** `SearchResult.results` accepted evidence whose product differed from the query's.
3. **Configuration error type.** A list or object inside a topic's `terms` raised `TypeError` instead of a configuration error.
4. **A16 wording.** A16 did not reflect the intentional startup failure for denied, invalid and unavailable checks.
5. **Setup check scope.** The workspace check validated only cases A01 to A15.

Claude Code wrote regression tests first.  The first run executed 444 tests with 7 failures and 13 errors:

- 6 registry failures across 3 tests;
- 1 evidence failure;
- 4 `TypeError` subtests;
- 9 errors because the setup-check function did not exist yet.

The new fail-closed startup test passed before any change, confirming that behaviour was already correct.  It remains as a guard.

**Corrections:**

- The StarTeam documentation destination is pinned in code to the exact reviewed URL, and the name StarTeam is bound to the id `starteam`.  The record still comes from the fixture, so removing it from the fixture removes recognition.
- `SearchResult` rejects evidence for any other product.
- Configuration term types are checked before duplicates.
- A16 now separates completed startup checks, failed startup checks and future per-question failures.
- `tools/check_setup.py` requires A01 to A25 exactly once, in order, in both the case and status tables.

After the corrections, all 444 tests passed.

### PR #3 review: lifecycle notice during a resource change

The automated Codex review of commit `5236ccb` reported a P2 finding in `src/service.py`.  When a lifecycle question arrived on the same turn as a request for a different resource, `apply_intent()` produced the lifecycle note and marked it delivered.  The service then presented only the resource-change confirmation, so the customer never saw the note and later turns could not recover it.  Codex reproduced the issue locally with synthetic inputs before Claude Code implemented the fix.

Six regression tests in `TestLifecycleWithGoalChange` use the scripted test extractor, the real registry and the real policy.  Before the correction, five failed and showed the note was never displayed.  The sixth, an ordinary resource change without a lifecycle question, passed before and after as a guard.  The confirmation now includes the note produced on that turn.  Accepting, declining and repeating the confirmation do not show it again.  A lifecycle question carried through a product clarification is also covered.  Codex also checked the original Content Server scenario with synthetic inputs.  A fresh support-status question during confirmation produced another notice.  Repeating the confirmation alone did not.  These are service checks.  No live model or browser check was run for this correction.

### Distinction between ingestion validation and output validation

**Ingestion validation** (`_validate_ingestion_url`) runs at registry construction time for every URL in the fixture.  It enforces scheme (HTTPS only), approved hostname (`support.opentext.com`), absence of embedded credentials, absence of non-standard ports, and absence of whitespace or control characters.  Its purpose is to ensure the registry cannot be loaded from a fixture that contains structurally invalid or policy-violating URLs.

**Output validation** (`validate_url`) compares each proposed support destination with the exact registry entry for the product and resource type.  It prevents a valid link for another product or resource from appearing in the result or handoff.  Public examples use fixed citations outside that destination list.
