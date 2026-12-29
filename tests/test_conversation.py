"""
Conversation policy tests.

All tests use structured inputs (ParsedIntent) and synthetic search
outcomes (SearchOutcome set directly on ConversationState).  No model
calls, no live API access, no external services.

Naming convention follows test_registry.py.  Each class maps to one
acceptance case or one behavioral property.  setUp builds shared
fixtures; individual tests stay short and single-assertion.
"""

import unittest
from pathlib import Path

from src.conversation import (
    ConversationState,
    HandoffDraft,
    ParsedIntent,
    PolicyResponse,
    ResponseAction,
    SearchOutcome,
    SymptomCategory,
    apply_intent,
)
from src.registry import ResourceRegistry
from src.resource_types import ResourceType

FIXTURE_PATH = Path(__file__).parent.parent / "fixtures" / "products.json"

MOBILE_DOC_URL = (
    "https://support.opentext.com/csm?id=ot_kb_search_results"
    "&kb_category=9065f2c11b96c9109b6987b7624bcbcc"
    "&spa=1&u_application=008052801b3a891061a7a8e22a4bcbd1"
)
CS_DOC_URL = (
    "https://support.opentext.com/csm?id=ot_kb_search_results"
    "&kb_category=9065f2c11b96c9109b6987b7624bcbcc"
    "&spa=1&u_application=d94056cc1bf6891061a7a8e22a4bcb58"
)
IMPORTER_DOC_URL = (
    "https://support.opentext.com/csm?id=ot_kb_search_results"
    "&kb_category=9065f2c11b96c9109b6987b7624bcbcc"
    "&spa=1&u_application=11909e801b3a891061a7a8e22a4bcb82"
)
PORTAL_URL = "https://support.opentext.com/csm"


# ---------------------------------------------------------------------------
# A04 — Ambiguous product: clarification must precede product selection
# ---------------------------------------------------------------------------

