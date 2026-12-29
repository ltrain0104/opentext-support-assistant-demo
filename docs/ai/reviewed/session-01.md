# Claude Code | Resource registry implementation

**December 12, 2026 · Terminal transcript excerpt**

This is the candidate's supplied terminal capture of one implementation exchange. It starts with a correction to the earlier design review. Read the request, the first failed test run and the agent's summary in sequence. The reported 37 tests describe this iteration. Additional changes brought the merged registry suite to 73.

**Editing record**  Local workspace paths were replaced with `[workspace]` in three lines. Trailing spaces were trimmed. The terminal's collapsed tool output, wrapping and display artifacts remain as captured. The preceding design discussion and subsequent changes are outside this excerpt. No missing responses have been reconstructed.

## Candidate prompt

````text
 Thank you for the review. I agree with the general approach
  and would like to proceed with the initial implementation
  with the following architectural decisions and clarifications.

  1. Resource types

  Use Python StrEnum for resource types. I want resource
  types to be explicitly defined while maintaining
  compatibility with JSON serialization.

  2. URL ownership

  I want to minimize the model's responsibility for generating
  URLs. The model should ultimately return structured product
  and resource identifiers, with the application responsible
  for resolving the authoritative URL.

  Retain URL validation as a defensive control. The application
  should own the final destination presented to the customer.

  3. Resource registry

  Separate the resource registry data from the application
  logic. Use a JSON fixture containing the three verified
  product records from OpenText-Session-01.md.

  Design the registry so that fixture data can eventually
  be replaced by a live data adapter without rewriting the
  validation and resolution logic.

  Avoid unnecessary abstraction or external dependencies
  at this stage.

  4. Corrections to your review

  You indicated that A05 and A06 share the same query
  parameter names. The shared Support Portal URL in A06
  does not contain query parameters. Please account for
  this distinction.

  Additionally, the UNAUTHORIZED response confirms that
  our attempted access was denied. We have not established
  the specific authentication requirements or HTTP status.

  5. Security

  Retrieved content must be treated as untrusted data.
  We will need application-enforced controls in addition
  to prompt instructions and content sanitization.

  Document any security considerations relevant to the
  current implementation without building unnecessary
  future components.

  6. Implementation scope

  Proceed with a test-first implementation of A05, A06,
  A02 and A08 using Python unittest-compatible tests.

  Include additional negative tests for:

  - Unknown product identifiers
  - Unsupported resource types
  - Incorrect product and resource combinations
  - Modified URL query parameters
  - Missing registry entries
  - Invalid or malformed registry records

  Use the existing Python virtual environment.

  Run the tests before implementing the corresponding
  functionality and capture the actual failures. Implement
  the minimum functionality necessary and rerun the tests.

  7. Documentation and review

  Update the relevant project documentation to reflect
  the implementation and architectural decisions.

  Provide a summary of:

  - Files created or modified
  - Design decisions and trade-offs
  - Test results before and after implementation
  - Security controls implemented
  - Outstanding limitations
  - Recommended next steps

  Do not implement live API connectivity, AI model
  integration, cloud infrastructure or the user interface
  at this stage.

  Do not commit or push any changes. Stop after the
  implementation and test results for my review.
````

## Claude Code response and visible tool output

````text
● I'll start by surveying the existing project structure before writing anything.

● Searching for 1 pattern, reading 2 files… (ctrl+o to expand)
  ⎿  tools\check_setup.py

● Bash(.venv/Scripts/python.exe --version && .venv/Scripts/python.exe tools/check_setup.py)
  ⎿  Python 3.14.3
     PASS: project files, workspace tasks, 15 planned cases and Git exclusions.
     Virtual environment active: True
     … +3 lines (ctrl+o to expand)

● Python 3.14.3 confirmed, pytest not yet installed. I'll use the built-in unittest runner throughout. Writing tests
  first, then implementation.

● Bash(mkdir -p [workspace]/opentext-support-assistant/src
      mkdir -p [workspace]/ope…)
  ⎿  Done

● Write(src\__init__.py)
  ⎿  Wrote 1 lines to src\__init__.py
      1 (No content)

● Write(tests\__init__.py)
  ⎿  Wrote 1 lines to tests\__init__.py
      1 (No content)

● Now writing the full test file. All imports will fail until the implementation exists — that is the intended first
  run.

● Write(tests\test_registry.py)
  ⎿  Wrote 390 lines to tests\test_registry.py
       1 """
       2 Offline tests for A05, A06, A02, A08 and negative validation cases.
       3
       4 No network calls, credentials or model APIs are used.
       5
       6 Run (unittest):  .venv\Scripts\python.exe -m unittest discover -s tests -v
       7 Run (pytest):    .venv\Scripts\python.exe -m pytest tests/ -v
       8 """
       9
      10 import unittest
     … +380 lines (ctrl+o to expand)

