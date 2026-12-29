"""
Offline tests for A05, A06, A02, A08 and negative validation cases.

No network calls, credentials or model APIs are used.

Run (unittest):  .venv/Scripts/python.exe -m unittest discover -s tests -v
Run (pytest):    .venv/Scripts/python.exe -m pytest tests/ -v
"""

import unittest
from pathlib import Path

from src.resource_types import ResourceType
from src.registry import (
    InvalidFixtureError,
    ResourceRegistry,
    UnknownProductError,
    UnregisteredResourceError,
    handle_search_unavailable,
)

# ---------------------------------------------------------------------------
# URL constants — verbatim from OpenText-Session-01.md (observed 2026-12-12).
# Any change to these values indicates a change in the observed product record
# and must be reviewed before updating the fixture.
# ---------------------------------------------------------------------------

_PORTAL_URL = "https://support.opentext.com/csm"

_CS_DOC_URL = (
    "https://support.opentext.com/csm"
    "?id=ot_kb_search_results"
    "&kb_category=9065f2c11b96c9109b6987b7624bcbcc"
    "&spa=1"
    "&u_application=d94056cc1bf6891061a7a8e22a4bcb58"
)

_MOBILE_DOC_URL = (
    "https://support.opentext.com/csm"
    "?id=ot_kb_search_results"
    "&kb_category=9065f2c11b96c9109b6987b7624bcbcc"
    "&spa=1"
    "&u_application=008052801b3a891061a7a8e22a4bcbd1"
)

_IMPORTER_DOC_URL = (
    "https://support.opentext.com/csm"
    "?id=ot_kb_search_results"
    "&kb_category=9065f2c11b96c9109b6987b7624bcbcc"
    "&spa=1"
    "&u_application=11909e801b3a891061a7a8e22a4bcb82"
)

_FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "products.json"


# ---------------------------------------------------------------------------
# Shared registry loaded once for acceptance and negative test classes.
# ---------------------------------------------------------------------------

def _load_registry() -> ResourceRegistry:
    return ResourceRegistry.from_fixture(_FIXTURE_PATH)


# ---------------------------------------------------------------------------
# Acceptance cases
# ---------------------------------------------------------------------------

class TestA05RejectWrongProductUrl(unittest.TestCase):
    """A05: Mobile selected, Documentation requested, base product URL proposed → reject."""

    @classmethod
    def setUpClass(cls):
        cls.registry = _load_registry()

    def test_base_product_doc_url_rejected_for_mobile_documentation(self):
        # The proposed URL carries u_application for Content Server (APP0004),
        # not Content Server Mobile (APP0438). It must be rejected regardless
        # of the shared hostname and path.
        self.assertFalse(
            self.registry.validate_url("APP0438", ResourceType.DOCUMENTATION, _CS_DOC_URL)
        )

    def test_correct_mobile_doc_url_accepted(self):
        # Confirm the Mobile URL itself passes, so the rejection above is not
        # caused by a blanket block on documentation URLs.
        self.assertTrue(
            self.registry.validate_url("APP0438", ResourceType.DOCUMENTATION, _MOBILE_DOC_URL)
        )


class TestA06AcceptSharedPortalUrl(unittest.TestCase):
    """A06: Mobile selected, Support Portal requested, shared portal URL → accept."""

    @classmethod
    def setUpClass(cls):
        cls.registry = _load_registry()

    def test_shared_portal_accepted_for_mobile(self):
        # The Support Portal URL has no query parameters.  It is listed on the
        # Mobile product page as a valid Support Portal resource and must be
        # accepted on that basis alone.
        self.assertTrue(
            self.registry.validate_url("APP0438", ResourceType.SUPPORT_PORTAL, _PORTAL_URL)
        )

    def test_shared_portal_accepted_for_base_product(self):
        self.assertTrue(
            self.registry.validate_url("APP0004", ResourceType.SUPPORT_PORTAL, _PORTAL_URL)
        )

    def test_shared_portal_accepted_for_importer(self):
        self.assertTrue(
            self.registry.validate_url("APP0437", ResourceType.SUPPORT_PORTAL, _PORTAL_URL)
        )

    def test_portal_url_does_not_pass_as_documentation(self):
        # The portal URL must not be accepted as a documentation destination —
        # the resource types are distinct entries in the registry.
        self.assertFalse(
            self.registry.validate_url("APP0438", ResourceType.DOCUMENTATION, _PORTAL_URL)
        )