class TestA04AmbiguousProduct(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_ambiguous_phrase_returns_clarify(self):
        state = ConversationState()
        intent = ParsedIntent(product_name="Content Server add-on", is_ambiguous=True)
        _, response = apply_intent(state, intent, self.registry)
        self.assertEqual(response.action, ResponseAction.CLARIFY)

    def test_ambiguous_phrase_does_not_set_product_id(self):
        state = ConversationState()
        intent = ParsedIntent(product_name="Content Server add-on", is_ambiguous=True)
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertIsNone(new_state.product_id)

    def test_valid_name_with_ambiguity_signal_does_not_resolve(self):
        # Even if "Content Server" would match APP0004, the ambiguity flag
        # from the extraction layer prevents silent product selection.
        state = ConversationState()
        intent = ParsedIntent(product_name="Content Server", is_ambiguous=True)
        new_state, response = apply_intent(state, intent, self.registry)
        self.assertEqual(response.action, ResponseAction.CLARIFY)
        self.assertIsNone(new_state.product_id)

    def test_clarify_response_has_no_resource_url(self):
        state = ConversationState()
        intent = ParsedIntent(product_name="Content Server add-on", is_ambiguous=True)
        _, response = apply_intent(state, intent, self.registry)
        self.assertIsNone(response.resource_url)


# ---------------------------------------------------------------------------
# A02 — Clear product identification returns verified resource
# ---------------------------------------------------------------------------

class TestA02ProductResolution(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_mobile_documentation_request_returns_resource(self):
        state = ConversationState()
        intent = ParsedIntent(
            product_name="Content Server Mobile",
            resource_type=ResourceType.DOCUMENTATION,
        )
        _, response = apply_intent(state, intent, self.registry)
        self.assertEqual(response.action, ResponseAction.RETURN_RESOURCE)
        self.assertEqual(response.resource_url, MOBILE_DOC_URL)

    def test_mobile_documentation_includes_access_note(self):
        state = ConversationState()
        intent = ParsedIntent(
            product_name="Content Server Mobile",
            resource_type=ResourceType.DOCUMENTATION,
        )
        _, response = apply_intent(state, intent, self.registry)
        self.assertIsNotNone(response.access_note)
        self.assertIn("sign", response.access_note.lower())

    def test_no_version_question_for_simple_resource_lookup(self):
        # Requesting documentation for a known product: no symptom present,
        # so no version question should be asked regardless of sensitivity.
        state = ConversationState(evidence_version_sensitive=True)
        intent = ParsedIntent(
            product_name="Content Server Mobile",
            resource_type=ResourceType.DOCUMENTATION,
        )
        _, response = apply_intent(state, intent, self.registry)
        self.assertNotEqual(response.action, ResponseAction.CLARIFY)

    def test_ambiguous_then_resolved_returns_resource(self):
        state = ConversationState()
        # Turn 1: ambiguous
        state, _ = apply_intent(
            state,
            ParsedIntent(product_name="add-on", is_ambiguous=True),
            self.registry,
        )
        # Turn 2: unambiguous identification
        state, response = apply_intent(
            state,
            ParsedIntent(
                product_name="Content Server Mobile",
                resource_type=ResourceType.DOCUMENTATION,
            ),
            self.registry,
        )
        self.assertEqual(response.action, ResponseAction.RETURN_RESOURCE)
        self.assertEqual(response.resource_url, MOBILE_DOC_URL)


# ---------------------------------------------------------------------------
# A07 — Version supplied does not produce a lifecycle or entitlement claim
# ---------------------------------------------------------------------------

class TestA07NoEntitlementClaim(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_no_product_with_version_query_returns_clarify(self):
        state = ConversationState()
        intent = ParsedIntent(version="16.2")
        _, response = apply_intent(state, intent, self.registry)
        self.assertEqual(response.action, ResponseAction.CLARIFY)

    def test_product_and_version_does_not_produce_lifecycle_claim(self):
        # A directory entry cannot prove lifecycle status.  The response must
        # supply a resource but set no lifecycle_note.  Checking field absence
        # is insufficient; check the actual value and that a resource is returned.
        state = ConversationState()
        intent = ParsedIntent(product_name="Content Server Mobile", version="16.2")
        _, response = apply_intent(state, intent, self.registry)
        self.assertIsNone(response.lifecycle_note)
        self.assertIsNotNone(response.resource_url)


# ---------------------------------------------------------------------------
# A08 — Denied search never becomes a claim of zero matches
# ---------------------------------------------------------------------------

class TestA08SearchOutcomes(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def _mobile_symptom_state(self, outcome: SearchOutcome) -> ConversationState:
        return ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            search_outcome=outcome,
        )

    def test_denied_search_note_does_not_say_no_matches(self):
        state = self._mobile_symptom_state(SearchOutcome.DENIED)
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNotNone(response.search_note)
        self.assertNotIn("no match", response.search_note.lower())

    def test_denied_search_returns_a_registry_url(self):
        state = self._mobile_symptom_state(SearchOutcome.DENIED)
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNotNone(response.resource_url)
        self.assertTrue(response.resource_url.startswith("https://support.opentext.com"))

    def test_no_matches_note_is_distinct_from_denied(self):
        denied_state = self._mobile_symptom_state(SearchOutcome.DENIED)
        no_match_state = self._mobile_symptom_state(SearchOutcome.NO_MATCHES)
        _, denied_resp = apply_intent(denied_state, ParsedIntent(), self.registry)
        _, no_match_resp = apply_intent(no_match_state, ParsedIntent(), self.registry)
        self.assertNotEqual(denied_resp.search_note, no_match_resp.search_note)

    def test_unavailable_outcome_distinct_from_denied(self):
        denied_state = self._mobile_symptom_state(SearchOutcome.DENIED)
        unavail_state = self._mobile_symptom_state(SearchOutcome.UNAVAILABLE)
        _, denied_resp = apply_intent(denied_state, ParsedIntent(), self.registry)
        _, unavail_resp = apply_intent(unavail_state, ParsedIntent(), self.registry)
        self.assertNotEqual(denied_resp.search_note, unavail_resp.search_note)

    def test_no_matches_note_may_say_no_matches(self):
        state = self._mobile_symptom_state(SearchOutcome.NO_MATCHES)
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNotNone(response.search_note)
        self.assertIn("no match", response.search_note.lower())

    def test_not_attempted_has_no_search_note(self):
        state = self._mobile_symptom_state(SearchOutcome.NOT_ATTEMPTED)
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNone(response.search_note)


# ---------------------------------------------------------------------------
# A11/A12 — Version question logic: ask once, track pending, do not repeat
# ---------------------------------------------------------------------------

class TestVersionQuestionLogic(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def _mobile_symptom_state(self, **kwargs) -> ConversationState:
        # search_outcome=RESULTS models the realistic state: version-sensitive
        # evidence was returned, so a version question is warranted.
        # Tests that model denied/unavailable/no-matches are in TestE1E2E3.
        return ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            sign_in_working=True,
            evidence_version_sensitive=True,
            search_outcome=SearchOutcome.RESULTS,
            **kwargs,
        )

    def test_symptom_with_version_sensitive_evidence_asks_version(self):
        state = self._mobile_symptom_state()
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertEqual(response.action, ResponseAction.CLARIFY)

    def test_version_question_sets_pending_flag(self):
        state = self._mobile_symptom_state()
        new_state, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertEqual(response.action, ResponseAction.CLARIFY)
        self.assertTrue(new_state.version_pending)

    def test_version_pending_additional_fact_does_not_re_ask_version(self):
        # Version was already asked.  Customer adds impact only.
        # Policy must not emit another version CLARIFY.
        state = self._mobile_symptom_state(version_pending=True)
        intent = ParsedIntent(affected_users=6)
        _, response = apply_intent(state, intent, self.registry)
        self.assertNotEqual(response.action, ResponseAction.CLARIFY)

    def test_version_pending_stays_true_when_impact_added(self):
        state = self._mobile_symptom_state(version_pending=True)
        intent = ParsedIntent(affected_users=6)
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertTrue(new_state.version_pending)

    def test_impact_updated_while_version_pending(self):
        state = self._mobile_symptom_state(version_pending=True)
        intent = ParsedIntent(affected_users=6)
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertEqual(new_state.affected_users, 6)

    def test_version_unavailable_does_not_re_ask_version(self):
        state = self._mobile_symptom_state(version_unavailable=True)
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertNotEqual(response.action, ResponseAction.CLARIFY)

    def test_version_not_inferred_unavailable_from_missing_in_turn(self):
        # Customer adds affected_users but no version: version_unavailable must stay False.
        state = self._mobile_symptom_state(version_pending=True)
        intent = ParsedIntent(affected_users=6)
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertFalse(new_state.version_unavailable)

    def test_version_supplied_later_clears_pending(self):
        state = self._mobile_symptom_state(version_pending=True)
        intent = ParsedIntent(version="16.2")
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertFalse(new_state.version_pending)
        self.assertEqual(new_state.version, "16.2")


# ---------------------------------------------------------------------------
# A15 — Handoff when version is unavailable: safe draft with known facts
# ---------------------------------------------------------------------------

class TestA15HandoffDraft(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)
        # State after: Mobile confirmed, symptom known, sign-in works,
        # version was asked and customer said they cannot find it.
        self.state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            sign_in_working=True,
            version_unavailable=True,
            version_pending=False,
            evidence_version_sensitive=True,
            error_code="E42",
            affected_users=6,
        )

    def test_version_unavailable_produces_prepare_handoff(self):
        _, response = apply_intent(self.state, ParsedIntent(), self.registry)
        self.assertEqual(response.action, ResponseAction.PREPARE_HANDOFF)

    def test_draft_includes_error_code(self):
        _, response = apply_intent(self.state, ParsedIntent(), self.registry)
        self.assertIsNotNone(response.handoff_draft)
        self.assertEqual(response.handoff_draft.error_code, "E42")

    def test_draft_includes_affected_users(self):
        _, response = apply_intent(self.state, ParsedIntent(), self.registry)
        self.assertEqual(response.handoff_draft.affected_users, 6)

    def test_draft_retains_sign_in_working(self):
        _, response = apply_intent(self.state, ParsedIntent(), self.registry)
        self.assertTrue(response.handoff_draft.sign_in_working)

    def test_draft_retains_has_symptom_flag(self):
        _, response = apply_intent(self.state, ParsedIntent(), self.registry)
        self.assertTrue(response.handoff_draft.has_symptom)

    def test_draft_includes_resource_url(self):
        _, response = apply_intent(self.state, ParsedIntent(), self.registry)
        self.assertIsNotNone(response.handoff_draft.resource_url)
        self.assertTrue(
            response.handoff_draft.resource_url.startswith("https://support.opentext.com")
        )

    def test_draft_includes_access_note_for_mobile(self):
        _, response = apply_intent(self.state, ParsedIntent(), self.registry)
        self.assertIsNotNone(response.handoff_draft.access_note)

    def test_draft_does_not_claim_ticket_submitted(self):
        _, response = apply_intent(self.state, ParsedIntent(), self.registry)
        draft = response.handoff_draft
        self.assertFalse(hasattr(draft, "ticket_id"))
        self.assertFalse(hasattr(draft, "submitted"))


# ---------------------------------------------------------------------------
# Product change — switching product clears incompatible issue state
# ---------------------------------------------------------------------------

class TestProductChange(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_product_change_clears_version(self):
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            version="16.2",
        )
        intent = ParsedIntent(product_name="Content Server Importer")
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertEqual(new_state.product_id, "APP0437")
        self.assertIsNone(new_state.version)

    def test_product_change_clears_error_code(self):
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            error_code="E42",
        )
        intent = ParsedIntent(product_name="Content Server Importer")
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertIsNone(new_state.error_code)

    def test_product_change_clears_affected_users(self):
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            affected_users=6,
        )
        intent = ParsedIntent(product_name="Content Server Importer")
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertIsNone(new_state.affected_users)

    def test_product_change_applies_new_facts_in_same_turn(self):
        # Switch from Mobile to Importer while also supplying a new error code.
        # The new error code belongs to the Importer issue, not the old Mobile issue.
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            error_code="OLD01",
        )
        intent = ParsedIntent(product_name="Content Server Importer", error_code="IMP99")
        new_state, _ = apply_intent(state, intent, self.registry)
        self.assertEqual(new_state.product_id, "APP0437")
        self.assertEqual(new_state.error_code, "IMP99")

    def test_product_change_clears_mobile_url_from_response(self):
        # After switching to Importer, the response must not contain the Mobile URL.
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            resource_type=ResourceType.DOCUMENTATION,
        )
        intent = ParsedIntent(
            product_name="Content Server Importer",
            resource_type=ResourceType.DOCUMENTATION,
        )
        _, response = apply_intent(state, intent, self.registry)
        self.assertNotEqual(response.resource_url, MOBILE_DOC_URL)
        self.assertEqual(response.resource_url, IMPORTER_DOC_URL)


