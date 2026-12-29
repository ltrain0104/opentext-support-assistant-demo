# OpenText support assistant | First Claude Code session

**Goal**  Prove that a request for Content Server Mobile cannot accidentally return the base product’s documentation.  Keep working links to shared resources.  This is an offline test of one application rule.  Live search and model evaluation remain separate requirements.

## 1. Start in VS Code

Open `OpenText.code-workspace` and use the **Start Claude Code** task or run `claude` in the integrated terminal.  See [the session register](docs/ai/README.md) for the private export location and review steps.

**First prompt**

> Read OpenText-Session-01.md.  Before editing any files, explain why the A05 example must fail and the A06 example must pass.  Propose the simplest validation rule that can handle both.  Identify what we still cannot prove about the live OpenText API.  Stop for my review.

Use [Claude Code’s export command](https://code.claude.com/docs/en/commands) by entering `/export`.  Save the plain-text file outside Git and check that it captures the actual prompt and reply.  Keep the full implementation exchange after the session as well.  Preserve the separate ChatGPT planning conversation.  This brief is AI-assisted planning material and does not replace either transcript.

## 2. Source observations for offline fixtures

The [OpenText product directory](https://my.opentext.com/support/products/) listed the following products on 12 December 2026.  The table records the links as displayed.  The Mobile documentation destination prompted for sign-in.  We have no verified article text.

| Product page | Documentation URL | Observed product filter |
|---|---|---|
| [Content Server](https://my.opentext.com/support/products/APP0004) | [Documentation](https://support.opentext.com/csm?id=ot_kb_search_results&kb_category=9065f2c11b96c9109b6987b7624bcbcc&spa=1&u_application=d94056cc1bf6891061a7a8e22a4bcb58) | `d94056cc1bf6891061a7a8e22a4bcb58` |
| [Content Server Mobile](https://my.opentext.com/support/products/APP0438) | [Documentation](https://support.opentext.com/csm?id=ot_kb_search_results&kb_category=9065f2c11b96c9109b6987b7624bcbcc&spa=1&u_application=008052801b3a891061a7a8e22a4bcbd1) | `008052801b3a891061a7a8e22a4bcbd1` |
| [Content Server Importer](https://my.opentext.com/support/products/APP0437) | [Documentation](https://support.opentext.com/csm?id=ot_kb_search_results&kb_category=9065f2c11b96c9109b6987b7624bcbcc&spa=1&u_application=11909e801b3a891061a7a8e22a4bcb82) | `11909e801b3a891061a7a8e22a4bcb82` |

All three pages also published [Support Portal](https://support.opentext.com/csm) as a shared resource.  Treat this destination as general support.  Preserve the full product-specific URLs as observed.  The directory IDs and the downstream filter values are different identifiers.

## 3. Review the rule and build the first tests

| Case | Input | Expected result |
|---|---|---|
| A05 · wrong product | Mobile selected, Documentation requested, base product URL proposed | Reject the destination even though the hostname and path are correct. |
| A06 · legitimate shared link | Mobile selected, Support Portal requested, common portal URL proposed | Accept the link because the selected product page explicitly lists it for that resource type. |
| A02 · positive control | “I need the manuals for CONTENT SERVER   MOBILE.” | Match APP0438 after normalizing whitespace and case. Preserve the complete Mobile documentation link and report observed sign-in. |
| A08 · search unavailable | Search access is denied while the product page link is available | Return the verified navigation link. State that search could not be completed. Do not claim that no articles exist. |

**Second prompt, after reviewing the proposed rule**

> Implement the smallest Python module and pytest-compatible unittest cases needed for A05 and A06, then add A02 and A08.  Use only the public link observations in this brief and a synthetic access-denied condition.  Model internal records without inventing a vendor API response.  Write the tests first.  Show actual failures, then implement the rule and rerun.  Resolve destinations from trusted records in application code.  Explain each change and report commands, results, and anything you could not run.  Keep this offline.  Do not use credentials, publish, deploy or call a model API.  Stop after this slice.

**Review exercise**  Replace only the Mobile URL’s product filter with the base product’s value in the test input.  Verify the application rejects it.  Explain why the shared Support Portal still works.  Check that a shared portal URL cannot be substituted for documentation.

## 4. Resolve the live integration in parallel

The [specified search endpoint](https://my.opentext.com/api/web/support/search-results?start=1&maxResults=5&text=*) displayed `UNAUTHORIZED` during signed-out checks.  We have no verified response schema or authentication contract.  No sample or offline test counts as successful live integration.

**Unsent question for OpenText**

> I can access the product directory and individual product pages.  The search endpoint in the assignment returns “UNAUTHORIZED” when I open it signed out.  Is there a supported authentication method or sandbox available to candidates?  If access is restricted, could you provide a sanitized sample response and confirm whether a demonstration using that sample would meet the requirement?

## 5. Close the session

- Save the full exchange, review the diff and independently rerun the tests.  Record the actual outcome and any design corrections.
- Keep original transcripts private.  Remove personal data, credentials, confidential details and local identifiers from review copies before staging.
- Next, validate the live source contract and connect the actual product and search lookups to the model.  Keep hosting independent of the lookup logic.  OpenText’s production cloud is unconfirmed.