class TestA02ProductNameNormalisation(unittest.TestCase):
    """A02: 'I need the manuals for CONTENT SERVER   MOBILE.' → APP0438."""

    @classmethod
    def setUpClass(cls):
        cls.registry = _load_registry()

    def test_uppercase_with_extra_whitespace_resolves_to_mobile(self):
        product_id = self.registry.resolve_product_id("CONTENT SERVER   MOBILE")
        self.assertEqual(product_id, "APP0438")

    def test_resolved_mobile_documentation_url_matches_observed_link(self):
        entry = self.registry.resolve_url("APP0438", ResourceType.DOCUMENTATION)
        self.assertEqual(entry.url, _MOBILE_DOC_URL)

    def test_mobile_documentation_carries_sign_in_access_note(self):
        # Session-01.md records that the Mobile documentation destination
        # prompted for sign-in.  The access note must be preserved.
        entry = self.registry.resolve_url("APP0438", ResourceType.DOCUMENTATION)
        self.assertIsNotNone(entry.access_note)
        self.assertIn("sign", entry.access_note.lower())

    def test_base_product_name_resolves_to_app0004(self):
        product_id = self.registry.resolve_product_id("Content Server")
        self.assertEqual(product_id, "APP0004")

    def test_importer_name_resolves_to_app0437(self):
        product_id = self.registry.resolve_product_id("content server importer")
        self.assertEqual(product_id, "APP0437")


class TestA08SearchUnavailableFallback(unittest.TestCase):
    """A08: Search denied, Mobile resource link available → return verified link."""

    @classmethod
    def setUpClass(cls):
        cls.registry = _load_registry()

    def test_verified_url_returned_when_search_unavailable(self):
        result = handle_search_unavailable(
            "APP0438", ResourceType.DOCUMENTATION, self.registry
        )
        self.assertEqual(result["url"], _MOBILE_DOC_URL)

    def test_access_note_preserved_in_fallback_result(self):
        result = handle_search_unavailable(
            "APP0438", ResourceType.DOCUMENTATION, self.registry
        )
        self.assertIsNotNone(result["access_note"])

    def test_search_note_acknowledges_search_limitation(self):
        result = handle_search_unavailable(
            "APP0438", ResourceType.DOCUMENTATION, self.registry
        )
        note = result["search_note"].lower()
        self.assertIn("search", note)

    def test_search_note_does_not_deny_article_existence(self):
        # Must not claim there are no articles when the cause is an access failure.
        result = handle_search_unavailable(
            "APP0438", ResourceType.DOCUMENTATION, self.registry
        )
        note = result["search_note"].lower()
        self.assertNotIn("no articles", note)
        self.assertNotIn("no results", note)
        self.assertNotIn("not found", note)


# ---------------------------------------------------------------------------
# Negative validation cases
# ---------------------------------------------------------------------------

class TestUnknownProductIdentifier(unittest.TestCase):
    """validate_url returns False; resolve_url raises UnknownProductError."""

    @classmethod
    def setUpClass(cls):
        cls.registry = _load_registry()

    def test_validate_returns_false_for_unknown_product(self):
        self.assertFalse(
            self.registry.validate_url("APP9999", ResourceType.DOCUMENTATION, _MOBILE_DOC_URL)
        )

    def test_resolve_raises_for_unknown_product(self):
        with self.assertRaises(UnknownProductError):
            self.registry.resolve_url("APP9999", ResourceType.DOCUMENTATION)

    def test_resolve_product_id_returns_none_for_unknown_name(self):
        result = self.registry.resolve_product_id("Nonexistent Product")
        self.assertIsNone(result)


class TestUnsupportedResourceType(unittest.TestCase):
    """ResourceType rejects unknown values; loaders surface InvalidFixtureError."""

    def test_enum_raises_for_unknown_resource_type_string(self):
        with self.assertRaises(ValueError):
            ResourceType("faq")

    def test_enum_raises_for_empty_string(self):
        with self.assertRaises(ValueError):
            ResourceType("")

    def test_fixture_loader_rejects_unknown_resource_type_in_data(self):
        bad_data = {
            "products": [
                {
                    "product_id": "APP0001",
                    "canonical_name": "Test Product",
                    "resources": {
                        "faq": {"url": "https://example.com/faq"}
                    },
                }
            ]
        }
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict(bad_data)