# ---------------------------------------------------------------------------
# Isolation — conversations do not share state
# ---------------------------------------------------------------------------

class TestConversationIsolation(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_new_conversation_state_starts_empty(self):
        state = ConversationState()
        self.assertIsNone(state.product_id)
        self.assertIsNone(state.version)
        self.assertFalse(state.has_symptom)

    def test_two_conversations_do_not_share_state(self):
        state_a = ConversationState()
        state_b = ConversationState()
        # Confirm Mobile in conversation A
        state_a, _ = apply_intent(
            state_a,
            ParsedIntent(product_name="Content Server Mobile"),
            self.registry,
        )
        # Conversation B must not inherit conversation A's product
        self.assertIsNone(state_b.product_id)
        self.assertEqual(state_a.product_id, "APP0438")

    def test_apply_intent_does_not_mutate_input_state(self):
        original = ConversationState()
        apply_intent(
            original,
            ParsedIntent(product_name="Content Server Mobile"),
            self.registry,
        )
        self.assertIsNone(original.product_id)


# ---------------------------------------------------------------------------
# Draft field safety — secrets and internal URLs are excluded
# ---------------------------------------------------------------------------

class TestDraftFieldSafety(unittest.TestCase):
    """Sensitive data must not reach the handoff draft.

    With affected_users stored as a validated integer, free-text contact
    details and credentials cannot be supplied via that field.  The tests
    below verify range validation (the positive-validation contract) and
    that the error_code field still rejects token-like strings.
    """

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def _handoff_state(self, **kwargs) -> ConversationState:
        return ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version_unavailable=True,
            **kwargs,
        )

    def test_valid_affected_users_included_in_draft(self):
        state = self._handoff_state(affected_users=6)
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertEqual(response.handoff_draft.affected_users, 6)

    def test_zero_affected_users_excluded_from_draft(self):
        # Zero is not a valid count; must not reach the draft.
        state = self._handoff_state(affected_users=0)
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNone(response.handoff_draft.affected_users)

    def test_excessive_affected_users_excluded_from_draft(self):
        state = self._handoff_state(affected_users=10000)
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNone(response.handoff_draft.affected_users)

    def test_none_affected_users_produces_none_in_draft(self):
        state = self._handoff_state()  # affected_users not set
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNone(response.handoff_draft.affected_users)

    def test_invalid_error_code_excluded_from_draft(self):
        # An error code that looks like a bearer token must be excluded.
        state = self._handoff_state(error_code="Bearer token123")
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNone(response.handoff_draft.error_code)

    def test_valid_error_code_included_in_draft(self):
        state = self._handoff_state(error_code="E42")
        _, response = apply_intent(state, ParsedIntent(), self.registry)
        self.assertEqual(response.handoff_draft.error_code, "E42")


# ---------------------------------------------------------------------------
# P1, P2 — Ambiguous or unregistered product mention after confirmed product
# ---------------------------------------------------------------------------

