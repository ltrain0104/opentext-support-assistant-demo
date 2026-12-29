# Initial architecture decisions

| Question | Starting position | Evidence that would change it |
|---|---|---|
| Why use an agent? | Keep direct lookup for exact names. Use the model for ambiguous descriptions and multi-part questions. | Compare task completion, elapsed time and repeat contacts with ordinary search. |
| Where does knowledge come from? | Use the directory for product identity and a live search adapter for authorized information. | Validate the [observed response fields](product-sources.md#observed-response-shape) across products and confirm application access. Measure retrieval misses and latency before adding an independent index. |
| Who validates advice? | The application checks product, version, source access and conflicts. The model asks for missing information. Offer an editable human handoff if unresolved. | A production write needs identity, authorization, confirmation, audit and duplicate prevention. |
| What data is in scope? | Public support navigation only for the initial demo. Keep customer cases out of public retrieval and caches. | Discover the identity provider, entitlements and per-record permissions before allowing private data. Enforce them ahead of model access. |
| Where will this run? | Local first. Keep the service portable. Azure is one possible reference deployment. | OpenText’s production cloud is unknown. Choose deployment tooling after defining the target environment. |
| Which model? | The candidate confirmed Anthropic API access. The [session 3 proposal](../OpenText-Session-03.md) starts with Claude Haiku 5.5 for intent extraction. The earlier GPT-5.4 mini option was never deployed. Claude Code assists development. | Verify model access, then compare product accuracy, clarifications, cost and latency with exact lookup and a stronger model if needed. |

## Open integration question

The [search endpoint](https://my.opentext.com/api/web/support/search-results?start=1&maxResults=5&text=*) returned results in a signed-in browser.  Opening a Knowledge article still required an additional entitlement.  The optional [startup check](product-sources.md#interactive-startup-check) uses one interactive login in a temporary browser.  It retains only the outcome.  This costs a fresh sign-in for each run and keeps the account out of chat and CI.  Confirm a supported application identity and entitlement model with OpenText before implementing unattended retrieval.

---

## Session 1 implementation decisions

### Resource types

`ResourceType` is a `StrEnum`.  Defined values are `documentation` and `support_portal`.  Any string not matching a defined value raises `ValueError` at the call site.  The enum serialises directly to its string value, which allows JSON round-trips without a separate conversion step.  Adding a new resource type requires a code change, which is intentional: each type is a named contract, not arbitrary user input.

### URL ownership

The model returns `product_id` and `resource_type` identifiers.  The application calls `resolve_url` to obtain the authoritative URL from the registry.  `validate_url` is a secondary defensive control applied before any URL is presented to the user.  The model is not asked to generate, recall or modify URLs.

The validation rule is exact string equality against the fixture value.  No URL parsing, hostname checks or query-parameter extraction is used.  This means a URL that differs in any character — including parameter order or additional parameters — is rejected.  The trade-off is that any structural change to OpenText's URL format requires a fixture update, but it also means the validator cannot be bypassed by crafting a URL that passes a looser check.

### Fixture design

Product records are stored in `fixtures/products.json`.  The fixture schema is validated on load by `ResourceRegistry._from_dict`.  The registry exposes `resolve_url`, `validate_url` and `resolve_product_id` as the stable interface.  The fixture can be replaced by a live adapter (a class or function returning `ProductRecord` objects) without changing those interfaces.

The Support Portal URL (`https://support.opentext.com/csm`) has no query parameters.  It is listed as an explicit `support_portal` entry on each product's record.  Acceptance as a shared resource follows from that explicit listing, not from URL structure.  A URL that adds query parameters to the portal address is rejected because it no longer matches the registered value.

### Security controls in the current implementation

Two distinct URL validation controls exist.  They serve independent purposes and must both remain in place.

**Ingestion validation** (`_validate_ingestion_url`, called from `__init__`): runs at construction time for every URL loaded into the registry from any construction path.  Checks scheme (HTTPS only), approved hostname (`support.opentext.com`), absence of embedded credentials, absence of non-standard ports, and absence of whitespace or control characters.  Prevents the registry from being loaded from a fixture or adapter that contains structurally invalid or policy-violating URLs.

**Output validation** (`validate_url`): runs at resolution time, before any URL is presented to the user.  Performs an exact string comparison against the registry entry.  Prevents a URL that passed ingestion but belongs to a different product, or has been modified in transit, from reaching the user.

| Control | Location | What it prevents |
|---|---|---|
| URL ingestion validation | `_validate_ingestion_url`, called from `__init__` | Registry loaded from a fixture or adapter with non-HTTPS, unapproved host, embedded credential, non-standard port, whitespace or control character URLs |
| URL exact-match output validation | `validate_url` | Accepting a structurally plausible but product-incorrect URL, including modified query parameters |
| Registry as sole URL source | `resolve_url` | Model or user input influencing the final destination presented to the customer |
| Duplicate detection | `__init__` | Silently overwriting one product record with another of the same ID or normalised name |
| Whitespace-only identifier rejection | `__init__` | Registry constructed with identifiers that cannot be meaningfully matched or logged |
| Defensive copying (MappingProxyType) | `__init__` | External mutation of a dict supplied at construction altering registry state after the fact |
| Input used only for name lookup | `resolve_product_id` | User-supplied product names being passed to downstream systems; they are normalised and matched against known names only |
| Untrusted resource type strings rejected at enum boundary | `ResourceType(value)` | Unknown resource type strings reaching the registry |
| Resource type key validation in `__init__` | `__init__` | String keys that bypass enum conversion entering the registry through direct `ProductRecord` construction |
| Fixture structural validation on load | `_from_dict` | Malformed or partially written fixture data reaching the construction path silently |

Retrieved content (future) must be treated as untrusted data.  Prompt injection via retrieved article text is not mitigated in the current implementation because no retrieval layer exists yet.  This control must be designed before any live search output is added to model context.

### URL ingestion validation refinements

Three additional gaps were identified and resolved during independent testing:

| Gap | Root cause | Fix |
|---|---|---|
| Malformed ports (e.g. `:abc`) raised `ValueError` to caller | `urlparse()` and `.port` property access were not wrapped | `urlparse()` call and all property accesses are now inside a single `try/except ValueError` block; all paths produce `InvalidFixtureError` |
| Empty port component (`:` with no value) was silently accepted | Python 3.14 returns `port=None` for both absent and empty ports | The netloc string is checked directly for a trailing `:` after the host section |
| Unicode whitespace (e.g. U+00A0, U+2009) was not detected | Character check used `ord < 33` which covers only ASCII control characters and ASCII space | Character check now uses `c.isspace()` which covers all Unicode whitespace categories, combined with `ord(c) < 32` for non-whitespace control characters |
| Empty userinfo (`@host`) was silently accepted | `username = ''` is falsy; the check used `if username or password` | Credential check now uses `is not None` so an empty userinfo prefix is also rejected |

### Continuous integration

`.github/workflows/ci.yml` runs on pull requests targeting `main` and pushes to `main`.  The same 73 tests passed locally on Windows with Python 3.14.3 and on Ubuntu with Python 3.12.16, 3.13.18 and 3.14.10.  Each hosted job also passed workspace validation.  Those initial checks covered only the offline registry. Later [evaluation results](acceptance.md) cover live retrieval and model behavior.

| Property | Value |
|---|---|
| Permissions | `contents: read` only |
| Runner | `ubuntu-latest` |
| Python versions | 3.12, 3.13, 3.14 (matrix; `fail-fast: false`) |
| Job timeout | 10 minutes |
| Steps | Checkout → setup Python → create venv → workspace validation → offline tests |
| Empty suite | Python 3.14.3 returned exit code 5 for an empty suite in local testing.  The workflow also requires the test summary to report at least one test. |
| External dependencies | No package installation; only the Python standard library and the venv are used |
| `persist-credentials` | Set to `false` on checkout; the workflow token is not written to the git credential store |
| SHA pinning | `actions/checkout` pinned to `3d3c42e5aac5ba805825da76410c181273ba90b1` (v7.0.1); `actions/setup-python` pinned to `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` (v7.1.0) |

### Outstanding gaps

- The search adapter interface is not defined.  *Session 4: the interface and contracts are defined in `src/retrieval.py`; connecting them to the service is phase 1b.*  `handle_search_unavailable` is a placeholder; the full application flow for `A08` (search raises, fall back to registry URL) is not yet wired.
- Product matching is exact after normalization.  The conversation policy handles an explicit ambiguity signal.  Detecting ambiguity and omissions from real customer language still requires evaluation.

- The fixture contains three manually observed product records.  Any product not in the fixture produces `UnknownProductError` or `None` from `resolve_product_id`.  This is the correct failure mode (reject unknown rather than guess), but the registry has no mechanism to report that a product exists in the directory but is not yet registered.
- The approved hostname set (`_APPROVED_HOSTS`) is hardcoded.  Adding a second destination domain requires a code change.  This is intentional at this stage but will need to be configurable if the fixture expands to cover other OpenText support properties.

## Session 2 conversation decisions

- The caller supplies separate state for each conversation and provides search outcomes independently of the customer's structured turn.  Only relevant, version-sensitive results justify a version question.  Asking which product is involved or answering a lifecycle question takes precedence.
- The first component label clarifies the current issue.  Switching from one known component to another invalidates the previous version and its evidence sensitivity.  A future adapter must bind evidence to the product, issue and component before setting that flag.
- An unresolved product switch pauses updates to the previous issue.  This avoids associating an unrelated error with it.  Details from the ambiguous turn may need to be supplied again.
- Handoffs use application-defined symptom descriptions and a count from 1 to 9,999.  This pilot omits free-text impact narratives.  Component labels are fixed and version input is limited to 20 characters beginning with a digit and containing digits, periods or hyphens.  Some release labels are excluded.  Validate the full input schema at the model boundary before connecting it.

## Session 3 implementation decisions

The candidate approved FastAPI with Uvicorn, Claude Haiku 5.5 with a configurable model, the official Anthropic SDK with JSON schema output, `ANTHROPIC_API_KEY` only, server-side state, presenter-level search messaging and separate model and search indicators.

- **Layers.** `extraction.py` (schema, strict validator, prompt, scripted double), `service.py` (sessions and turn orchestration) and `presenter.py` (wording, attribution, handoff text) use only the standard library.  `anthropic_extractor.py` and `web.py` hold the optional dependencies, so the core suite still runs without packages.
- **Product mention.** The model reports `none`, `listed`, `ambiguous` (optionally with a tentative listed name) or `unlisted`.  `unlisted` maps to an ambiguous turn with no name, so an explicit unknown product never falls back to the previous one.  Listed names come from the registry and are normalised to canonical form.
- **Validation.** The validator, not the schema, is the control.  It rejects missing or extra keys, URL-like strings, non-Boolean flags, non-integer or out-of-range counts, unsupported enum values and contradictions (listed without a name, version with version unavailable, symptom category without a symptom).  Version and error code are only bounded at this boundary; the policy's format checks still apply.
- **Policy change.** Before the first product is identified, an ambiguous turn with a tentative name now keeps its validated facts, as a null name already did.  Isolation after a confirmed product is unchanged.
- **Goal changes.** The service tracks the outstanding question.  A resource type that contradicts the stored goal is held and the customer is asked to confirm.  Repeating the new type switches; naming the original keeps it; anything else asks again.  A product question takes precedence over the confirmation.
- **Search.** Unconfigured search stays `NOT_ATTEMPTED` in the policy.  The presenter explains that limitation for unresolved troubleshooting and Knowledge links.  `--search synthetic_*` modes are explicitly labelled simulations.
- **Attribution.** The fixture records each product page as `source_page` on `my.opentext.com`, validated against a separate host list.  The presenter rechecks each support destination with `validate_url`.  Public source citations are separate from support destinations.
- **Live adapter.** The key is passed explicitly to the SDK, which then ignores other credential sources.  The base URL is pinned to `https://api.anthropic.com`.  Effort is `low`, timeout 20 s, two SDK retries.  Refusal, truncation, timeout, connection, rate limit, authentication, provider errors and invalid output each fail the turn without changing state.
- **Web guards.** Loopback bind, one worker, Host allowlist, same-origin `Origin` and JSON on writes, closed request models, no API docs, strict CSP without inline script, `no-store` on API responses.  Session ids travel in request bodies, so access logs hold no ids.  Sessions expire after 30 minutes, are limited to 200 (least recently used evicted) and 40 turns, and messages are limited to 1,000 characters.

### December 13 product examples

The [product source review](product-sources.md) documents the four supported destinations per product.  Knowledge is a navigation request.  It carries a search limitation when search is unconfigured.  The two public notes have fixed OpenText citations and require a matching example question, product and resource.  Neither the extraction model nor a retrieved page can supply a citation URL.  Switching to a different confirmed product starts a separate issue and preserves the new destination.  A conflicting request for the same product still requires confirmation.

### Known limitations

- `SymptomCategory` holds one value, so “after the upgrade” is not recorded separately from “cannot open files”.
- Offline mode recognises only scripted messages.  It proves orchestration, not language understanding.  A known but incorrect product can pass schema validation; only a live evaluation can measure that.
- The structured output schema was checked against the installed SDK's strict transform, not against the live API.
- Top-level packages are pinned; transitive dependencies are not locked.

## Session 4 retrieval decisions

The [session 4 brief](../OpenText-Session-04.md) asked for a review before retrieval changed.  Claude Code traced the StarTeam question and compared two retrieval designs.  The candidate chose the first:

1. **Short-lived, user-authorized search for each question.**
2. A bounded snapshot fetched in advance.

The deciding reason was customer value: dynamic retrieval helps customers resolve issues without a ticket.  Work proceeds in phases:

| Phase | Content | Status |
|---|---|---|
| 1a | Directory-based recognition, retrieval contracts, topic vocabulary, validated topic extraction | Implemented, offline |
| 1b | Synthetic adapter, evidence filter, reviewed guidance, service and presenter connection, display of outgoing terms | Implemented, offline |
| 2 | Candidate compares wildcard, product and targeted searches | Observed manually, ranking semantics unknown |
| 3 | One interactive browser context per eligible turn, limited to StarTeam folder comparison | Implemented for a local operator |
| 4 | Production identity, entitlement and session isolation requirements | Planned |
| 5 | Design for answers generated from evidence, gated on content approval | Planned |

### Product recognition

StarTeam is an ordinary record in `fixtures/products.json`, taken from its observed directory page.  Removing that record removes recognition.  A completed startup check (approved match, no match or an empty page) no longer changes the directory, and its outcome appears only in the status panel.  A startup check that is denied, invalid, unavailable or cancelled still stops startup.  That fail-closed rule applies to the interactive startup check only.  Per-question search failures produce an outcome-specific answer instead (A21).

After the independent review, `src/registry.py` pins the StarTeam documentation destination to the exact reviewed URL for `(starteam, documentation)`.  It also binds the name StarTeam to the id `starteam`.  Previously the rule allowed any path on the host, plus the general OpenText host.  The pin is in code, not the fixture, so editing the fixture can neither repoint the destination nor approve another host.  Another external documentation destination requires a code change and review.

### Retrieval contracts

`SearchOutcome` in `conversation.py` remains the single outcome type.  It gains two values:

- `EMPTY`: the search returned no rows, as distinct from `NO_MATCHES`, where rows came back but none were valid for the product and topic.
- `INVALID`: the response failed validation.  The policy handles it like `UNAVAILABLE` but gives it its own note.
- `TIMEOUT` (phase 1b): the search did not answer in time.  Handled like `UNAVAILABLE`, worded separately.

`src/retrieval.py` defines four contracts, all standard library:

- `SearchQuery`: product id, canonical product name, one to three topic ids and approved terms.  The terms are lowercase words with no digits, dots, `@` or spaces.
- `Evidence`: product, title, HTTPS URL, document type, source and, from phase 1b, a `restricted` flag for results that need further entitlement.  There is deliberately no summary field.
- `SearchResult`: evidence is present exactly when the outcome is `RESULTS`, and every item must belong to the query's product.  A search that was not attempted carries a `NotSearchedReason`.
- `SearchAdapter` protocol: `search(query) -> SearchResult`.  An adapter receives no message, session or conversation.

### Topic vocabulary

This section records the earlier design for reviewed topics. It still governs procedure selection and synthetic searches. The [live search boundary](#live-search-boundary) below explains how live chat also finds manuals outside this vocabulary.

`config/topics.json` maps a registry product id to reviewed topics.  Each topic has an id, a customer-facing label and one to four search terms.

- **Load-time checks.** `src/topics.py` validates the file at startup and refuses to start if it is invalid.  Every malformed value, including a nested list or object, raises `VocabularyError`.  It rejects:
  - duplicate JSON keys and unknown keys;
  - unknown products;
  - malformed ids, labels and terms;
  - duplicate topics;
  - more than 50 topics per product.
- **What the model sees and returns.** The model sees only ids and labels, grouped by product, never the terms.  It returns `topic_ids`, which the schema constrains with an `enum`.  The validator enforces at most three known, distinct ids and fails the turn otherwise.
- **Building the query.** Topic ids are kept out of `ParsedIntent`.  `TopicVocabulary.build_query(product_id, topic_ids)` binds them to the confirmed product.  It accepts no customer text.  `permits(query)` accepts only queries the vocabulary itself would build, so an adapter can recheck before sending.
- **Initial content.** The reviewed file contains one topic: StarTeam `folder_comparison`.  Its terms are words from the observed manual title "Comparing or merging folders".  Content Server products have no topics, so no search runs for them.  How the search endpoint treats these terms is unverified (phase 2).

**Scalability limitations.**

- Coverage grows only as fast as people review topics.  Questions outside the vocabulary get a verified link and a handoff, not a search.
- Terms are English only, with no synonyms.  The same topic must be configured separately for each product.
- The model receives every product's topics.  This is manageable for tens of topics, but the prompt grows with the catalogue.

**Possible future approaches.** Each keeps the allowlist as the only source of outgoing terms.

- Draft candidate topics from manual tables of contents or headings for human review.
- Use OpenText product and document-type facets as structured filters if the API supports them.
- Send the model only the topics for the likely or confirmed product.
- Map questions to topics with embeddings, where the output is still a vocabulary id.
- Record unmatched questions, without customer text, as a curation backlog.
- Assign an owner to each product's vocabulary.

### Guidance

- **Keyword trigger removed.** The StarTeam keyword trigger and the reviewed folder-comparison summary are removed.  A StarTeam documentation question now returns the directory link without steps.
- **Reviewed guidance (phase 1b).** Guidance returns as configured entries keyed by the exact evidence URL; see [phase 1b design](#phase-1b-retrieval-design).  The StarTeam entry holds the summary reviewed at `8713873`, split into steps without rewording.
- **Outgoing terms are shown.** Each retrieval answer shows the terms sent, without an extra confirmation step.

### Phase 1b retrieval design

**Turn flow.** After the policy has applied the turn, the service searches only if the product is confirmed and no product question, resource-change confirmation or lifecycle answer is pending.  The query comes from `TopicVocabulary.build_query` using the session's topic ids, so the adapter never sees the message.

**Evidence validation in two stages.**

1. `src/evidence.build_result`, used by every adapter, validates each untrusted row's metadata before an `Evidence` exists.  Each row needs an explicit `access` of `public` or `restricted`; a missing or unknown value makes it unusable.  This classification belongs to the synthetic contract.  How the live API signals entitlement is unverified.  Summaries and unknown fields are discarded unread.  Rows for another product are dropped.  The result is `EMPTY` when there are no rows, `INVALID` when every row is malformed and `NO_MATCHES` when none is for the product.
2. `src/evidence.screen`, run by the service on any adapter's output, excludes every listing of a document that any listing marks restricted.  A restricted row whose other metadata is unusable still counts: `build_result` notes its product and URL before discarding it.  It then keeps a result only if it is not restricted and its URL is exactly a guidance URL for the queried product and topics, with the same document type and source.  Order cannot change the outcome: usable entries are sorted by topic order and entry id.

The retrieved title is never displayed and cannot select guidance.  A trade-off follows: a genuine, relevant document with no reviewed entry is set aside rather than cited.  Coverage grows with review, as for the vocabulary.

**Guidance configuration.** `config/guidance.json` holds reviewed entries.  Each entry has an id, product, topic, title, exact URL, document type, source label, review date, applicability, steps, notes and the ids it supersedes.

- Reviewed URLs must sit under a product path pinned in `src/guidance.py`.  Today that is only `https://admhelp.microfocus.com/starteam/`.
- Synthetic files must say so: the reserved host `kb.synthetic.example`, a title starting with "Synthetic" and no review date.  Neither kind of file can load as the other.

**Applicability and selection** (`decide`):

- `versions`: applies to the recorded versions and, optionally, one component.  If the version is unknown, the assistant asks once, naming the component.  If the question went unanswered or the customer cannot find the version, steps are withheld and a summary is offered.  A mismatch withholds steps.
- `version_independent`: requires a written basis.  No version question.
- `not_recorded` means the reviewer recorded no version scope. Cite the source and withhold steps. After the live StarTeam trial the candidate requested a version question before handoff. For a single reviewed topic, ask once if the customer has neither supplied the version nor said it is unavailable. The answer helps support check applicability. Neither the reply nor the version in a URL establishes that the guide applies.
- Two applicable entries with different steps are a conflict unless one supersedes the other.  The steps are withheld and a summary is offered.

**Context.** Topic ids belong to the session, not the evidence.

- A new topic replaces the old one.
- A version answer keeps the topic.
- A product change, a switch of component, a different symptom category, or a first symptom after a how-to question drops the topic.
- A topic raised while a product question is pending is held until the product is confirmed.
- **New goal or issue (after the phase 1b review).**  On the same product, a new goal or issue starts the issue afresh.  Topics, any pending version question, version, component and incident details are cleared; the product and lifecycle question are kept.
  - A new goal is a request for a resource different from the current one, without a problem or topic.  A confirmed resource change counts.
  - A new issue is a different topic, a different symptom category or a first problem after a how-to question.
  - The rules use validated fields only, with no wording checks.  An ambiguous or unlisted product mention never resets the confirmed issue.
- A requested resource that the directory does not list for the product is explained, with an editable summary instead of a substitute link.
- **Known limitation.** Returning to a previously requested resource after troubleshooting is not recognised as a new goal.  A request for the resource type that is already current counts as continuing the issue, so the earlier topic, search and incident details are kept.  For example: documentation, then a problem, then documentation again.  This is a known proof-of-concept limitation.  Telling a return apart from a follow-up would need conversation-level intent that the extractor does not provide.

For a version clarification the session can retain the local ID of the matched guide. The next applicable reply resolves against that entry without another lookup. A product or topic change invalidates the pending guide. The session does not need the raw search page.

**Synthetic separation.**

- `--search synthetic` loads `fixtures/synthetic/topics.json`, `guidance.json` and `search.json` in addition to the reviewed files.  Without it, synthetic topics, guidance and scripted examples are absent.
- The status, retrieval line, guidance badge and handoff identify synthetic search and synthetic guidance.
- Reviewed guidance found by synthetic search keeps both labels.

**Search outcomes.** The older `synthetic_*` modes now use a forced synthetic adapter for topic searches.  A topic outside the product's vocabulary, or a problem with no approved topic in synthetic mode, runs no search and returns the verified link with an editable summary (A24).

### Sensitive data at the model boundary

The outgoing query is one data boundary.  The customer message sent to Anthropic is another.  The proposed control is a standard-library check run in the service before extraction.  It is not implemented in phase 1a.

1. **Detect:**
   - key and token shapes, including common provider prefixes and long high-entropy strings;
   - email addresses and phone numbers;
   - IPv4 and IPv6 addresses;
   - hostnames and URLs;
   - long digit runs that could be account, serial or card numbers.
2. **Redact:** replace each match with a typed placeholder, for example `[EMAIL]`, `[HOST]` or `[NUMBER]`, before the message goes to the model.  The original stays only in the in-memory session.  It is never logged and never reaches a query.
3. **Block:** if credential-like content is found, or most of the message would be redacted, send nothing.  Ask the customer to rephrase without it.
4. **Inform:** show a notice that some content was withheld from the model provider.  The handoff draft keeps using validated fields only.
5. **Limitation:** pattern matching cannot recognise free-text confidential content such as client or person names.  That needs a classifier or a data-handling policy decision, and an evaluation of false positives on real support language.

### Anthropic authentication for production

The pilot passes a key explicitly from a hidden prompt or `ANTHROPIC_API_KEY`, which makes the SDK ignore other credential sources.  The candidate independently verified that the installed SDK, `anthropic==2.20.0`, supports workload identity federation.  According to the SDK documentation consulted in this session, the client resolves credentials in this order:

1. `ANTHROPIC_API_KEY`
2. `ANTHROPIC_AUTH_TOKEN`
3. the profile selected by `ANTHROPIC_PROFILE`, or the active profile from `ant auth login`
4. the federation variables
5. the default profile on disk

Federation activates when `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID` and `ANTHROPIC_IDENTITY_TOKEN_FILE` (or `ANTHROPIC_IDENTITY_TOKEN`) are all set.  The SDK then exchanges the platform's token for short-lived access and refreshes it.  `ANTHROPIC_WORKSPACE_ID` is required when the rule covers more than one workspace.  `ANTHROPIC_SERVICE_ACCOUNT_ID` is optional.  Any OIDC issuer works, so this does not depend on the hosting provider.

Production migration requires:

- **Client construction:** a federation mode that builds the client without an explicit key and keeps the pinned base URL.
- **Fail closed:** refuse to start if `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` or `ANTHROPIC_PROFILE` is set, even empty, because each one takes precedence over federation.  Also refuse to start if any federation variable is missing.  There is no fallback to a key.
- **Platform setup:** a federation rule and service account created by an organisation administrator, a token file mounted by the platform, and restricted workspace access.
- **Logging:** record request ids, never tokens.

Federation authenticates only the application to Anthropic.  It does not address OpenText user identity, entitlements or session isolation (phase 4).

### Live search boundary

The candidate found repeated sign-in disruptive. For local chat one worker thread owns a temporary Chrome context. The first lookup opens it. Returning to the portal homepage after sign-in or a visible sign-out control can trigger the query. If detection misses the transition, the operator selects **Continue search** in chat. Only the validated API response establishes whether search succeeded. Navigation, interactive sign-in and search have limits of 30 seconds, five minutes and 15 seconds respectively. The separate one-shot command retains terminal confirmation.

The tab keeps the local chat identifier in session storage. Reloading the same tab or choosing **New conversation** replaces that identifier and clears the conversation. Only a valid replacement inherits the server-side owner reference. A different session cannot search through, confirm or disconnect the existing window. This single-operator demo assumes a trusted local browser. The identifier grants access to this local session and must be kept private. It does not establish production identity.

The worker closes the context on disconnect, failed search, shutdown or 30 minutes without a successful lookup. Status checks do not extend either timeout. The application never exports OpenText cookies, credentials or browser storage. Closing the local window does not revoke sessions at the identity provider.

The server supplies the endpoint and encodes the query. It disables API redirects. The startup check and reviewed procedure keep the original five-result limit. General lookup requests up to 20, checks conflicts and access across the entire page, then ranks by title and displays up to five. Reviewed instructions require an exact guide match and applicable version. For other documentation questions, the extractor proposes up to five technical words present in the message. A product outside the snapshot must be explicitly named and is only a search filter. The validator checks word shape and rejects common identifiers. These checks cannot detect every sensitive name or token. Use synthetic input.

The adapter separates procedure evidence from manual references. A manual must match the product, observed publication metadata, source and document type, have matching HTTPS addresses on approved documentation hosts and pass conflict checks. A null classification alone cannot prove public access. The UI renders plain-text titles and short filtered excerpts with source links. Result text never goes to the model. Rankings, exact product spelling, public metadata and host coverage limit recall. Restricted knowledge results stay out of both paths.

### Answers from public manuals

The live model and live search combination enables answer synthesis by default. Directory navigation, reviewed folder comparison, offline examples and portal-only checks keep their existing paths. A separate answer model can be selected without changing extraction. The application has no vector store or indexed copy of the portal.

1. The portal adapter filters results for the selected product. Title ranking gives priority to feature words in the question and breaks ties in portal order. No eligible document means no synthesis call.
2. A separate HTTPS client anonymously requests up to two English HTML manuals on `admhelp.microfocus.com`. It accepts a single redirect within the same product and article path for version changes. It does not reuse the authenticated browser, cookies, credentials or response body. The parser caps the input at 768 KiB and keeps at most 10,000 characters per page after filtering. PDFs, other hosts and pages without usable content remain links only.
3. A structured model request includes the question, product, keywords, optional version, any pending clarification and numbered public passages. The model has no tools. Every point needs an exact quotation after whitespace normalization. Python checks the source index, quotation, selected unsafe patterns, numbers and response shape, then attaches a server-owned link. The client renders plain text. This does not prove entailment, detect all prompt injection or verify the applicability of a general answer to a release.
4. A clarification keeps the selected product, search terms, question and public source address in the temporary session. A direct reply repeats the authorized lookup and requires the same source before answering. A second clarification, conflicting evidence, unavailable model or invalid output leads to a draft. A new issue cannot use that source as an automatic citation.

### Remaining assumptions for production

1. OpenText permits programmatic use of the search endpoint.
2. How multiple terms in `text=` combine (AND or OR, phrases) and how ranking works.
3. Whether a product filter request parameter exists.
4. Whether `fieldMap` carries a version field, and whether product names are consistent.
5. Which documentation hosts StarTeam uses, and whether `url` always equals `externalUrl`.
6. Whether entitlement-restricted results appear in result lists.
7. How denial and expiry appear: status code, body or redirect.
8. How long a session lasts, latency and rate limits.
9. How accurately the model maps questions to topic ids.