● Now run the tests to capture the expected failures before any implementation exists.

● Bash(.venv/Scripts/python.exe -m unittest discover -s tests -v 2>&1)
● ⎿  Waiting…
     Error: Exit code 1
· Sli[workspace]\opentext-support-assistant\tests\test_registry.py:6:
     SyntaxWarning: "\S" is an invalid escape sequence. Such sequences will not work in the future. Did you mean
     "\\S"? A raw string is also an option.
─────  Run (unittest):  .venv\Scripts\python.exe -m unittest discover -s tests -v─────────────────────────────────────
     test_registry (unittest.loader._FailedTest.test_registry) ... ERROR
   ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
     ======================================================================
     ERROR: test_registry (unittest.loader._FailedTest.test_registry)
     ----------------------------------------------------------------------
     ImportError: Failed to import test module: test_registry
     Traceback (most recent call last):

     … +14 lines (ctrl+o to see all)

● Good — ModuleNotFoundError confirms all tests would fail. I also see a SyntaxWarning from a bare \S in the
  docstring. I'll fix that now, then write the implementation.

● Update(tests\test_registry.py)
  ⎿  Added 2 lines, removed 2 lines
       3
       4  No network calls, credentials or model APIs are used.
       5
       6 -Run (unittest):  .venv\Scripts\python.exe -m unittest discover -s tests -v
       7 -Run (pytest):    .venv\Scripts\python.exe -m pytest tests/ -v
       6 +Run (unittest):  .venv/Scripts/python.exe -m unittest discover -s tests -v
       7 +Run (pytest):    .venv/Scripts/python.exe -m pytest tests/ -v
       8  """
       9
      10  import unittest

● Now write resource_types.py, registry.py, and the fixture in parallel.

● Write(src\resource_types.py)
  ⎿  Wrote 6 lines to src\resource_types.py
      1 from enum import StrEnum
      2
      3
      4 class ResourceType(StrEnum):
      5     DOCUMENTATION = "documentation"
      6     SUPPORT_PORTAL = "support_portal"

● Write(fixtures\products.json)
  ⎿  Wrote 44 lines to fixtures\products.json
       1 {
       2   "schema_version": "1",
       3   "observed": "2026-12-12",
       4   "source": "https://my.opentext.com/support/products/",
       5   "products": [
       6     {
       7       "product_id": "APP0004",
       8       "canonical_name": "Content Server",
       9       "resources": {
      10         "documentation": {
     … +37 lines (ctrl+o to expand)

● Write(src\registry.py)
  ⎿  Wrote 222 lines to src\registry.py
       1 """
       2 Product registry: load, resolve and validate OpenText resource URLs.
       3
       4 The registry is the application's authoritative source for all URLs presented
       5 to users.  The model returns product and resource identifiers; the registry
       6 maps those identifiers to verified URLs.  URL validation is a secondary
       7 defensive control — it must pass before any proposed URL reaches the user.
       8
       9 Security note: all inputs (product names, proposed URLs, retrieved text) are
      10 untrusted.  The registry never constructs a URL from user input.  It only
     … +212 lines (ctrl+o to expand)