class TestP1P2ProductClarificationPending(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)
        self.mobile_state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            resource_type=ResourceType.DOCUMENTATION,
        )

    def test_p1_ambiguous_mention_after_confirmed_product_returns_clarify(self):
        _, resp = apply_intent(
            self.mobile_state,
            ParsedIntent(product_name="Content Server", is_ambiguous=True),
            self.registry,
        )
        self.assertEqual(resp.action, ResponseAction.CLARIFY)

    def test_p1_ambiguous_mention_after_confirmed_product_has_no_resource_url(self):
        _, resp = apply_intent(
            self.mobile_state,
            ParsedIntent(product_name="Content Server", is_ambiguous=True),
            self.registry,
        )
        self.assertIsNone(resp.resource_url)

    def test_p1_ambiguous_mention_sets_product_clarification_pending(self):
        new_state, _ = apply_intent(
            self.mobile_state,
            ParsedIntent(product_name="Content Server", is_ambiguous=True),
            self.registry,
        )
        self.assertTrue(new_state.product_clarification_pending)

    def test_p2_unregistered_product_after_confirmed_product_returns_clarify(self):
        _, resp = apply_intent(
            self.mobile_state,
            ParsedIntent(product_name="Content Server Enterprise Edition"),
            self.registry,
        )
        self.assertEqual(resp.action, ResponseAction.CLARIFY)

    def test_p2_unregistered_product_after_confirmed_product_has_no_resource_url(self):
        _, resp = apply_intent(
            self.mobile_state,
            ParsedIntent(product_name="Content Server Enterprise Edition"),
            self.registry,
        )
        self.assertIsNone(resp.resource_url)

    def test_no_new_product_mention_on_confirmed_product_is_ordinary_followup(self):
        # A turn with no product_name does NOT trigger clarification.
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            resource_type=ResourceType.DOCUMENTATION,
        )
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertNotEqual(resp.action, ResponseAction.CLARIFY)


# ---------------------------------------------------------------------------
# P3 — Resource type preserved after product clarification
# ---------------------------------------------------------------------------

class TestP3ResourceTypePreserved(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_p3_resource_type_preserved_when_product_identified_after_clarification(self):
        # Turn 1: customer requests documentation (product unknown).
        state = ConversationState(resource_type=ResourceType.DOCUMENTATION)
        # Turn 2: ambiguous product mention triggers clarification.
        state, _ = apply_intent(
            state, ParsedIntent(product_name="add-on", is_ambiguous=True), self.registry
        )
        # Turn 3: unambiguous identification.
        state, resp = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertEqual(resp.action, ResponseAction.RETURN_RESOURCE)
        self.assertEqual(resp.resource_url, MOBILE_DOC_URL)

    def test_p3_access_note_preserved_with_resource_type(self):
        state = ConversationState(resource_type=ResourceType.DOCUMENTATION)
        state, _ = apply_intent(
            state, ParsedIntent(product_name="add-on", is_ambiguous=True), self.registry
        )
        state, resp = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertIsNotNone(resp.access_note)
        self.assertIn("sign", resp.access_note.lower())


# ---------------------------------------------------------------------------
# P4 — Facts accumulated before first product identification are preserved
# ---------------------------------------------------------------------------

class TestP4FactsPreservedOnFirstIdentification(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_p4_error_code_preserved_on_first_product_identification(self):
        state = ConversationState()
        state, _ = apply_intent(
            state,
            ParsedIntent(has_symptom=True, sign_in_working=True, error_code="E42"),
            self.registry,
        )
        state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertEqual(state.error_code, "E42")

    def test_p4_sign_in_working_preserved_on_first_product_identification(self):
        state = ConversationState()
        state, _ = apply_intent(
            state, ParsedIntent(has_symptom=True, sign_in_working=True), self.registry
        )
        state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertTrue(state.sign_in_working)

    def test_p4_has_symptom_preserved_on_first_product_identification(self):
        state = ConversationState()
        state, _ = apply_intent(state, ParsedIntent(has_symptom=True), self.registry)
        state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertTrue(state.has_symptom)

    def test_p4_resource_type_preserved_on_first_product_identification(self):
        state = ConversationState(resource_type=ResourceType.DOCUMENTATION)
        state, resp = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertEqual(resp.action, ResponseAction.RETURN_RESOURCE)
        self.assertEqual(resp.resource_url, MOBILE_DOC_URL)

    def test_product_change_from_known_product_still_clears_state(self):
        # P4 must not weaken the existing product-change behaviour.
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            error_code="E42",
            has_symptom=True,
        )
        state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Importer"), self.registry
        )
        self.assertIsNone(state.error_code)
        self.assertFalse(state.has_symptom)


# ---------------------------------------------------------------------------
# E1, E2, E3 — Stale evidence flag must not trigger a version question
# ---------------------------------------------------------------------------

class TestE1E2E3SearchOutcomeVersionQuestion(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def _stale_state(self, outcome: SearchOutcome) -> ConversationState:
        return ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            evidence_version_sensitive=True,
            search_outcome=outcome,
        )

    def test_e1_denied_with_stale_sensitivity_flag_does_not_ask_version(self):
        _, resp = apply_intent(self._stale_state(SearchOutcome.DENIED), ParsedIntent(), self.registry)
        self.assertNotEqual(resp.action, ResponseAction.CLARIFY)

    def test_e2_unavailable_with_stale_sensitivity_flag_does_not_ask_version(self):
        _, resp = apply_intent(self._stale_state(SearchOutcome.UNAVAILABLE), ParsedIntent(), self.registry)
        self.assertNotEqual(resp.action, ResponseAction.CLARIFY)

    def test_e3_no_matches_with_stale_sensitivity_flag_does_not_ask_version(self):
        _, resp = apply_intent(self._stale_state(SearchOutcome.NO_MATCHES), ParsedIntent(), self.registry)
        self.assertNotEqual(resp.action, ResponseAction.CLARIFY)

    def test_e1_denied_still_returns_registry_url_not_no_matches_note(self):
        _, resp = apply_intent(self._stale_state(SearchOutcome.DENIED), ParsedIntent(), self.registry)
        self.assertIsNotNone(resp.resource_url)
        self.assertIsNotNone(resp.search_note)
        self.assertNotIn("no match", resp.search_note.lower())

    def test_results_outcome_does_ask_version_when_flag_is_set(self):
        # Only RESULTS justifies the version question.
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            evidence_version_sensitive=True,
            search_outcome=SearchOutcome.RESULTS,
        )
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertEqual(resp.action, ResponseAction.CLARIFY)