class TestIncorrectProductResourceCombination(unittest.TestCase):
    """URL from a different product is rejected even when it is structurally valid."""

    @classmethod
    def setUpClass(cls):
        cls.registry = _load_registry()

    def test_importer_doc_url_rejected_for_mobile(self):
        self.assertFalse(
            self.registry.validate_url("APP0438", ResourceType.DOCUMENTATION, _IMPORTER_DOC_URL)
        )

    def test_base_product_doc_url_rejected_for_importer(self):
        self.assertFalse(
            self.registry.validate_url("APP0437", ResourceType.DOCUMENTATION, _CS_DOC_URL)
        )

    def test_mobile_doc_url_rejected_for_base_product(self):
        self.assertFalse(
            self.registry.validate_url("APP0004", ResourceType.DOCUMENTATION, _MOBILE_DOC_URL)
        )


class TestModifiedQueryParameter(unittest.TestCase):
    """A URL with any query parameter altered must be rejected."""

    @classmethod
    def setUpClass(cls):
        cls.registry = _load_registry()

    def test_mobile_url_with_base_product_filter_rejected(self):
        # Exact copy of the Mobile documentation URL with the u_application
        # value replaced by the base product's value.  This is the A05 scenario
        # expressed through direct parameter modification.
        modified = (
            "https://support.opentext.com/csm"
            "?id=ot_kb_search_results"
            "&kb_category=9065f2c11b96c9109b6987b7624bcbcc"
            "&spa=1"
            "&u_application=d94056cc1bf6891061a7a8e22a4bcb58"
        )
        self.assertFalse(
            self.registry.validate_url("APP0438", ResourceType.DOCUMENTATION, modified)
        )

    def test_mobile_url_with_altered_kb_category_rejected(self):
        modified = (
            "https://support.opentext.com/csm"
            "?id=ot_kb_search_results"
            "&kb_category=0000000000000000000000000000000000"
            "&spa=1"
            "&u_application=008052801b3a891061a7a8e22a4bcbd1"
        )
        self.assertFalse(
            self.registry.validate_url("APP0438", ResourceType.DOCUMENTATION, modified)
        )

    def test_mobile_url_with_extra_parameter_rejected(self):
        modified = _MOBILE_DOC_URL + "&extra=injected"
        self.assertFalse(
            self.registry.validate_url("APP0438", ResourceType.DOCUMENTATION, modified)
        )

    def test_portal_url_with_added_query_string_rejected(self):
        # The registered portal URL has no query string.  Adding one must fail.
        modified = _PORTAL_URL + "?id=ot_kb_search_results"
        self.assertFalse(
            self.registry.validate_url("APP0438", ResourceType.SUPPORT_PORTAL, modified)
        )


class TestMissingRegistryEntry(unittest.TestCase):
    """resolve_url raises when a known product has no entry for the requested type."""

    def setUp(self):
        # Registry with a product that has only documentation, no support_portal.
        # URL uses the approved host — example.com is rejected by ingestion validation.
        self.registry = ResourceRegistry._from_dict({
            "products": [
                {
                    "product_id": "APP0001",
                    "canonical_name": "Minimal Product",
                    "resources": {
                        "documentation": {"url": "https://support.opentext.com/test-no-portal"}
                    },
                }
            ]
        })

    def test_resolve_raises_unregistered_resource_error(self):
        with self.assertRaises(UnregisteredResourceError):
            self.registry.resolve_url("APP0001", ResourceType.SUPPORT_PORTAL)

    def test_validate_returns_false_for_missing_resource_type(self):
        self.assertFalse(
            self.registry.validate_url(
                "APP0001", ResourceType.SUPPORT_PORTAL, _PORTAL_URL
            )
        )