● Bash(.venv/Scripts/python.exe -m unittest discover -s tests -v 2>&1)
  ⎿  test_base_product_name_resolves_to_app0004 (test_registry.TestA02ProductNameNormalisation.test_base_product_
     name_resolves_to_app0004) ... ok
     test_importer_name_resolves_to_app0437 (test_registry.TestA02ProductNameNormalisation.test_importer_name_res
     … +48 lines (ctrl+o to expand)

● 37/37 pass. Now update docs/decisions.md to record the architectural decisions made.

  Read 1 file (ctrl+o to expand)

● Update(docs\decisions.md)
  ⎿  Added 38 lines
      12  ## Open integration question
      13
      14  The signed-out [search endpoint](https://my.opentext.com/api/web/support/search-results?start=1&maxRe
          sults=5&text=*) displayed `UNAUTHORIZED`.  An error body alone does not establish the HTTP status or
          expected authentication method.  Request approved instructions or a sandbox.  If a sample-only implem
          entation is offered, confirm whether the assessment accepts it.
      15 +
      16 +---
      17 +
      18 +## Session 1 implementation decisions
      19 +
      20 +### Resource types
      21 +
      22 +`ResourceType` is a `StrEnum`.  Defined values are `documentation` and `support_portal`.  Any string
         +not matching a defined value raises `ValueError` at the call site.  The enum serialises directly to i
         +ts string value, which allows JSON round-trips without a separate conversion step.  Adding a new reso
         +urce type requires a code change, which is intentional: each type is a named contract, not arbitrary
         +user input.
      23 +
      24 +### URL ownership
      25 +
      26 +The model returns `product_id` and `resource_type` identifiers.  The application calls `resolve_url`
         +to obtain the authoritative URL from the registry.  `validate_url` is a secondary defensive control a
         +pplied before any URL is presented to the user.  The model is not asked to generate, recall or modify
         + URLs.
      27 +
      28 +The validation rule is exact string equality against the fixture value.  No URL parsing, hostname che
         +cks or query-parameter extraction is used.  This means a URL that differs in any character — includin
         +g parameter order or additional parameters — is rejected.  The trade-off is that any structural chang
         +e to OpenText's URL format requires a fixture update, but it also means the validator cannot be bypas
         +sed by crafting a URL that passes a looser check.
      29 +
      30 +### Fixture design
      31 +
      32 +Product records are stored in `fixtures/products.json`.  The fixture schema is validated on load by `
         +ResourceRegistry._from_dict`.  The registry exposes `resolve_url`, `validate_url` and `resolve_produc
         +t_id` as the stable interface.  The fixture can be replaced by a live adapter (a class or function re
         +turning `ProductRecord` objects) without changing those interfaces.
      33 +
      34 +The Support Portal URL (`https://support.opentext.com/csm`) has no query parameters.  It is listed as
         + an explicit `support_portal` entry on each product's record.  Acceptance as a shared resource follow
         +s from that explicit listing, not from URL structure.  A URL that adds query parameters to the portal
         + address is rejected because it no longer matches the registered value.
      35 +
      36 +### Security controls in the current implementation
      37 +
      38 +| Control | Location | What it prevents |
      39 +|---|---|---|
      40 +| URL exact-match validation | `validate_url` | Accepting a structurally plausible but product-incorr
         +ect URL, including URLs with injected or modified query parameters |
      41 +| Registry as sole URL source | `resolve_url` | Model or user input influencing the final destination
         + presented to the customer |
      42 +| Input used only for name lookup | `resolve_product_id` | User-supplied product names being passed t
         +o downstream systems; they are normalised and matched against known names only |
      43 +| Untrusted resource type strings rejected at enum boundary | `ResourceType(value)` | Unknown resourc
         +e type strings reaching the registry |
      44 +| Fixture validated on load | `_from_dict` | Malformed or partially written fixture data reaching the
         + resolution path silently |
      45 +
      46 +Retrieved content (future) must be treated as untrusted data.  Prompt injection via retrieved article
         + text is not mitigated in the current implementation because no retrieval layer exists yet.  This con
         +trol must be designed before any live search output is added to model context.
      47 +
      48 +### Outstanding gaps
      49 +
      50 +- The search adapter interface is not defined.  `handle_search_unavailable` is a placeholder; the ful
         +l application flow for `A08` (search raises, fall back to registry URL) is not yet wired.
      51 +- Product name matching uses exact normalised equality.  Partial matches, common abbreviations and mi
         +sspellings are not handled.  `A04` ("one of the Content Server add-ons") requires a disambiguation st
         +ep that this implementation does not cover.
      52 +- The fixture contains three manually observed product records.  Any product not in the fixture produ
         +ces `UnknownProductError` or `None` from `resolve_product_id`.  This is the correct failure mode (rej
         +ect unknown rather than guess), but the registry has no mechanism to report that a product exists in
         +the directory but is not yet registered.

● Run the workspace check to confirm nothing was broken.

● Bash(.venv/Scripts/python.exe tools/check_setup.py 2>&1)
  ⎿  PASS: project files, workspace tasks, 15 planned cases and Git exclusions.
     Virtual environment active: True
     Claude CLI available: True
     … +2 lines (ctrl+o to expand)

● ---
  Summary

  Files created or modified

  ┌────────────────────────┬───────────────────────────────────────────────────────────────────────────────────────┐
  │          File          │                                        Change                                         │
  ├────────────────────────┼───────────────────────────────────────────────────────────────────────────────────────┤
  │ src/__init__.py        │ New — package marker                                                                  │
  ├────────────────────────┼───────────────────────────────────────────────────────────────────────────────────────┤
  │ src/resource_types.py  │ New — ResourceType StrEnum (documentation, support_portal)                            │
  ├────────────────────────┼───────────────────────────────────────────────────────────────────────────────────────┤
  │ src/registry.py        │ New — ResourceEntry, ProductRecord, ResourceRegistry, handle_search_unavailable,      │
  │                        │ error types                                                                           │
  ├────────────────────────┼───────────────────────────────────────────────────────────────────────────────────────┤
  │ fixtures/products.json │ New — three product records verbatim from Session-01, schema version and observation  │
  │                        │ date recorded                                                                         │
  ├────────────────────────┼───────────────────────────────────────────────────────────────────────────────────────┤
  │ tests/__init__.py      │ New — package marker                                                                  │
  ├────────────────────────┼───────────────────────────────────────────────────────────────────────────────────────┤
  │ tests/test_registry.py │ New — 37 offline tests across 8 classes                                               │
  ├────────────────────────┼───────────────────────────────────────────────────────────────────────────────────────┤
  │ docs/decisions.md      │ Updated — Session 1 decisions appended                                                │
  └────────────────────────┴───────────────────────────────────────────────────────────────────────────────────────┘

  Design decisions and trade-offs

  Exact-string URL validation. The validator compares proposed URLs character-for-character against the fixture value.
   This catches parameter substitution (A05), appended parameters, and re-ordered parameters. The trade-off: any
  change to OpenText's URL structure requires a fixture update. That is acceptable at this stage — the fixture is the
  explicit contract.

  StrEnum for resource types. Values serialise directly as strings, so JSON round-trips need no conversion. Unknown
  strings are rejected by ValueError at the enum boundary, before they can reach the registry. Adding a new resource
  type is a code change, which is intentional.

  _from_dict as a separate classmethod. The loader validates all fields before constructing any object. It is callable
   from tests with an in-memory dict, so malformed-fixture tests do not need temporary files.

  handle_search_unavailable is a thin application helper. It delegates to resolve_url and adds a fixed search note.
  The search note is defined in application code, not by the model, so it cannot be overridden by prompt injection.

  Test results

  ┌───────────────────────┬─────────────────────────────────────────────────────────────────────┐
  │          Run          │                               Outcome                               │
  ├───────────────────────┼─────────────────────────────────────────────────────────────────────┤
  │ Before implementation │ 1 error — ModuleNotFoundError: No module named 'src.resource_types' │
  ├───────────────────────┼─────────────────────────────────────────────────────────────────────┤
  │ After implementation  │ 37 tests, 37 passed, 0 failures, 0 errors                           │
  └───────────────────────┴─────────────────────────────────────────────────────────────────────┘

  Security controls implemented

  ┌─────────────────────────────────────┬─────────────────────────────────────────────────────────────────────────┐
  │               Control               │                            What it prevents                             │
  ├─────────────────────────────────────┼─────────────────────────────────────────────────────────────────────────┤
  │ validate_url exact-match            │ Structurally plausible but product-incorrect URLs, including modified   │
  │                                     │ query parameters                                                        │
  ├─────────────────────────────────────┼─────────────────────────────────────────────────────────────────────────┤
  │ resolve_url as sole URL source      │ Model or user input influencing the final destination                   │
  ├─────────────────────────────────────┼─────────────────────────────────────────────────────────────────────────┤
  │ resolve_product_id                  │ User names passed to downstream systems                                 │
  │ normalise-then-lookup               │                                                                         │
  ├─────────────────────────────────────┼─────────────────────────────────────────────────────────────────────────┤
  │ ResourceType(value) enum boundary   │ Unknown resource type strings entering the registry                     │
  ├─────────────────────────────────────┼─────────────────────────────────────────────────────────────────────────┤
  │ _from_dict fixture validation on    │ Silent acceptance of malformed fixture data                             │
  │ load                                │                                                                         │
  └─────────────────────────────────────┴─────────────────────────────────────────────────────────────────────────┘

  Outstanding limitations

  1. No search adapter interface. handle_search_unavailable is not yet connected to a real search failure signal. A08
  is covered at the registry level only; the application-layer wiring for search exceptions is a next step.
  2. No prompt injection mitigation. Retrieved article text is not yet sanitised before entering model context. This
  control must be designed before any live retrieval is added.
  3. Exact name matching only. Partial names, abbreviations and misspellings are not handled. A04 requires a
  disambiguation step not yet built.
  4. Three products only. The fixture covers the three observed products. Any other product returns None or raises —
  correct behaviour, but no feedback to the caller that the product exists in the directory but is unregistered.
  5. Fixture drift is undetected. There is no mechanism to alert if OpenText changes the URLs in the directory. The
  fixture must be maintained manually.

  Recommended next steps

  1. Define the search adapter interface (a protocol or abstract base) and add A08 end-to-end wiring.
  2. Design the retrieved-content sanitisation step (strips or escapes instruction-like patterns before model context
  is assembled).
  3. Confirm the OpenText search endpoint authentication method before building the live adapter.
  4. Verify the fixture URLs are still live before connecting the registry to any user-facing path.

✻ Cogitated for 5m 48s
````