# ---------------------------------------------------------------------------
# V1 — Component change invalidates the version bound to the old component
# ---------------------------------------------------------------------------

class TestV1ComponentChangeInvalidatesVersion(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_v1_component_change_clears_version(self):
        state = ConversationState(
            product_id="APP0438",
            version="16.2",
            version_component="Mobile client",
        )
        new_state, _ = apply_intent(state, ParsedIntent(component="server"), self.registry)
        self.assertIsNone(new_state.version)

    def test_v1_new_component_stored_after_change(self):
        state = ConversationState(
            product_id="APP0438",
            version="16.2",
            version_component="Mobile client",
        )
        new_state, _ = apply_intent(state, ParsedIntent(component="server"), self.registry)
        self.assertEqual(new_state.version_component, "server")

    def test_v1_version_in_same_turn_as_component_change_is_applied(self):
        # New version for new component supplied in the same turn.
        state = ConversationState(
            product_id="APP0438",
            version="16.2",
            version_component="Mobile client",
        )
        new_state, _ = apply_intent(
            state, ParsedIntent(component="server", version="17.0"), self.registry
        )
        self.assertEqual(new_state.version, "17.0")
        self.assertEqual(new_state.version_component, "server")

    def test_same_component_does_not_clear_version(self):
        # Supplying the same component again must not clear a known version.
        state = ConversationState(
            product_id="APP0438",
            version="16.2",
            version_component="Mobile client",
        )
        new_state, _ = apply_intent(state, ParsedIntent(component="Mobile client"), self.registry)
        self.assertEqual(new_state.version, "16.2")


# ---------------------------------------------------------------------------
# V2 — version_unavailable supersedes a previously known version
# ---------------------------------------------------------------------------

class TestV2ConflictingVersionUpdate(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_v2_version_unavailable_clears_previously_known_version(self):
        state = ConversationState(product_id="APP0438", version="16.2")
        new_state, _ = apply_intent(state, ParsedIntent(version_unavailable=True), self.registry)
        self.assertIsNone(new_state.version)

    def test_v2_version_unavailable_flag_is_set(self):
        state = ConversationState(product_id="APP0438", version="16.2")
        new_state, _ = apply_intent(state, ParsedIntent(version_unavailable=True), self.registry)
        self.assertTrue(new_state.version_unavailable)

    def test_v2_draft_does_not_hold_both_version_and_unavailable_flag(self):
        # Even if state is internally inconsistent (direct construction), draft
        # must never represent the same field as both known and unavailable.
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version="16.2",
            version_unavailable=True,
        )
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        if resp.handoff_draft is not None:
            self.assertFalse(
                resp.handoff_draft.version is not None
                and resp.handoff_draft.version_unavailable,
                "Draft must not show both a known version and version_unavailable=True.",
            )


# ---------------------------------------------------------------------------
# S1, S2 — Unsafe version and component strings are rejected before storage
# ---------------------------------------------------------------------------

class TestS1S2UnsafeVersionComponent(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_s1_url_as_version_is_rejected(self):
        state = ConversationState(product_id="APP0438")
        new_state, _ = apply_intent(
            state, ParsedIntent(version="https://private.example.invalid"), self.registry
        )
        self.assertIsNone(new_state.version)

    def test_s1_url_version_does_not_appear_in_draft(self):
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version_unavailable=True,
        )
        _, resp = apply_intent(
            state,
            ParsedIntent(version="https://private.example.invalid"),
            self.registry,
        )
        if resp.handoff_draft is not None:
            self.assertNotEqual(
                resp.handoff_draft.version, "https://private.example.invalid"
            )

    def test_s2_newline_in_component_is_rejected(self):
        state = ConversationState(product_id="APP0438")
        new_state, _ = apply_intent(
            state, ParsedIntent(component="server\nmalicious"), self.registry
        )
        self.assertIsNone(new_state.version_component)

    def test_s2_unsafe_component_does_not_appear_in_clarification_question(self):
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            evidence_version_sensitive=True,
            search_outcome=SearchOutcome.RESULTS,
        )
        new_state, resp = apply_intent(
            state, ParsedIntent(component="server\nmalicious"), self.registry
        )
        if resp.action == ResponseAction.CLARIFY and resp.clarification_question:
            self.assertNotIn("malicious", resp.clarification_question)
            self.assertNotIn("\n", resp.clarification_question)


# ---------------------------------------------------------------------------
# S3, S4 — Email addresses and control characters in impact and error code
# ---------------------------------------------------------------------------

class TestS3S4FieldValidation(unittest.TestCase):
    """S3: contact details must not reach the draft.
    S4: error codes with control characters must be rejected.

    With affected_users as a validated integer, contact strings (phone,
    email) cannot be stored in that field.  S3 now verifies that a valid
    count is accepted and that an independent safe field (error_code) is
    unaffected.  S4 retains the original newline-in-error-code assertions.
    """

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def _handoff_state(self, **kwargs) -> ConversationState:
        return ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version_unavailable=True,
            **kwargs,
        )

    def test_s3_valid_count_and_error_code_both_reach_draft(self):
        # Contact details cannot be stored (integer field); a valid count and
        # a valid error code must both appear in the draft.
        state = self._handoff_state(affected_users=6, error_code="E42")
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertEqual(resp.handoff_draft.affected_users, 6)
        self.assertEqual(resp.handoff_draft.error_code, "E42")

    def test_s3_integer_field_accepts_no_free_text(self):
        # Supplying a non-integer value directly (bypassing ParsedIntent) is
        # rejected at draft-build time.
        state = self._handoff_state(affected_users="Contact 303-555-0100")
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNone(resp.handoff_draft.affected_users)

    def test_s4_error_code_with_trailing_newline_excluded_from_draft(self):
        state = self._handoff_state(error_code="E42\n")
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNone(resp.handoff_draft.error_code)

    def test_s4_error_code_with_embedded_newline_excluded_from_draft(self):
        state = self._handoff_state(error_code="E4\n2")
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNone(resp.handoff_draft.error_code)


