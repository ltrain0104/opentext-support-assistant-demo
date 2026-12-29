# Session 2 | Clarify the problem and prepare a support handoff

**Starting point** · The offline registry at `02da459` resolves verified links for three products.  The first 73 tests cover that registry.  Authorized article retrieval, natural language interpretation and model evaluation remain separate deliverables.

**Candidate decision to review** · Let a model propose the customer's intent and relevant details.  Keep product selection, link validation, evidence checks and handoff policy in application code.  Exercise the policy with structured test inputs before connecting a model.  The assistant should ask a question only when the answer can change its next action.

## First prompt for Claude Code

> Read CLAUDE.md, docs/acceptance.md, docs/decisions.md and src/registry.py.  Walk through the two examples below.  Propose the smallest typed request, per-conversation state and response needed to decide whether to clarify, return a verified resource or prepare an editable handoff.  Identify which decisions belong to application code and which could use a model.  Explain how denied search differs from an empty result.  List the first failing tests you would write and one trade-off.  Stop for review before editing files or running implementation commands.

## Examples to reason through

1. **Ambiguous product**.  “I need one of the Content Server add-ons, but I cannot remember which.”  Ask about the product or task.  Do not pick the base product by matching a substring.  If the customer then identifies Content Server Mobile and wants its manuals, return the exact APP0438 documentation link and sign-in notice.  A version question would add no value here.
2. **Unresolved issue**.  “Since upgrading Content Server Mobile I can sign in, but I cannot open files.”  Assume synthetic evidence differs by client version.  Ask which Mobile client version is installed.  If the customer says “I cannot find it.  Six users are affected and the error is E42,” preserve the known facts, leave the version unknown and offer a handoff.  Do not repeat the version question, give login instructions or claim a ticket was submitted.  If impact or troubleshooting history is missing, invite the customer to add it without blocking the handoff.

## Implementation prompt after design review

> Write the failing tests first and show the failure.  Then implement the smallest offline Python conversation policy that satisfies the reviewed examples.  Use unittest and the existing registry.  Use structured inputs and synthetic search outcomes, without inventing an OpenText response schema.  Keep state separate for each conversation.  On a product change discard incompatible version and evidence.  Ask for the component when a version alone is ambiguous.  Never infer support entitlement from a directory entry.  Distinguish denied search from a successful search with no matches.  Provide only a verified product resource when available.  Withhold unsupported steps.  Prepare an editable draft using only relevant, safe details.  Exclude secrets and raw logs.  Never submit a ticket.  Report the commands, observed failures, final results, changes and remaining gaps.  Run workspace validation and the full offline suite.  Leave the existing review documents intact.  Do not commit, push, use credentials, call external services or deploy.

## Review checks

| Case | Evidence to inspect |
|---|---|
| A04, A02 | Clarification precedes selection.  The follow-up resolves Mobile and preserves the full URL and access note. |
| A07, A08 | A version alone cannot establish entitlement.  A denied search never becomes a claim of zero matches. |
| A11, A12, A15 | Ask only a useful question.  Retain the successful sign-in, symptom, error and impact.  Unknown version remains unknown. |
| Isolation | A second conversation starts empty.  Switching products clears incompatible details.  A synthetic secret in pasted text stays out of the draft. |

Record which checks use structured inputs.  Leave end-to-end language understanding unverified until exercised with user text.  Keep live A10 blocked until an approved response is available.  Test procedure selection and conflicting evidence in A13 and A14 separately.

