# OpenText product examples

## Source review on December 13, 2026

The [assignment search request](https://my.opentext.com/api/web/support/search-results?start=1&maxResults=5&text=*) displayed `UNAUTHORIZED` when signed out on December 12 and 13.  On December 13 the identical request in a signed-in Chrome session returned five StarTeam manuals.  The [StarTeam directory page](https://my.opentext.com/support/products/starteam) and the returned [folder comparison guide](https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/Content/FC-Merge/Folder_Comparison.htm) both opened.  StarTeam is a candidate for a demonstration using both sources.  The three Content Server products were absent from the product facets in this response.  This observation alone does not establish the full scope of the index.

The portal's StarTeam search showed both manuals and Knowledge entries.  One Knowledge article and the [search instructions](https://my.opentext.com/support/article/2715648) linked from the [FAQ](https://my.opentext.com/support/article/my-opentext-getting-started-faq/2715350) displayed an entitlement restriction after sign-in.  The entitled-products list failed to load even after a retry.  The Content Server Mobile Knowledge link led to a separate sign-in page.  The complete set of account permissions remains unknown.

### Observed response shape

The browser showed JSON with numeric `numHits`, `totalHits` and `totalDbDocs`, a `results` array and `facets` for product, language and document type.  Result fields included `id`, `weight`, `title`, `url`, `externalUrl`, `summary`, `source`, `date` and `fieldMap`.  The five entries identified StarTeam through `fieldMap.product`, with `documentType` set to `MANUALS` and `isOtsmKnowledge` false.  One summary contained markup.  Treat summaries as untrusted text.  A listed result alone cannot justify a troubleshooting recommendation.

These observations cover one query.  The user session, raw response and article bodies were excluded from the repository.

### Interactive startup check

The [Python check](../src/opentext.py) uses a [temporary browser context](https://playwright.dev/python/docs/api/class-browsercontext) and its [request client](https://playwright.dev/python/docs/api/class-apirequestcontext).  A person signs in using the [portal's normal login options](https://my.opentext.com/loginhelp?redirectURL=%2Fsignin).  The program does not open an existing profile, export session state or handle a password.  It requests only the fixed search URL after confirmation, with redirects disabled and a 15-second request timeout.  The response is buffered by the client.  The validator rejects bodies larger than 1 MiB before JSON parsing and checks for duplicate keys and a consistent count of up to five results.

To show the guide link in the status panel, a single entry must identify StarTeam, Documentation, MANUALS, a false Knowledge flag, a null classification, the reviewed title and the exact reviewed URL in both link fields.  All displayed text and links come from local constants.  No summary, account identifier, raw response, browser session or arbitrary URL is retained in the service.  Closing the window ends local browser use.  This does not guarantee server-side token revocation.

The [tests](../tests/test_opentext.py) use synthetic responses and browser doubles.  On December 13 the candidate ran the interactive Python check and the application showed the approved StarTeam result.  Codex opened the cited guide and checked its instructions.  A changing first page can omit the guide.  This check does not search by chat intent, read the article or validate entitlement to other content.

Since phase 1a the [fixture](../fixtures/products.json) always includes the exact [StarTeam documentation home](https://admhelp.microfocus.com/starteam/en/17.3/online_help/Content/Resources/_TopNav/_MainHelp_Home.htm#) from the product directory.  The startup outcome is informational and no longer changes the directory.  The keyword-selected summary of the [folder comparison manual](https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/Content/FC-Merge/Folder_Comparison.htm) was removed.  Reviewed guidance will return only when a question-driven search supplies that exact document (phase 1b).  The reviewed [topic vocabulary](../config/topics.json) takes its StarTeam terms from that manual's observed title.  Neither establishes version compatibility or unrestricted product coverage.

## Product destinations

The signed-out product pages below each listed Documentation, Downloads, Knowledge and Support Portal.  The [fixture](../fixtures/products.json) preserves all 12 published links for these three products, plus the StarTeam documentation home.  The portal is shared.  Downloads use a product identifier and the Documentation and Knowledge links use different categories for the same product.  Verification covers the displayed links.  File availability, account permissions and private article contents remain unknown.

| Product page | Example | Evidence and limit |
|---|---|---|
| [Content Server](https://my.opentext.com/support/products/APP0004) | Document versions | The [OpenText Developer guide](https://developer.opentext.com/ce/products/content-management/documentation/content-server-rest-api-quick-start-guide/6) distinguishes listing versions, reading a selected version and reading the current version. These are Content Server REST operations. The demo does not call them. |
| [Content Server Mobile](https://my.opentext.com/support/products/APP0438) | Offline access | [OpenText's Content Suite 16 overview](https://blogs.opentext.com/upgrading-to-opentext-content-suite-16-the-time-is-now/) describes taking content offline. The example is scoped to that publication. It establishes no particular installation's settings or support status. |
| [Content Server Importer](https://my.opentext.com/support/products/APP0437) | Importer downloads | OpenText lists a separate Downloads destination. No import format, installation steps or release entitlement is inferred from that page. |
| [Content Server Mobile](https://my.opentext.com/support/products/APP0438) | Mobile knowledge base | The Knowledge link lets a user continue in OpenText. The assistant has no search results to summarize. |

The two public examples are fixed paraphrases with citations selected for the corresponding scripted questions.  The application also checks the resolved product and documentation request.  It does not treat a generic manuals request as a question about offline access or version retrieval.  No website is fetched at runtime for these examples.

## Reviewed guidance

The two StarTeam links for [Comparing or merging folders](https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/Content/FC-Merge/Folder_Comparison.htm) include the [17.3 address](https://admhelp.microfocus.com/starteam/en/17.3/online_help/Content/FC-Merge/Folder_Comparison.htm) that appeared third in the candidate's search. That address redirects to the combined guide.

- The [OpenText release notes](https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/Content/GetStarted/whats-new-latest.htm) identify a shared Help Center for 17.3 and 26.4 and explain that differences are marked. The standalone Windows folder comparison procedure has no release-specific exception. Both exact references carry the same reviewed instructions.
- Only 17.3 and 26.4 are recorded. This says nothing about intermediate versions, lifecycle or support entitlement. Other live manual matches are displayed as documentation links and optional search excerpts. They do not establish procedural applicability.

The other topics and all guidance under `fixtures/synthetic/` are synthetic.  This includes the Mobile version-specific articles, the conflicting offline articles and the StarTeam check-in topic.  They use the reserved host `kb.synthetic.example`, carry placeholder steps and describe no OpenText procedure, version or capability.  Every row in `fixtures/synthetic/search.json` is synthetic and does not follow the OpenText response format, which remains unverified.

## What remains fictional

The six-person incident is a test of clarification and escalation.  [OpenText's app description for the BlackBerry edition](https://apps.apple.com/us/app/content-mgmt-for-blackberry/id6553973817) describes document viewing.  It provides no evidence for the invented incident, its cause or a remedy.  No error code is assumed.  The earlier E42 example remains in regression tests and historical review notes only.

The [Content Server 16.2 accessibility report](https://www.opentext.com/file_source/OpenText/en_US/PDF/opentext-content-server-16.2.6-508-scr-vpat.pdf) identifies the release used in the lifecycle question.  It does not establish current support dates.  Denied, unavailable and empty searches can be simulated independently.  None establishes live connectivity.

## Refresh procedure

1. Open each product page, verify its heading and copy the destination of each resource.  Keep the complete published URL and compare the product filter and category across products.
2. Update the dated fixture and independent expected values in tests.  Check citations against their source text and remove any claim whose scope can no longer be supported.
3. Run the offline suite and the four browser examples.  Verify the draft retains the reported impact without fabricating a code.  Record application-level retrieval separately from browser checks.