# ---------------------------------------------------------------------------
# Design gap — Symptom description: application-controlled, not raw text
# ---------------------------------------------------------------------------

class TestSymptomDescription(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def _handoff_state(self, **kwargs) -> ConversationState:
        return ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version_unavailable=True,
            **kwargs,
        )

    def test_known_category_produces_description_in_draft(self):
        state = self._handoff_state(
            symptom_category=SymptomCategory.CANNOT_OPEN_FILES
        )
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNotNone(resp.handoff_draft.symptom_description)
        self.assertIn("open files", resp.handoff_draft.symptom_description.lower())

    def test_upgrade_issue_category_produces_description(self):
        state = self._handoff_state(symptom_category=SymptomCategory.UPGRADE_ISSUE)
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNotNone(resp.handoff_draft.symptom_description)
        self.assertIn("upgrade", resp.handoff_draft.symptom_description.lower())

    def test_no_category_produces_safe_fallback_description(self):
        state = self._handoff_state()  # no symptom_category
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNotNone(resp.handoff_draft.symptom_description)
        # Fallback must not be empty and must not contain customer text.
        self.assertGreater(len(resp.handoff_draft.symptom_description), 0)

    def test_symptom_description_is_none_when_no_symptom(self):
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            version_unavailable=True,
            # has_symptom=False (default)
        )
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        if resp.handoff_draft is not None:
            self.assertIsNone(resp.handoff_draft.symptom_description)

    def test_category_accumulated_across_turns(self):
        state = ConversationState()
        state, _ = apply_intent(
            state,
            ParsedIntent(
                has_symptom=True,
                symptom_category=SymptomCategory.CANNOT_OPEN_FILES,
            ),
            self.registry,
        )
        state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertEqual(state.symptom_category, SymptomCategory.CANNOT_OPEN_FILES)


# ---------------------------------------------------------------------------
# Design gap — Lifecycle question: explicit no-entitlement response for A07
# ---------------------------------------------------------------------------

class TestLifecycleQuestion(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_lifecycle_question_produces_explicit_note(self):
        state = ConversationState()
        intent = ParsedIntent(
            product_name="Content Server Mobile",
            is_lifecycle_question=True,
            version="16.2",
        )
        _, resp = apply_intent(state, intent, self.registry)
        self.assertIsNotNone(resp.lifecycle_note)
        self.assertIn("cannot be confirmed", resp.lifecycle_note.lower())

    def test_lifecycle_question_also_returns_a_resource_url(self):
        state = ConversationState()
        intent = ParsedIntent(
            product_name="Content Server Mobile",
            is_lifecycle_question=True,
        )
        _, resp = apply_intent(state, intent, self.registry)
        self.assertIsNotNone(resp.resource_url)

    def test_ordinary_version_supply_does_not_set_lifecycle_note(self):
        # Checking for absence of field is insufficient; check the actual value.
        state = ConversationState()
        intent = ParsedIntent(product_name="Content Server Mobile", version="16.2")
        _, resp = apply_intent(state, intent, self.registry)
        self.assertIsNone(resp.lifecycle_note)
        self.assertIsNotNone(resp.resource_url)

    def test_lifecycle_question_without_product_returns_clarify(self):
        state = ConversationState()
        intent = ParsedIntent(is_lifecycle_question=True, version="16.2")
        _, resp = apply_intent(state, intent, self.registry)
        self.assertEqual(resp.action, ResponseAction.CLARIFY)


# ---------------------------------------------------------------------------
# F1 — Lifecycle goal preserved through product clarification
# ---------------------------------------------------------------------------

class TestF1LifecycleGoalPreservedThroughClarification(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_f1_lifecycle_question_pending_stored_before_product_known(self):
        # Turn 1: lifecycle intent arrives before product known.
        # State must retain the pending goal so the next turn can resolve it.
        state = ConversationState()
        new_state, response = apply_intent(
            state, ParsedIntent(is_lifecycle_question=True, version="16.2"), self.registry
        )
        self.assertEqual(response.action, ResponseAction.CLARIFY)
        self.assertTrue(new_state.lifecycle_question_pending)

    def test_f1_lifecycle_note_returned_when_product_supplied_on_next_turn(self):
        state = ConversationState()
        state, _ = apply_intent(
            state, ParsedIntent(is_lifecycle_question=True, version="16.2"), self.registry
        )
        _, response = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertIsNotNone(response.lifecycle_note)
        self.assertIn("cannot be confirmed", response.lifecycle_note.lower())

    def test_f1_lifecycle_pending_cleared_after_response(self):
        state = ConversationState()
        state, _ = apply_intent(
            state, ParsedIntent(is_lifecycle_question=True, version="16.2"), self.registry
        )
        new_state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertFalse(new_state.lifecycle_question_pending)

    def test_f1_subsequent_resource_request_has_no_lifecycle_note(self):
        state = ConversationState()
        state, _ = apply_intent(
            state, ParsedIntent(is_lifecycle_question=True, version="16.2"), self.registry
        )
        state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        _, response = apply_intent(
            state, ParsedIntent(resource_type=ResourceType.DOCUMENTATION), self.registry
        )
        self.assertIsNone(response.lifecycle_note)


# ---------------------------------------------------------------------------
# F2 — Ambiguity signal without a product name must trigger clarification
# ---------------------------------------------------------------------------

class TestF2AmbiguitySignalWithoutProductName(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)
        self.mobile_state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            resource_type=ResourceType.DOCUMENTATION,
        )

    def test_f2_ambiguous_signal_without_product_name_returns_clarify(self):
        _, resp = apply_intent(
            self.mobile_state, ParsedIntent(is_ambiguous=True), self.registry
        )
        self.assertEqual(resp.action, ResponseAction.CLARIFY)

    def test_f2_ambiguous_signal_without_product_name_has_no_resource_url(self):
        _, resp = apply_intent(
            self.mobile_state, ParsedIntent(is_ambiguous=True), self.registry
        )
        self.assertIsNone(resp.resource_url)

    def test_f2_sets_product_clarification_pending(self):
        new_state, _ = apply_intent(
            self.mobile_state, ParsedIntent(is_ambiguous=True), self.registry
        )
        self.assertTrue(new_state.product_clarification_pending)

    def test_f2_ordinary_followup_without_product_is_not_clarification(self):
        # is_ambiguous=False, no product_name: regular follow-up.
        _, resp = apply_intent(self.mobile_state, ParsedIntent(), self.registry)
        self.assertNotEqual(resp.action, ResponseAction.CLARIFY)


# ---------------------------------------------------------------------------
# F3, F4 — Unconfirmed product turn must not corrupt confirmed issue state
# ---------------------------------------------------------------------------

class TestF3F4UnconfirmedProductFacts(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)
        # Mobile confirmed with symptom and E42; version-sensitive RESULTS present.
        self.troubleshooting_state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            error_code="E42",
            search_outcome=SearchOutcome.RESULTS,
            evidence_version_sensitive=True,
        )

    def test_f3_unregistered_product_with_facts_does_not_set_version_pending(self):
        new_state, resp = apply_intent(
            self.troubleshooting_state,
            ParsedIntent(product_name="Content Server Enterprise", error_code="NEW1"),
            self.registry,
        )
        self.assertEqual(resp.action, ResponseAction.CLARIFY)
        self.assertFalse(new_state.version_pending)

    def test_f4_unregistered_product_does_not_replace_confirmed_error_code(self):
        new_state, _ = apply_intent(
            self.troubleshooting_state,
            ParsedIntent(product_name="Content Server Enterprise", error_code="NEW1"),
            self.registry,
        )
        self.assertEqual(new_state.error_code, "E42")

    def test_f4_reconfirming_mobile_after_pending_does_not_adopt_unrelated_error(self):
        # Three-turn: Mobile + E42, unregistered + NEW1, Mobile reconfirmed.
        state = self.troubleshooting_state
        state, _ = apply_intent(
            state,
            ParsedIntent(product_name="Content Server Enterprise", error_code="NEW1"),
            self.registry,
        )
        state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertEqual(state.error_code, "E42")
        self.assertFalse(state.product_clarification_pending)

    def test_explicit_product_change_still_applies_new_error(self):
        # Preserves existing behavior: a confirmed product change accepts new facts.
        state = self.troubleshooting_state
        state, _ = apply_intent(
            state,
            ParsedIntent(product_name="Content Server Importer", error_code="IMP01"),
            self.registry,
        )
        self.assertEqual(state.product_id, "APP0437")
        self.assertEqual(state.error_code, "IMP01")