**Disclosure** · Preserve the actual prompts, responses, failed runs and corrections following the [capture routine](docs/ai/README.md#capture-routine).  Keep raw exports outside Git.  This plan does not establish that an implementation or review took place.

## Review recommendations for implementation

These recommendations follow Claude Code's design response on December 12, 2026.  They refine the implementation prompt above and are pending candidate approval.  Keep the work offline and use tests with structured inputs.  The examples below describe expected behavior.

### Decide what to do with each turn

- Separate the customer's goal (resource lookup, troubleshooting, lifecycle question or handoff) from the request for a specific resource.  A follow-up may supply only a new fact.  Preserve other facts for the same issue, including an explicit false value.
- Resolve only an unambiguous, explicitly identified product through the registry.  A valid name extracted from an ambiguous phrase can still be wrong.  Test a candidate of Content Server accompanied by an ambiguity signal.  Ask for clarification and return no product link.  Real language extraction needs separate evaluation.
- For a confirmed change of product, clear the previous issue's version, component, pending questions, resource choice, symptom, sign-in status, error, impact, troubleshooting history, retrieved evidence and draft.  Then apply facts supplied for the new product in the same turn.  Reuse prior facts only if reconfirmed.  If a change is ambiguous, clarify before using either product's evidence.  Isolate conversations.

### Use evidence to decide whether to ask

- The search adapter supplies one of `NOT_ATTEMPTED`, `DENIED`, `UNAVAILABLE`, `NO_MATCHES` or `RESULTS`.  Denial requires an explicit access refusal.  Use unavailable for timeouts or unusable responses.  Only a successful empty search supports saying this search returned no matches.  The model cannot set this outcome.
- Keep the search outcome separate from the applicability of the evidence.  Use a minimal synthetic signal for whether relevant results depend on a specific component's version.  Bind evidence to the current product and issue.  Discard stale evidence.  Results alone cannot justify a procedure.
- Ask for a version only if it changes the next decision.  Track the component and pending question.  Distinguish a missing update, a supplied value and an explicit inability to provide it.  Do not overwrite a known version on an unrelated turn.  Avoid repeat questions and leave room for the customer to supply the version later.  Clarify an ambiguous component only when necessary.  A directory entry cannot prove lifecycle status or entitlement.
- If the issue remains unresolved, offer a verified resource alongside an editable handoff where appropriate.  Retain the sign-in note.  The application controls final links and draft contents.  Use allowlisted structured fields, bounded validated values and safe summaries of reported facts.  Omit unsafe or uncertain text, including secrets, internal links, personal details and raw logs.  Do not copy a free-text symptom verbatim.  Never submit a ticket.

### Additional regression cases

| Starting point and turn | Expected result |
|---|---|
| Client version is pending.  “Six users are affected.” | Update impact, keep the pending question and avoid repeating it.  Do not infer inability. |
| Same starting point.  “I cannot find it.  Six users are affected.  E42.” | Mark the client version unknown.  Offer the Mobile link with its access note and a safe draft that retains working sign-in, symptom, impact and E42. |
| The customer later supplies the Mobile client version. | Accept the new fact and reassess applicable evidence without reusing a stale draft. |
| Search times out, is denied or completes with zero hits. | Produce distinct outcomes.  No version question based solely on the presence of a symptom.  Only the final case permits a no-matches message. |
| The customer switches from Mobile to Importer and gives a new error code. | Keep the new code.  Exclude the old issue, evidence and Mobile URL. |
| A draft input contains a synthetic token or internal link in a symptom or impact field. | Exclude the sensitive value from all customer-visible output.  Keep independently validated facts. |

Show the first failing tests, then the full suite and workspace check.  Report which branches were simulated, what remains unverified and any deviations.  Keep the implementation small.  No live calls, model integration, persistence, ticket creation, commits or pushes in this step.

## Independent review of the first implementation

On December 12, 2026 Codex ran the 119 repository tests and the workspace check successfully.  Separate local probes of `apply_intent` passed 7 controls and failed 13 targeted checks.  They used synthetic inputs on the uncommitted conversation branch.  These checks deliberately exercise edge cases.  They do not estimate customer success rates.

The seven controls covered initial ambiguity, Mobile manuals with a sign-in notice, an explicit switch to Importer, a denied search with no stale evidence, a component-specific question, an explicitly unavailable version and a later version correction.

### Reproduce before correcting

Use the public conversation API and the existing fixture.  Pass the returned state to the next turn.  Supply search outcomes through the test harness.  Each case starts independently.

| Check | Input and observed failure | Required behavior |
|---|---|---|
| P1, P2 | Ask for Mobile manuals. Then name Content Server with `is_ambiguous=True` (P1) or an unregistered product (P2). Both returned the Mobile link. | Clarify with no link or draft. Keep the old issue separate until the customer confirms a product. A turn with no new product mention is an ordinary follow-up unless clarification is pending. |
| P3 | Request documentation with no product. Answer the product question with only Content Server Mobile. The response switched to the common portal. | Preserve the request and return the exact Mobile documentation URL and access note. |
| P4 | Supply a symptom, successful sign-in and E42 before identifying the product. Reply with Mobile. All three facts disappeared. | Distinguish first identification from a confirmed product change. Preserve facts for the same issue. |
| E1, E2, E3 | Start with Mobile troubleshooting and a version-sensitive result. Replace the outcome with DENIED, UNAVAILABLE or NO_MATCHES while the old sensitivity flag remains true. Each triggered a version question. | Only current, relevant RESULTS may trigger this question. Supply the appropriate search note and verified resource. Never claim zero matches after a failure. |
| V1 | Supply Mobile client 16.2, then change the component to server without a version. The server inherited 16.2. | Keep version and evidence bound to the original component or invalidate them. |
| V2 | Supply 16.2 then explicitly report the version unavailable. The draft held both 16.2 and an unavailable flag. | Resolve conflicting updates consistently. Clarify if necessary. Never represent the same component as both known and unknown. |
| S1, S2 | Use `https://private.example.invalid` as a version in a troubleshooting handoff (S1) or a component with version-sensitive results (S2). It appeared in the draft or question. | Validate before storage and display. Use recognized component labels and bounded version formats. Fall back to safe generic wording. |
| S3, S4 | Impact containing `Contact user@example.invalid` (S3) and error code E42 followed by a newline (S4) reached the draft. | Allow only validated impact facts and full-string error codes. Reject control characters. Test every output field and preserve independently safe facts. |

### Scope of the correction

Add regression tests for the rows above before changing behavior.  Update test fixtures that model version-sensitive results with an implicit NOT_ATTEMPTED outcome to use explicit RESULTS.  Keep separate negative tests for stale evidence.  Keep the original tests meaningful and explain fixture changes.

Two additional design gaps emerged during inspection.  A boolean symptom flag cannot tell a support agent what failed.  Preserve a short application-controlled description such as “Cannot open files after upgrade” using a validated category with a safe fallback.  Do not copy untrusted text.  Also distinguish a lifecycle question from a request for a resource.  For A07 test the response the customer receives when only directory data is available, including an explanation that support status cannot be confirmed.  Checking for the absence of a dataclass field is insufficient.

Recheck the two original scenarios, all regressions and the full suite.  Record any changes in test counts and remaining limitations.  Keep the work offline.  Do not submit a ticket, commit or push.

## Follow-up review after the 161-test run

On December 12, 2026 the local repository suite passed all 161 tests.  All seven previous controls and 13 previous failing checks passed on independent replay.  Nine additional probes verified one symptom summary and exposed eight related failures.  These are offline, synthetic observations on the uncommitted branch.  The counts describe separate runs.

### Reproduction inputs

Start each scenario independently.  Use `apply_intent` with the existing registry and carry forward the returned state.  For the troubleshooting cases, select Content Server Mobile with a symptom, working sign-in and E42.  Then use the test harness to provide RESULTS with version-sensitive evidence for that issue.  The model must never supply the search status.  The sample strings below are fictional.

| Check | Reproduction and observation | Expected outcome |
|---|---|---|
| F1 | Start empty with `is_lifecycle_question=True` and version 16.2.  Reply to the product question with only Content Server Mobile.  The response provided a portal URL and lost the lifecycle note. | Retain the unresolved goal through clarification.  Explain that the directory cannot establish support status, then clear the completed goal.  A subsequent manuals request must not inherit the note. |
| F2 | After returning Mobile documentation, send `is_ambiguous=True` without a product name.  The previous URL appeared again. | When the product is explicitly ambiguous, ask which product is intended.  Withhold links and drafts until resolved.  An ordinary follow-up without a product mention must still work. |
| F3, F4 | In the troubleshooting setup, mention an unregistered product and error NEW1 together.  The policy asked which product but marked a version question pending (F3) and replaced E42 on the confirmed issue with NEW1 (F4). | Set pending flags only for the question actually displayed.  Isolate new facts until the product is confirmed.  Reconfirming Mobile must not silently adopt an unrelated error.  Preserve the existing behavior for first identification and explicit product changes. |
| F5 | After asking for the Mobile client version and receiving 16.2, switch the component to server.  The version was cleared but the client search evidence triggered a server question. | Invalidate old evidence and pending questions when the confirmed component changes.  Wait for applicable server evidence before asking a server version question.  Distinguish initial component identification from a switch. |
| F6, F7 | Supply the synthetic text `Bearer DEMOONLY` as the version (F6) or component (F7) in separate troubleshooting turns.  It appeared in the draft or version question. | Accept only recognized component labels and bounded product version formats.  Omit unrecognized input before storing or displaying it.  Do not embed unchecked values into questions. |
| F8 | Report an unavailable version with impact `Call 303-555-0100 about six affected users`.  The draft repeated the phone number. | Retain only safe structured impact facts, such as a validated count of six.  If uncertain, omit the text.  Do not store arbitrary contact details in conversation state. |

For the passing control, a structured `CANNOT_OPEN_FILES` category with a version explicitly unavailable produced a useful symptom description and retained working sign-in, six affected users and E42.  Preserve those facts.

### Focused correction

Write regression tests for F1–F8 first.  Demonstrate each failure, then make the smallest changes that address the underlying decisions.  Prefer application-controlled output values over an expanding list of blocked strings.  Verify the returned state as well as the customer-facing response.  Include a full conversation for F1 and the clarification sequence for F3 and F4.  Keep existing positive controls, run the complete offline suite and workspace validation, and report changes in counts.  No model calls, live retrieval, ticket submission, commits or pushes.