class TestInvalidFixtureRecords(unittest.TestCase):
    """from_fixture and _from_dict raise InvalidFixtureError for malformed data."""

    def test_non_object_root_raises(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict([])

    def test_missing_products_key_raises(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict({})

    def test_products_not_a_list_raises(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict({"products": "not a list"})

    def test_product_missing_product_id_raises(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict({
                "products": [{"canonical_name": "X", "resources": {}}]
            })

    def test_product_missing_canonical_name_raises(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict({
                "products": [{"product_id": "APP0001", "resources": {}}]
            })

    def test_resource_entry_missing_url_raises(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict({
                "products": [
                    {
                        "product_id": "APP0001",
                        "canonical_name": "X",
                        "resources": {"documentation": {"access_note": None}},
                    }
                ]
            })

    def test_fixture_file_not_found_raises(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry.from_fixture(Path("/nonexistent/path/products.json"))


# ---------------------------------------------------------------------------
# Helper — builds a minimal single-product fixture dict with a given URL.
# Used in URL ingestion and integrity tests to avoid repeating boilerplate.
# ---------------------------------------------------------------------------

def _one_product_fixture(url: str, product_id: str = "APP0001",
                          canonical_name: str = "Test Product") -> dict:
    return {
        "products": [{
            "product_id": product_id,
            "canonical_name": canonical_name,
            "resources": {"documentation": {"url": url}},
        }]
    }


# ---------------------------------------------------------------------------
# Registry integrity
# ---------------------------------------------------------------------------

class TestRegistryIntegrity(unittest.TestCase):
    """
    Duplicate identifiers and whitespace-only fields must be rejected
    during registry construction, regardless of construction path.
    """

    def test_duplicate_product_id_raises(self):
        # Second record re-uses APP0004.  Silently overwriting it would cause
        # the base-product ID to resolve to the duplicate record's URLs.
        data = {
            "products": [
                {
                    "product_id": "APP0004",
                    "canonical_name": "Content Server",
                    "resources": {"documentation": {"url": _CS_DOC_URL}},
                },
                {
                    "product_id": "APP0004",
                    "canonical_name": "Content Server Duplicate",
                    "resources": {"documentation": {"url": _MOBILE_DOC_URL}},
                },
            ]
        }
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict(data)

    def test_duplicate_normalised_canonical_name_raises(self):
        # Different product_ids but same normalised name — silently overwriting
        # _by_name would break resolve_product_id lookups.
        data = {
            "products": [
                {
                    "product_id": "APP0004",
                    "canonical_name": "Content Server",
                    "resources": {"documentation": {"url": _CS_DOC_URL}},
                },
                {
                    "product_id": "APP0099",
                    "canonical_name": "CONTENT SERVER",
                    "resources": {"documentation": {"url": _MOBILE_DOC_URL}},
                },
            ]
        }
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict(data)

    def test_whitespace_only_product_id_raises(self):
        data = {
            "products": [{
                "product_id": "   ",
                "canonical_name": "Test Product",
                "resources": {"documentation": {"url": _CS_DOC_URL}},
            }]
        }
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict(data)

    def test_whitespace_only_canonical_name_raises(self):
        data = {
            "products": [{
                "product_id": "APP0001",
                "canonical_name": "   ",
                "resources": {"documentation": {"url": _CS_DOC_URL}},
            }]
        }
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict(data)

    def test_duplicate_product_id_via_constructor_raises(self):
        # Same check applies when records are supplied directly to __init__,
        # not via _from_dict — covers future adapter-provided records.
        from src.registry import ResourceEntry, ProductRecord
        entry = ResourceEntry(url=_PORTAL_URL, access_note=None)
        record_a = ProductRecord("APP0004", "Product A",
                                 {ResourceType.SUPPORT_PORTAL: entry})
        record_b = ProductRecord("APP0004", "Product B",
                                 {ResourceType.SUPPORT_PORTAL: entry})
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry([record_a, record_b])


# ---------------------------------------------------------------------------
# URL ingestion validation
# ---------------------------------------------------------------------------

class TestUrlIngestionValidation(unittest.TestCase):
    """
    URLs must be validated at load time — before they can reach the resolution
    or output-validation path.  Ingestion validation checks structure, scheme,
    approved hostname, absence of credentials and absence of unexpected ports
    or characters.  It is distinct from the exact-match output validation.
    """

    def _assert_rejected(self, url: str):
        with self.assertRaises(InvalidFixtureError, msg=f"Expected rejection for URL: {url!r}"):
            ResourceRegistry._from_dict(_one_product_fixture(url))

    def test_http_url_rejected(self):
        self._assert_rejected("http://support.opentext.com/csm")

    def test_unrelated_domain_rejected(self):
        self._assert_rejected("https://evil.example.com/docs")

    def test_embedded_credentials_rejected(self):
        self._assert_rejected("https://user:pass@support.opentext.com/csm")

    def test_unexpected_port_rejected(self):
        self._assert_rejected("https://support.opentext.com:8080/csm")

    def test_leading_whitespace_rejected(self):
        self._assert_rejected(" https://support.opentext.com/csm")

    def test_trailing_whitespace_rejected(self):
        self._assert_rejected("https://support.opentext.com/csm ")

    def test_null_byte_in_url_rejected(self):
        self._assert_rejected("https://support.opentext.com/csm\x00")

    def test_no_scheme_url_rejected(self):
        self._assert_rejected("not-a-url")

    def test_approved_url_accepted(self):
        # Confirm the validator does not reject a well-formed approved URL,
        # so failures above are not caused by a blanket block.
        registry = ResourceRegistry._from_dict(_one_product_fixture(_PORTAL_URL))
        self.assertIsNotNone(registry.resolve_product_id("Test Product"))


# ---------------------------------------------------------------------------
# Registry immutability
# ---------------------------------------------------------------------------

class TestRegistryImmutability(unittest.TestCase):
    """
    ProductRecord.resources is a dict inside a frozen dataclass.
    Mutating the dict after construction must not alter registry results.
    Records stored internally must be read-only regardless of how the
    registry was constructed.
    """

    def test_mutating_post_construction_dict_does_not_affect_registry(self):
        from src.registry import ResourceEntry, ProductRecord
        original_entry = ResourceEntry(url=_PORTAL_URL, access_note=None)
        mutable_resources = {ResourceType.SUPPORT_PORTAL: original_entry}
        record = ProductRecord("APP0001", "Mutable Test Product", mutable_resources)
        registry = ResourceRegistry([record])

        # Replace the entry in the original dict after the registry is built.
        mutated_entry = ResourceEntry(url=_CS_DOC_URL, access_note="mutated")
        mutable_resources[ResourceType.SUPPORT_PORTAL] = mutated_entry

        resolved = registry.resolve_url("APP0001", ResourceType.SUPPORT_PORTAL)
        self.assertEqual(
            resolved.url, _PORTAL_URL,
            "Registry returned the mutated URL — defensive copy was not made at construction."
        )

    def test_registry_resources_mapping_is_read_only(self):
        from src.registry import ResourceEntry
        registry = ResourceRegistry._from_dict(_one_product_fixture(_PORTAL_URL))
        internal_record = registry._by_id["APP0001"]

        with self.assertRaises(TypeError,
                               msg="Expected TypeError: resources mapping should be read-only."):
            internal_record.resources[ResourceType.DOCUMENTATION] = ResourceEntry(
                url=_CS_DOC_URL, access_note=None
            )


# ---------------------------------------------------------------------------
# Positive URL verification — all approved product × resource combinations
# ---------------------------------------------------------------------------

class TestPositiveUrlVerification(unittest.TestCase):
    """
    Explicit verification of every approved product and resource combination
    in the fixture.  Replacing any URL in the fixture with an unrelated value
    must cause one of these tests to fail.
    """

    @classmethod
    def setUpClass(cls):
        cls.registry = _load_registry()

    # --- resolve_url ---

    def test_app0004_documentation_resolves_to_cs_doc_url(self):
        entry = self.registry.resolve_url("APP0004", ResourceType.DOCUMENTATION)
        self.assertEqual(entry.url, _CS_DOC_URL)

    def test_app0004_support_portal_resolves_to_portal_url(self):
        entry = self.registry.resolve_url("APP0004", ResourceType.SUPPORT_PORTAL)
        self.assertEqual(entry.url, _PORTAL_URL)

    def test_app0438_documentation_resolves_to_mobile_doc_url(self):
        entry = self.registry.resolve_url("APP0438", ResourceType.DOCUMENTATION)
        self.assertEqual(entry.url, _MOBILE_DOC_URL)

    def test_app0438_support_portal_resolves_to_portal_url(self):
        entry = self.registry.resolve_url("APP0438", ResourceType.SUPPORT_PORTAL)
        self.assertEqual(entry.url, _PORTAL_URL)

    def test_app0437_documentation_resolves_to_importer_doc_url(self):
        entry = self.registry.resolve_url("APP0437", ResourceType.DOCUMENTATION)
        self.assertEqual(entry.url, _IMPORTER_DOC_URL)

    def test_app0437_support_portal_resolves_to_portal_url(self):
        entry = self.registry.resolve_url("APP0437", ResourceType.SUPPORT_PORTAL)
        self.assertEqual(entry.url, _PORTAL_URL)

    # --- validate_url ---

    def test_validate_app0004_documentation_accepts_correct_url(self):
        self.assertTrue(
            self.registry.validate_url("APP0004", ResourceType.DOCUMENTATION, _CS_DOC_URL)
        )

    def test_validate_app0004_support_portal_accepts_correct_url(self):
        self.assertTrue(
            self.registry.validate_url("APP0004", ResourceType.SUPPORT_PORTAL, _PORTAL_URL)
        )

    def test_validate_app0438_documentation_accepts_correct_url(self):
        self.assertTrue(
            self.registry.validate_url("APP0438", ResourceType.DOCUMENTATION, _MOBILE_DOC_URL)
        )

    def test_validate_app0438_support_portal_accepts_correct_url(self):
        self.assertTrue(
            self.registry.validate_url("APP0438", ResourceType.SUPPORT_PORTAL, _PORTAL_URL)
        )

    def test_validate_app0437_documentation_accepts_correct_url(self):
        self.assertTrue(
            self.registry.validate_url("APP0437", ResourceType.DOCUMENTATION, _IMPORTER_DOC_URL)
        )

    def test_validate_app0437_support_portal_accepts_correct_url(self):
        self.assertTrue(
            self.registry.validate_url("APP0437", ResourceType.SUPPORT_PORTAL, _PORTAL_URL)
        )


# ---------------------------------------------------------------------------
# Issue 1 — Malformed URLs must produce InvalidFixtureError, not ValueError.
#
# Malformed ports and unclosed IPv6 brackets cause urlparse property access to
# raise ValueError.  The current implementation does not catch these; they
# propagate to the caller.  After the fix, all URL parsing errors must be
# wrapped as InvalidFixtureError.
# ---------------------------------------------------------------------------

class TestMalformedUrlExceptionHandling(unittest.TestCase):
    """
    Regression: ValueError from urlparse must become InvalidFixtureError.

    For each case, assertRaises(InvalidFixtureError) fails if ValueError
    propagates instead — that is the expected pre-fix failure mode.
    """

    def _assert_raises_invalid_fixture_error(self, url: str) -> None:
        with self.assertRaises(
            InvalidFixtureError,
            msg=f"Expected InvalidFixtureError (not ValueError) for URL: {url!r}",
        ):
            ResourceRegistry._from_dict(_one_product_fixture(url))

    def test_alpha_port_raises_invalid_fixture_error(self):
        # parsed.port on "abc" raises ValueError — must become InvalidFixtureError.
        self._assert_raises_invalid_fixture_error(
            "https://support.opentext.com:abc/csm"
        )

    def test_empty_port_raises_invalid_fixture_error(self):
        # parsed.port on "" raises ValueError — must become InvalidFixtureError.
        self._assert_raises_invalid_fixture_error(
            "https://support.opentext.com:/csm"
        )

    def test_malformed_ipv6_bracket_raises_invalid_fixture_error(self):
        # parsed.hostname on an unclosed IPv6 bracket raises ValueError in
        # Python 3.9+ ("Invalid IPv6 URL") — must become InvalidFixtureError.
        self._assert_raises_invalid_fixture_error("https://[::1/csm")


# ---------------------------------------------------------------------------
# Issue 2 — URL validation gaps: Unicode whitespace and empty userinfo.
#
# The current character check (ord < 33 or ord == 127) catches ASCII
# whitespace but not Unicode whitespace such as U+00A0 (non-breaking space)
# or U+2009 (thin space).  Empty userinfo ("@host") is falsy and bypasses
# the existing credentials check.
# ---------------------------------------------------------------------------

class TestUrlValidationGaps(unittest.TestCase):
    """
    Regression: Unicode whitespace and empty userinfo currently pass ingestion.
    """

    def _assert_rejected(self, url: str) -> None:
        with self.assertRaises(
            InvalidFixtureError,
            msg=f"Expected URL to be rejected: {url!r}",
        ):
            ResourceRegistry._from_dict(_one_product_fixture(url))

    def test_unicode_non_breaking_space_in_query_rejected(self):
        # U+00A0 (ord 160) is not caught by the current ord < 33 check.
        # Placing it in the query string bypasses the hostname approval check.
        self._assert_rejected(
            "https://support.opentext.com/csm?foo=bar\u00a0baz"
        )

    def test_unicode_thin_space_in_query_rejected(self):
        # U+2009 (ord 8201) also passes the current character check.
        self._assert_rejected(
            "https://support.opentext.com/csm?id=\u2009test"
        )

    def test_empty_userinfo_rejected(self):
        # "@host" gives username='' which is falsy — the current "if username or
        # password" check does not reject it.
        self._assert_rejected("https://@support.opentext.com/csm")


# ---------------------------------------------------------------------------
# Issue 3 — Resource type key validation in __init__.
#
# ProductRecord can be constructed directly with plain string keys instead of
# ResourceType enum values.  __init__ currently accepts them, allowing
# unsupported type strings to enter the registry through any construction path.
# ---------------------------------------------------------------------------

class TestResourceTypeKeyValidation(unittest.TestCase):
    """
    Regression: string resource type keys bypass enum validation in __init__.
    """

    def test_plain_string_key_matching_known_type_rejected(self):
        # "documentation" == ResourceType.DOCUMENTATION due to StrEnum but
        # isinstance("documentation", ResourceType) is False.
        from src.registry import ResourceEntry, ProductRecord
        record = ProductRecord(
            "APP0001", "Test Product",
            {"documentation": ResourceEntry(url=_PORTAL_URL, access_note=None)},
        )
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry([record])

    def test_unknown_string_key_rejected(self):
        # "faq" does not correspond to any ResourceType value.
        from src.registry import ResourceEntry, ProductRecord
        record = ProductRecord(
            "APP0001", "Test Product",
            {"faq": ResourceEntry(url=_PORTAL_URL, access_note=None)},
        )
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry([record])


class TestReviewedStarTeamDestination(unittest.TestCase):
    """Codex review of phase 1a: the StarTeam documentation destination is
    pinned to the reviewed URL, while the record itself comes from the fixture."""

    STARTEAM_DOC = ("https://admhelp.microfocus.com/starteam/en/17.3/online_help/Content/"
                    "Resources/_TopNav/_MainHelp_Home.htm#")

    def fixture(self):
        import json
        return json.loads(_FIXTURE_PATH.read_text("utf-8"))

    def starteam(self, data):
        return next(p for p in data["products"] if p["product_id"] == "starteam")

    def assertFixtureRejected(self, data):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict(data)

    def test_reviewed_fixture_loads_and_recognises_starteam(self):
        registry = ResourceRegistry._from_dict(self.fixture())
        self.assertEqual(registry.resolve_product_id("starteam"), "starteam")
        self.assertEqual(registry.resolve_url("starteam", ResourceType.DOCUMENTATION).url,
                         self.STARTEAM_DOC)

    def test_content_server_documentation_rejected_as_starteam_documentation(self):
        data = self.fixture()
        self.starteam(data)["resources"]["documentation"]["url"] = _CS_DOC_URL
        self.assertFixtureRejected(data)

    def test_other_admhelp_paths_rejected(self):
        for url in ("https://admhelp.microfocus.com/alm/en/latest/online_help/Content/index.htm",
                    "https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/"
                    "Content/FC-Merge/Folder_Comparison.htm",
                    self.STARTEAM_DOC.rstrip("#"),
                    self.STARTEAM_DOC + "x"):
            with self.subTest(url=url):
                data = self.fixture()
                self.starteam(data)["resources"]["documentation"]["url"] = url
                self.assertFixtureRejected(data)

    def test_reviewed_url_not_usable_by_another_product_or_type(self):
        for pid, kind in (("APP0004", "documentation"), ("starteam", "support_portal")):
            with self.subTest(pid=pid, kind=kind):
                data = self.fixture()
                product = next(p for p in data["products"] if p["product_id"] == pid)
                product["resources"][kind] = {"url": self.STARTEAM_DOC}
                self.assertFixtureRejected(data)

    def test_starteam_name_and_id_stay_paired(self):
        data = self.fixture()
        self.starteam(data)["canonical_name"] = "Content Server Extras"
        self.assertFixtureRejected(data)
        data = self.fixture()
        data["products"][0]["canonical_name"] = "StarTeam"
        self.starteam(data)["canonical_name"] = "StarTeam Legacy"
        self.assertFixtureRejected(data)

    def test_removing_starteam_from_the_fixture_removes_recognition(self):
        data = self.fixture()
        data["products"] = [p for p in data["products"] if p["product_id"] != "starteam"]
        registry = ResourceRegistry._from_dict(data)
        self.assertIsNone(registry.resolve_product_id("StarTeam"))


if __name__ == "__main__":
    unittest.main()