# ---------------------------------------------------------------------------
# F5 — Component change invalidates evidence as well as version
# ---------------------------------------------------------------------------

class TestF5ComponentChangeInvalidatesEvidence(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def _client_state(self, **kwargs) -> ConversationState:
        return ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version_component="Mobile client",
            version="16.2",
            evidence_version_sensitive=True,
            search_outcome=SearchOutcome.RESULTS,
            **kwargs,
        )

    def test_f5_component_change_clears_evidence_version_sensitive(self):
        new_state, _ = apply_intent(
            self._client_state(), ParsedIntent(component="server"), self.registry
        )
        self.assertFalse(new_state.evidence_version_sensitive)

    def test_f5_component_change_does_not_trigger_version_question_for_new_component(self):
        _, resp = apply_intent(
            self._client_state(), ParsedIntent(component="server"), self.registry
        )
        self.assertNotEqual(resp.action, ResponseAction.CLARIFY)

    def test_f5_same_component_does_not_clear_evidence(self):
        state = ConversationState(
            product_id="APP0438",
            has_symptom=True,
            version_component="Mobile client",
            evidence_version_sensitive=True,
            search_outcome=SearchOutcome.RESULTS,
        )
        new_state, _ = apply_intent(
            state, ParsedIntent(component="Mobile client"), self.registry
        )
        self.assertTrue(new_state.evidence_version_sensitive)


# ---------------------------------------------------------------------------
# F6, F7 — Positive validation for version and component fields
# ---------------------------------------------------------------------------

class TestF6F7PositiveValidation(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_f6_bearer_string_as_version_is_rejected(self):
        state = ConversationState(product_id="APP0438")
        new_state, _ = apply_intent(
            state, ParsedIntent(version="Bearer DEMOONLY"), self.registry
        )
        self.assertIsNone(new_state.version)

    def test_f6_bearer_version_does_not_appear_in_draft(self):
        # State constructed with unsafe version value directly (defensive check).
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version="Bearer DEMOONLY",
        )
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        if resp.handoff_draft is not None:
            self.assertNotEqual(resp.handoff_draft.version, "Bearer DEMOONLY")

    def test_f7_bearer_string_as_component_is_rejected(self):
        state = ConversationState(product_id="APP0438")
        new_state, _ = apply_intent(
            state, ParsedIntent(component="Bearer DEMOONLY"), self.registry
        )
        self.assertIsNone(new_state.version_component)

    def test_f7_bearer_component_does_not_appear_in_version_question(self):
        # State constructed with unsafe component value directly (defensive check).
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version_component="Bearer DEMOONLY",
            evidence_version_sensitive=True,
            search_outcome=SearchOutcome.RESULTS,
        )
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        if resp.action == ResponseAction.CLARIFY and resp.clarification_question:
            self.assertNotIn("Bearer", resp.clarification_question)
            self.assertNotIn("DEMOONLY", resp.clarification_question)

    def test_f6_numeric_version_still_accepted(self):
        state = ConversationState(product_id="APP0438")
        new_state, _ = apply_intent(
            state, ParsedIntent(version="16.2"), self.registry
        )
        self.assertEqual(new_state.version, "16.2")

    def test_f7_known_component_still_accepted(self):
        state = ConversationState(product_id="APP0438")
        new_state, _ = apply_intent(
            state, ParsedIntent(component="server"), self.registry
        )
        self.assertEqual(new_state.version_component, "server")


