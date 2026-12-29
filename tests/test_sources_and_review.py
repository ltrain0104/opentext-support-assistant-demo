"""
Session 3 review scenarios at the registry and policy level (standard library).

- Directory snapshot metadata and per-product source pages for attribution.
- Initial ambiguity with a tentative canonical name keeps validated facts.
"""

import unittest
from pathlib import Path

from src.conversation import (
    ConversationState,
    ParsedIntent,
    ResponseAction,
    SymptomCategory,
    apply_intent,
)
from src.registry import InvalidFixtureError, ProductRecord, ResourceEntry, ResourceRegistry
from src.resource_types import ResourceType

FIXTURE_PATH = Path(__file__).parent.parent / "fixtures" / "products.json"
PORTAL_URL = "https://support.opentext.com/csm"


class TestDirectorySnapshot(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_snapshot_exposes_observed_date(self):
        self.assertEqual(self.registry.snapshot.observed, "2026-12-13")

    def test_downloads_and_knowledge_are_bound_to_product_and_destination(self):
        filters = {
            "APP0004": "d94056cc1bf6891061a7a8e22a4bcb58",
            "APP0438": "008052801b3a891061a7a8e22a4bcbd1",
            "APP0437": "11909e801b3a891061a7a8e22a4bcb82",
        }
        for pid, key in filters.items():
            urls = {
                ResourceType.DOWNLOADS: f"{PORTAL_URL}?id=product_download&sys_id={key}",
                ResourceType.KNOWLEDGE: (
                    f"{PORTAL_URL}?id=ot_kb_search_results"
                    f"&kb_category=f3a10f1a87ca591028eafe28cebb3566&spa=1&u_application={key}"
                ),
            }
            for kind, url in urls.items():
                self.assertEqual(self.registry.resolve_url(pid, kind).url, url)
                for other in filters:
                    for candidate in ResourceType:
                        self.assertEqual(self.registry.validate_url(other, candidate, url),
                                         (other, candidate) == (pid, kind))

    def test_snapshot_exposes_directory_source(self):
        self.assertEqual(
            self.registry.snapshot.source, "https://my.opentext.com/support/products/"
        )

    def test_source_page_is_session_one_product_page(self):
        self.assertEqual(
            self.registry.get_source_page("APP0438"),
            "https://my.opentext.com/support/products/APP0438",
        )

    def test_each_product_has_its_own_source_page(self):
        pages = {self.registry.get_source_page(pid) for pid in ("APP0004", "APP0437", "APP0438")}
        self.assertEqual(len(pages), 3)

    def test_source_page_is_not_a_support_destination(self):
        # Source pages are attribution, never a resource the model can select.
        for rt in ResourceType:
            self.assertFalse(self.registry.validate_url(
                "APP0438", rt, "https://my.opentext.com/support/products/APP0438"
            ))

    def test_unknown_product_has_no_source_page(self):
        self.assertIsNone(self.registry.get_source_page("APP9999"))

    def test_product_names_are_canonical_and_complete(self):
        self.assertEqual(
            set(self.registry.product_names()),
            # StarTeam added in phase 1a from its observed directory page.
            {"Content Server", "Content Server Mobile", "Content Server Importer", "StarTeam"},
        )

    def test_records_without_snapshot_still_construct(self):
        registry = ResourceRegistry([ProductRecord(
            "X1", "Example", {ResourceType.SUPPORT_PORTAL: ResourceEntry(PORTAL_URL, None)}
        )])
        self.assertIsNone(registry.snapshot)
        self.assertIsNone(registry.get_source_page("X1"))

    def test_source_page_on_unapproved_host_rejected(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry([ProductRecord(
                "X1", "Example",
                {ResourceType.SUPPORT_PORTAL: ResourceEntry(PORTAL_URL, None)},
                source_page="https://evil.example/support/products/X1",
            )])

    def test_source_page_must_be_https(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict({"products": [{
                "product_id": "X1", "canonical_name": "Example",
                "source_page": "http://my.opentext.com/support/products/X1",
                "resources": {"support_portal": {"url": PORTAL_URL}},
            }]})

    def test_non_string_observed_date_rejected(self):
        with self.assertRaises(InvalidFixtureError):
            ResourceRegistry._from_dict({"observed": 20261212, "products": []})


class TestTentativeNameBeforeIdentification(unittest.TestCase):
    """On 23c0b3f only a null product kept the issue facts.  Both should."""

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)
        self.facts = dict(
            has_symptom=True,
            symptom_category=SymptomCategory.CANNOT_OPEN_FILES,
            sign_in_working=True,
            error_code="E42",
            affected_users=6,
        )

    def _first_turn(self, product_name):
        return apply_intent(
            ConversationState(),
            ParsedIntent(product_name=product_name, is_ambiguous=True, **self.facts),
            self.registry,
        )

    def test_null_product_keeps_facts(self):
        state, response = self._first_turn(None)
        self.assertEqual(response.action, ResponseAction.CLARIFY)
        self.assertEqual((state.error_code, state.affected_users), ("E42", 6))

    def test_tentative_canonical_name_keeps_facts(self):
        state, response = self._first_turn("Content Server Mobile")
        self.assertEqual(response.action, ResponseAction.CLARIFY)
        self.assertIsNone(state.product_id)
        self.assertTrue(state.has_symptom)
        self.assertIs(state.sign_in_working, True)
        self.assertEqual(state.symptom_category, SymptomCategory.CANNOT_OPEN_FILES)
        self.assertEqual((state.error_code, state.affected_users), ("E42", 6))

    def test_tentative_name_then_selection_builds_complete_draft(self):
        state, _ = self._first_turn("Content Server Mobile")
        state, response = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertEqual(response.action, ResponseAction.PREPARE_HANDOFF)
        draft = response.handoff_draft
        self.assertEqual(draft.product_id, "APP0438")
        self.assertEqual((draft.error_code, draft.affected_users), ("E42", 6))
        self.assertIs(draft.sign_in_working, True)

    def test_tentative_name_never_selects_the_product(self):
        state, _ = self._first_turn("Content Server")
        self.assertIsNone(state.product_id)

    def test_unsafe_facts_still_filtered_before_identification(self):
        state, _ = apply_intent(
            ConversationState(),
            ParsedIntent(product_name="Content Server Mobile", is_ambiguous=True,
                         error_code="DROP TABLE;", affected_users=True),
            self.registry,
        )
        self.assertIsNone(state.error_code)
        self.assertIsNone(state.affected_users)

    def test_switch_from_confirmed_product_stays_isolated(self):
        confirmed, _ = apply_intent(
            ConversationState(),
            ParsedIntent(product_name="Content Server Mobile", has_symptom=True),
            self.registry,
        )
        state, response = apply_intent(
            confirmed,
            ParsedIntent(product_name="Content Server", is_ambiguous=True, error_code="E99"),
            self.registry,
        )
        self.assertEqual(response.action, ResponseAction.CLARIFY)
        self.assertEqual(state.product_id, "APP0438")
        self.assertIsNone(state.error_code)


if __name__ == "__main__":
    unittest.main()