# ---------------------------------------------------------------------------
# F8 — Structured impact: validated integer count, not free text
# ---------------------------------------------------------------------------

class TestF8StructuredImpact(unittest.TestCase):

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_f8_integer_affected_users_accepted(self):
        state = ConversationState()
        new_state, _ = apply_intent(
            state,
            ParsedIntent(product_name="Content Server Mobile", affected_users=6),
            self.registry,
        )
        self.assertEqual(new_state.affected_users, 6)

    def test_f8_affected_users_appears_in_draft(self):
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            version_unavailable=True,
            affected_users=6,
        )
        _, resp = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNotNone(resp.handoff_draft)
        self.assertEqual(resp.handoff_draft.affected_users, 6)

    def test_f8_zero_affected_users_is_rejected(self):
        state = ConversationState(product_id="APP0438")
        new_state, _ = apply_intent(
            state, ParsedIntent(affected_users=0), self.registry
        )
        self.assertIsNone(new_state.affected_users)

    def test_f8_excessive_count_is_rejected(self):
        state = ConversationState(product_id="APP0438")
        new_state, _ = apply_intent(
            state, ParsedIntent(affected_users=10000), self.registry
        )
        self.assertIsNone(new_state.affected_users)

    def test_f8_affected_users_cleared_on_product_change(self):
        state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            affected_users=6,
        )
        new_state, _ = apply_intent(
            state, ParsedIntent(product_name="Content Server Importer"), self.registry
        )
        self.assertIsNone(new_state.affected_users)


class TestConversationReplay(unittest.TestCase):
    """Exercise follow-ups starting with an unresolved Mobile issue."""

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)
        self.state = ConversationState(
            product_id="APP0438",
            canonical_name="Content Server Mobile",
            has_symptom=True,
            affected_users=6,
            search_outcome=SearchOutcome.RESULTS,
            evidence_version_sensitive=True,
        )

    def test_first_component_label_preserves_relevant_evidence(self):
        state, response = apply_intent(
            self.state, ParsedIntent(component="Mobile client"), self.registry
        )
        self.assertEqual(response.action, ResponseAction.CLARIFY)
        self.assertIn("Mobile client", response.clarification_question)
        self.assertTrue(state.version_pending)
        self.assertIsNone(response.handoff_draft)
        _, follow_up = apply_intent(state, ParsedIntent(error_code="E42"), self.registry)
        self.assertIsNone(follow_up.clarification_question)

    def test_lifecycle_answer_does_not_mark_unasked_version_as_pending(self):
        state, response = apply_intent(
            self.state, ParsedIntent(is_lifecycle_question=True), self.registry
        )
        self.assertIsNotNone(response.lifecycle_note)
        self.assertIsNone(response.clarification_question)
        self.assertFalse(state.version_pending)
        state, response = apply_intent(state, ParsedIntent(has_symptom=True), self.registry)
        self.assertEqual(response.action, ResponseAction.CLARIFY)
        self.assertTrue(state.version_pending)

    def test_boolean_does_not_replace_valid_count_in_state_or_draft(self):
        state, response = apply_intent(
            self.state, ParsedIntent(affected_users=True, version_unavailable=True),
            self.registry,
        )
        self.assertEqual(state.affected_users, 6)
        self.assertEqual(response.handoff_draft.affected_users, 6)


class TestPullRequestClarification(unittest.TestCase):
    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_initial_ambiguous_request_retains_manuals_until_product_reply(self):
        state, first = apply_intent(
            ConversationState(),
            ParsedIntent(product_name="Content Server add-on", is_ambiguous=True,
                         resource_type=ResourceType.DOCUMENTATION),
            self.registry,
        )
        self.assertEqual(first.action, ResponseAction.CLARIFY)
        self.assertIsNone(first.resource_url)
        _, reply = apply_intent(
            state, ParsedIntent(product_name="Content Server Mobile"), self.registry
        )
        self.assertEqual(reply.resource_url, MOBILE_DOC_URL)
        self.assertEqual(reply.access_note, "sign-in required")

    def test_ambiguous_switch_does_not_rewrite_confirmed_resource(self):
        state, _ = apply_intent(
            ConversationState(),
            ParsedIntent(product_name="Content Server Mobile",
                         resource_type=ResourceType.SUPPORT_PORTAL),
            self.registry,
        )
        state, question = apply_intent(
            state,
            ParsedIntent(product_name="Content Server add-on", is_ambiguous=True,
                         resource_type=ResourceType.DOCUMENTATION),
            self.registry,
        )
        self.assertIsNone(question.resource_url)
        self.assertEqual(state.resource_type, ResourceType.SUPPORT_PORTAL)

    def test_handoff_distinguishes_client_and_server_versions(self):
        for supplied, expected in ((" MOBILE client ", "Mobile client"), ("server", "server")):
            with self.subTest(component=supplied):
                _, reply = apply_intent(
                    ConversationState(),
                    ParsedIntent(product_name="Content Server Mobile", has_symptom=True,
                                 version="16.2", component=supplied),
                    self.registry,
                )
                self.assertIsNotNone(reply.handoff_draft)
                self.assertEqual(reply.handoff_draft.version, "16.2")
                self.assertEqual(reply.handoff_draft.version_component, expected)

    def test_handoff_revalidates_component_before_display(self):
        state = ConversationState(product_id="APP0438", has_symptom=True,
                                  version_component="unrecognized label", version="16.2")
        _, reply = apply_intent(state, ParsedIntent(), self.registry)
        self.assertIsNotNone(reply.handoff_draft)
        self.assertIsNone(reply.handoff_draft.version_component)
