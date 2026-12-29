"""
Service orchestration tests (standard library only).

Real registry, real conversation policy and the real extraction validator.
The provider is a queued fake that returns raw payloads, the same shape the
live adapter receives, so every turn passes through validate_extraction.
"""

import unittest
from pathlib import Path

from src.conversation import PolicyResponse, ResponseAction
from src.extraction import ExtractionError, ProductMention, validate_extraction
from src.presenter import present_turn
from src.registry import ResourceRegistry
from src.service import (
    AssistantService,
    MessageRejected,
    SearchMode,
    SessionBusy,
    SessionNotFound,
    TurnLimitReached,
)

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
PORTAL_URL = "https://support.opentext.com/csm"
MOBILE_PAGE = "https://my.opentext.com/support/products/APP0438"
NOT_CONFIGURED = "Knowledge base search is not configured for this demo."


def raw(**overrides):
    base = {
        "product_mention": "none", "product_name": None, "resource_type": None,
        "version": None, "version_unavailable": False, "component": None,
        "has_symptom": False, "symptom_category": None, "error_code": None,
        "affected_users": None, "sign_in_working": None, "is_lifecycle_question": False,
        "topic_ids": [],
    }
    base.update(overrides)
    return base


MANUALS_AMBIGUOUS = raw(product_mention="ambiguous", resource_type="documentation")
MOBILE = raw(product_mention="listed", product_name="Content Server Mobile")
MOBILE_TROUBLE = raw(
    product_mention="ambiguous", product_name="Content Server Mobile",
    has_symptom=True, symptom_category="cannot_open_files", sign_in_working=True,
    error_code="E42", affected_users=6, component="Mobile client",
)
PORTAL = raw(resource_type="support_portal")
DOCS = raw(resource_type="documentation")


class QueuedExtractor:
    """Returns queued raw payloads (or raises queued errors) in order."""

    mode = "offline"
    label = "Test double"
    model = None

    def __init__(self, *items):
        self.items = list(items)
        self.contexts = []
        self.messages = []

    def extract(self, message, context):
        self.messages.append(message)
        self.contexts.append(context)
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return validate_extraction(item, context.product_names, context.topic_ids)


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class ServiceTestCase(unittest.TestCase):

    search_mode = SearchMode.NOT_CONFIGURED

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)
        self.clock = FakeClock()

    def make(self, *items, **kwargs):
        self.extractor = QueuedExtractor(*items)
        kwargs.setdefault("search_mode", self.search_mode)
        self.service = AssistantService(
            self.registry, self.extractor, clock=self.clock, **kwargs
        )
        return self.service

    def turns(self, *items, **kwargs):
        service = self.make(*items, **kwargs)
        sid = service.new_session()
        return sid, [service.handle_turn(sid, f"message {i}") for i in range(len(items))]


# ---------------------------------------------------------------------------
# Demonstration 1: manuals for "one of the add-ons", then "the mobile one"
# ---------------------------------------------------------------------------

class TestManualsConversation(ServiceTestCase):

    def setUp(self):
        super().setUp()
        self.sid, (self.first, self.second) = self.turns(MANUALS_AMBIGUOUS, MOBILE)

    def test_first_turn_asks_for_product(self):
        self.assertEqual(self.first["action"], "clarify")
        self.assertEqual(self.first["outstanding"], "product")
        self.assertIsNone(self.first["resource"])

    def test_product_question_lists_snapshot_products(self):
        self.assertIn("Content Server Mobile", self.first["message"])

    def test_follow_up_context_carries_question_and_goal(self):
        context = self.extractor.contexts[1]
        self.assertEqual(context.last_question, self.first["message"])
        self.assertEqual(str(context.confirmed_goal), "documentation")
        self.assertIsNone(context.selected_product)

    def test_returns_exact_mobile_documentation_url(self):
        self.assertEqual(self.second["action"], "return_resource")
        self.assertEqual(self.second["resource"]["url"], MOBILE_DOC_URL)

    def test_sign_in_notice(self):
        self.assertIn("sign-in", self.second["resource"]["access_note"].lower())

    def test_source_attribution(self):
        source = self.second["source"]
        self.assertEqual(source["product_page"], MOBILE_PAGE)
        self.assertEqual(source["observed"], "2026-12-13")
        self.assertEqual(source["directory_url"], "https://my.opentext.com/support/products/")
        self.assertEqual(source["product_id"], "APP0438")

    def test_source_page_differs_from_destination(self):
        self.assertNotEqual(self.second["source"]["product_page"], self.second["resource"]["url"])

    def test_no_version_question(self):
        self.assertNotIn("version", self.second["message"].lower())
        self.assertIsNone(self.second["outstanding"])

    def test_does_not_claim_content_was_read(self):
        self.assertTrue(any("not opened or read" in n for n in self.second["notices"]))

    def test_routine_lookup_has_no_search_note(self):
        self.assertIsNone(self.second["search"]["note"])

    def test_no_handoff_for_link_lookup(self):
        self.assertIsNone(self.second["handoff"])


class TestGoalChange(ServiceTestCase):

    def test_spurious_portal_on_product_reply_asks_to_confirm(self):
        sid, (_, reply) = self.turns(
            MANUALS_AMBIGUOUS, raw(product_mention="listed",
                                   product_name="Content Server Mobile",
                                   resource_type="support_portal"),
        )
        self.assertEqual(reply["action"], "confirm_goal")
        self.assertEqual(reply["outstanding"], "resource_change")
        self.assertIsNone(reply["resource"])
        self.assertEqual(str(self.service.session_state(sid).resource_type), "documentation")

    def test_declining_spurious_change_returns_manuals(self):
        _, (_, _, reply) = self.turns(
            MANUALS_AMBIGUOUS,
            raw(product_mention="listed", product_name="Content Server Mobile",
                resource_type="support_portal"),
            DOCS,
        )
        self.assertEqual(reply["resource"]["url"], MOBILE_DOC_URL)

    def test_intentional_switch_to_portal_after_confirmation(self):
        _, (_, _, question, reply) = self.turns(MANUALS_AMBIGUOUS, MOBILE, PORTAL, PORTAL)
        self.assertEqual(question["action"], "confirm_goal")
        self.assertEqual(reply["action"], "return_resource")
        self.assertEqual(reply["resource"]["url"], PORTAL_URL)
        self.assertTrue(reply["resource"]["general_support"])

    def test_portal_attribution_retained(self):
        _, (*_, reply) = self.turns(MANUALS_AMBIGUOUS, MOBILE, PORTAL, PORTAL)
        self.assertEqual(reply["source"]["product_page"], MOBILE_PAGE)

    def test_unanswered_confirmation_is_asked_again(self):
        _, (*_, reply) = self.turns(MANUALS_AMBIGUOUS, MOBILE, PORTAL, raw())
        self.assertEqual(reply["action"], "confirm_goal")

    def test_corrected_goal_possible_after_switch(self):
        _, (*_, reply) = self.turns(MANUALS_AMBIGUOUS, MOBILE, PORTAL, PORTAL, DOCS, DOCS)
        self.assertEqual(reply["resource"]["url"], MOBILE_DOC_URL)

    def test_confirmation_context_names_the_question(self):
        self.turns(MANUALS_AMBIGUOUS, MOBILE, PORTAL, PORTAL)
        context = self.extractor.contexts[3]
        self.assertIn("Support Portal", context.last_question)
        self.assertEqual(context.selected_product, "Content Server Mobile")

    def test_pending_change_survives_product_question(self):
        # Goal changes before the product is known: product question first,
        # confirmation once the product is selected.
        _, (_, ask_product, ask_goal) = self.turns(
            MANUALS_AMBIGUOUS,
            raw(product_mention="ambiguous", resource_type="support_portal"),
            MOBILE,
        )
        self.assertEqual(ask_product["outstanding"], "product")
        self.assertEqual(ask_goal["action"], "confirm_goal")


# ---------------------------------------------------------------------------
# Demonstration 2: troubleshooting with no authorized search evidence
# ---------------------------------------------------------------------------

class TestTroubleshootingConversation(ServiceTestCase):

    def setUp(self):
        super().setUp()
        self.sid, (self.first, self.second) = self.turns(MOBILE_TROUBLE, MOBILE)

    def test_first_turn_clarifies_product(self):
        self.assertEqual(self.first["action"], "clarify")
        self.assertIsNone(self.first["resource"])

    def test_facts_retained_through_clarification(self):
        state = self.service.session_state(self.sid)
        self.assertEqual((state.error_code, state.affected_users), ("E42", 6))

    def test_returns_verified_resource_and_handoff(self):
        self.assertEqual(self.second["action"], "prepare_handoff")
        self.assertEqual(self.second["resource"]["url"], MOBILE_DOC_URL)
        self.assertIsNotNone(self.second["handoff"])

    def test_search_explanation_from_presenter(self):
        self.assertEqual(self.second["search"]["note"], NOT_CONFIGURED)
        self.assertFalse(self.second["search"]["synthetic"])

    def test_handoff_includes_validated_facts(self):
        text = self.second["handoff"]["text"]
        for expected in ("Content Server Mobile", "APP0438", "E42", "6",
                         "Cannot open files", "working", MOBILE_DOC_URL, NOT_CONFIGURED):
            self.assertIn(expected, text)

    def test_handoff_states_nothing_submitted(self):
        self.assertIn("not been submitted", self.second["handoff"]["text"])

    def test_no_version_question_without_evidence(self):
        self.assertNotEqual(self.second["outstanding"], "version")

    def test_explains_what_could_not_be_checked(self):
        self.assertIn("could not check", self.second["message"].lower())

    def test_raw_customer_text_not_in_handoff(self):
        self.assertNotIn("message 0", self.second["handoff"]["text"])


class TestSyntheticSearchMode(ServiceTestCase):

    search_mode = SearchMode.SYNTHETIC_DENIED

    def test_denied_search_marked_synthetic(self):
        _, (_, reply) = self.turns(MOBILE_TROUBLE, MOBILE)
        self.assertTrue(reply["search"]["synthetic"])
        self.assertIn("denied", reply["search"]["note"].lower())
        self.assertEqual(reply["resource"]["url"], MOBILE_DOC_URL)

    def test_no_matches_distinct_from_denied(self):
        _, (_, reply) = self.turns(MOBILE_TROUBLE, MOBILE,
                                   search_mode=SearchMode.SYNTHETIC_NO_MATCHES)
        self.assertNotIn("denied", reply["search"]["note"].lower())
        self.assertIn("no matching", reply["search"]["note"].lower())
        self.assertIn("no matching", reply["message"].lower())
        self.assertIn("synthetic", reply["message"].lower())
        self.assertNotIn("could not check", reply["message"].lower())


# ---------------------------------------------------------------------------
# Failures never advance the conversation
# ---------------------------------------------------------------------------

class TestFailuresLeaveStateUnchanged(ServiceTestCase):

    def _after_first_turn(self, failure):
        service = self.make(MANUALS_AMBIGUOUS, failure, MOBILE)
        sid = service.new_session()
        first = service.handle_turn(sid, "manuals")
        before = service.session_state(sid)
        with self.assertRaises(ExtractionError) as ctx:
            service.handle_turn(sid, "the mobile one")
        self.assertEqual(service.session_state(sid), before)
        return service, sid, first, ctx.exception

    def test_timeout(self):
        _, _, _, error = self._after_first_turn(ExtractionError("timeout"))
        self.assertEqual(error.kind, "timeout")

    def test_proposed_url_rejected_without_state_change(self):
        payload = dict(MOBILE, url=CS_DOC_URL)
        _, _, _, error = self._after_first_turn(payload)
        self.assertEqual(error.kind, "invalid_output")

    def test_invented_product_rejected_without_state_change(self):
        payload = raw(product_mention="listed", product_name="Content Server Cloud")
        self._after_first_turn(payload)

    def test_retry_after_failure_keeps_pending_question(self):
        service, sid, first, _ = self._after_first_turn(ExtractionError("refusal"))
        reply = service.handle_turn(sid, "the mobile one")
        self.assertEqual(self.extractor.contexts[2].last_question, first["message"])
        self.assertEqual(reply["resource"]["url"], MOBILE_DOC_URL)

    def test_failed_turn_does_not_count_against_limit(self):
        service, sid, _, _ = self._after_first_turn(ExtractionError("timeout"))
        self.assertEqual(service.turn_count(sid), 1)


class TestUnlistedProduct(ServiceTestCase):

    def test_unlisted_first_turn_clarifies_without_url(self):
        _, (reply,) = self.turns(raw(product_mention="unlisted", resource_type="documentation"))
        self.assertEqual(reply["action"], "clarify")
        self.assertIsNone(reply["resource"])
        self.assertTrue(any("snapshot" in n for n in reply["notices"]))

    def test_unlisted_after_confirmed_product_does_not_reuse_it(self):
        _, (_, _, reply) = self.turns(
            MANUALS_AMBIGUOUS, MOBILE, raw(product_mention="unlisted", error_code="E99")
        )
        self.assertEqual(reply["action"], "clarify")
        self.assertIsNone(reply["resource"])


class TestLifecycleFollowUp(ServiceTestCase):

    def test_lifecycle_goal_survives_product_question(self):
        _, (first, reply) = self.turns(
            raw(is_lifecycle_question=True, version="16.2"),
            raw(product_mention="listed", product_name="Content Server"),
        )
        self.assertEqual(first["action"], "clarify")
        self.assertIsNotNone(reply["lifecycle_note"])
        self.assertIn("cannot be confirmed", reply["lifecycle_note"])
        self.assertEqual(reply["source"]["product_id"], "APP0004")


class TestLifecycleWithGoalChange(ServiceTestCase):
    """PR #3 review (P2): a lifecycle question that arrives with a resource
    change must not be cleared while only the confirmation is shown."""

    MOBILE_DOCS = raw(product_mention="listed", product_name="Content Server Mobile",
                      resource_type="documentation")
    LIFECYCLE_PORTAL = raw(is_lifecycle_question=True, version="16.2",
                           resource_type="support_portal")

    def notes(self, views):
        return [v["lifecycle_note"] for v in views if v["lifecycle_note"]]

    def test_confirmation_carries_lifecycle_note(self):
        _, (_, reply) = self.turns(self.MOBILE_DOCS, self.LIFECYCLE_PORTAL)
        self.assertEqual(reply["action"], "confirm_goal")
        self.assertEqual(reply["outstanding"], "resource_change")
        self.assertIsNone(reply["resource"])
        self.assertIn("cannot be confirmed", reply["lifecycle_note"] or "")

    def test_accepting_change_shows_note_exactly_once(self):
        _, views = self.turns(self.MOBILE_DOCS, self.LIFECYCLE_PORTAL, PORTAL)
        self.assertEqual(views[-1]["resource"]["url"], PORTAL_URL)
        self.assertIsNone(views[-1]["lifecycle_note"])
        self.assertEqual(len(self.notes(views)), 1)

    def test_declining_change_shows_note_exactly_once(self):
        _, views = self.turns(self.MOBILE_DOCS, self.LIFECYCLE_PORTAL, DOCS)
        self.assertEqual(views[-1]["resource"]["url"], MOBILE_DOC_URL)
        self.assertIsNone(views[-1]["lifecycle_note"])
        self.assertEqual(len(self.notes(views)), 1)

    def test_repeated_confirmation_does_not_repeat_note(self):
        _, views = self.turns(self.MOBILE_DOCS, self.LIFECYCLE_PORTAL, raw(), PORTAL)
        self.assertEqual(views[2]["action"], "confirm_goal")
        self.assertIsNone(views[2]["lifecycle_note"])
        self.assertEqual(views[3]["resource"]["url"], PORTAL_URL)
        self.assertEqual(len(self.notes(views)), 1)

    def test_lifecycle_from_product_question_survives_goal_change(self):
        # Lifecycle intent pending through the product question, then the
        # product reply also proposes a different resource.
        _, views = self.turns(
            raw(product_mention="ambiguous", resource_type="documentation",
                is_lifecycle_question=True),
            raw(product_mention="listed", product_name="Content Server Mobile",
                resource_type="support_portal"),
            PORTAL,
        )
        self.assertEqual(views[0]["action"], "clarify")
        self.assertEqual(views[1]["action"], "confirm_goal")
        self.assertIsNotNone(views[1]["lifecycle_note"])
        self.assertEqual(len(self.notes(views)), 1)

    def test_ordinary_change_has_no_lifecycle_note(self):
        _, views = self.turns(self.MOBILE_DOCS, PORTAL, PORTAL)
        self.assertEqual(views[1]["action"], "confirm_goal")
        self.assertEqual(self.notes(views), [])
        self.assertEqual(views[2]["resource"]["url"], PORTAL_URL)


STARTEAM_DOCS_URL = ("https://admhelp.microfocus.com/starteam/en/17.3/online_help/Content/"
                     "Resources/_TopNav/_MainHelp_Home.htm#")
STARTEAM_DOCS = raw(product_mention="listed", product_name="StarTeam",
                    resource_type="documentation", topic_ids=["folder_comparison"])


class TestProductRecognitionIndependentOfSearch(ServiceTestCase):
    """A16: the startup search result never decides whether StarTeam exists."""

    def setUp(self):
        super().setUp()
        from src.topics import TopicVocabulary
        self.vocabulary = TopicVocabulary.from_file(
            FIXTURE_PATH.parents[1] / "config" / "topics.json", self.registry)

    def test_starteam_recognised_for_every_startup_outcome(self):
        from src.opentext import Check
        for check in (None, Check.FOUND, Check.NO_MATCH, Check.EMPTY):
            with self.subTest(check=check):
                _, (view,) = self.turns(STARTEAM_DOCS, portal_check=check,
                                        vocabulary=self.vocabulary)
                self.assertIn("StarTeam", self.extractor.contexts[0].product_names)
                self.assertEqual(view["action"], "return_resource")
                self.assertEqual(view["source"]["product_name"], "StarTeam")
                self.assertEqual(view["resource"]["url"], STARTEAM_DOCS_URL)

    def test_no_reviewed_steps_without_question_driven_evidence(self):
        from src.opentext import Check
        _, (view,) = self.turns(STARTEAM_DOCS, portal_check=Check.FOUND,
                                vocabulary=self.vocabulary)
        self.assertIsNone(view["public_reference"])
        self.assertIsNone(view["handoff"])
        self.assertTrue(any("not opened or read" in n for n in view["notices"]))
        self.assertNotIn("New Folder Comparison", repr(view))

    def test_extractor_is_offered_configured_topics(self):
        self.turns(STARTEAM_DOCS, vocabulary=self.vocabulary)
        options = self.extractor.contexts[0].topics
        self.assertEqual([(o.product_name, o.topic_id) for o in options],
                         [("StarTeam", "folder_comparison")])

    def test_without_vocabulary_no_topics_are_offered(self):
        self.turns(raw(product_mention="listed", product_name="StarTeam",
                       resource_type="documentation"))
        self.assertEqual(self.extractor.contexts[0].topics, ())

    def test_unconfigured_topic_id_fails_the_turn_without_state_change(self):
        service = self.make(STARTEAM_DOCS)        # no vocabulary configured
        sid = service.new_session()
        with self.assertRaises(ExtractionError):
            service.handle_turn(sid, "message")
        self.assertEqual(service.turn_count(sid), 0)


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

class TestSessions(ServiceTestCase):

    def test_two_sessions_are_isolated(self):
        service = self.make(MANUALS_AMBIGUOUS, MOBILE, MOBILE)
        first = service.new_session()
        second = service.new_session()
        self.assertNotEqual(first, second)
        service.handle_turn(first, "manuals")
        other = service.handle_turn(second, "mobile")
        # The second session never asked for manuals: general portal fallback.
        self.assertEqual(other["resource"]["url"], PORTAL_URL)
        mine = service.handle_turn(first, "mobile")
        self.assertEqual(mine["resource"]["url"], MOBILE_DOC_URL)

    def test_session_ids_are_unguessable(self):
        service = self.make()
        self.assertGreaterEqual(len(service.new_session()), 32)

    def test_reset_invalidates_previous_session(self):
        service = self.make()
        old = service.new_session()
        new = service.new_session(replace=old)
        self.assertNotEqual(old, new)
        with self.assertRaises(SessionNotFound):
            service.handle_turn(old, "hello")

    def test_unknown_session(self):
        with self.assertRaises(SessionNotFound):
            self.make().handle_turn("missing", "hello")

    def test_session_expires(self):
        service = self.make(MOBILE)
        sid = service.new_session()
        self.clock.now += service.session_ttl + 1
        with self.assertRaises(SessionNotFound):
            service.handle_turn(sid, "hello")

    def test_least_recently_used_session_evicted_at_capacity(self):
        service = self.make(max_sessions=2)
        oldest = service.new_session()
        self.clock.now += 1
        service.new_session()
        self.clock.now += 1
        service.new_session()
        with self.assertRaises(SessionNotFound):
            service.session_state(oldest)

    def test_busy_session_rejects_concurrent_turn(self):
        service = self.make(MOBILE)
        sid = service.new_session()
        with service.hold_session_for_test(sid):
            with self.assertRaises(SessionBusy):
                service.handle_turn(sid, "hello")

    def test_turn_limit(self):
        service = self.make(MOBILE, MOBILE, max_turns=1)
        sid = service.new_session()
        service.handle_turn(sid, "one")
        with self.assertRaises(TurnLimitReached):
            service.handle_turn(sid, "two")


class TestInputBounds(ServiceTestCase):

    def test_overlong_message_rejected_before_extraction(self):
        service = self.make(MOBILE, max_message_chars=20)
        sid = service.new_session()
        with self.assertRaises(MessageRejected):
            service.handle_turn(sid, "x" * 21)
        self.assertEqual(self.extractor.messages, [])

    def test_blank_message_rejected(self):
        service = self.make(MOBILE)
        sid = service.new_session()
        with self.assertRaises(MessageRejected):
            service.handle_turn(sid, "   ")


class TestLogging(ServiceTestCase):

    def test_message_bodies_not_logged(self):
        service = self.make(MANUALS_AMBIGUOUS, ExtractionError("timeout"))
        sid = service.new_session()
        with self.assertLogs("assistant", level="INFO") as logs:
            service.handle_turn(sid, "SECRET-CUSTOMER-TEXT-1")
            with self.assertRaises(ExtractionError):
                service.handle_turn(sid, "SECRET-CUSTOMER-TEXT-2")
        output = "\n".join(logs.output)
        self.assertNotIn("SECRET-CUSTOMER-TEXT", output)
        self.assertNotIn(sid, output)
        self.assertIn("timeout", output)


class TestStatus(ServiceTestCase):

    def test_status_reports_modes_independently(self):
        status = self.make().status()
        self.assertEqual(status["model"]["mode"], "offline")
        self.assertEqual(status["search"]["mode"], "not_configured")
        self.assertFalse(status["search"]["synthetic"])
        self.assertEqual(status["directory"]["observed"], "2026-12-13")
        # Corrected in phase 1a: StarTeam is a directory record, not a search result.
        self.assertEqual(status["directory"]["product_count"], 4)


class TestPresenterOutputValidation(unittest.TestCase):
    """A05 at the last step: a URL not registered for the product is dropped."""

    def setUp(self):
        self.registry = ResourceRegistry.from_fixture(FIXTURE_PATH)

    def test_forged_base_url_for_mobile_is_not_presented(self):
        from src.conversation import ConversationState
        state = ConversationState(product_id="APP0438", canonical_name="Content Server Mobile")
        response = PolicyResponse(action=ResponseAction.RETURN_RESOURCE, resource_url=CS_DOC_URL)
        view = present_turn(
            response=response, state=state, registry=self.registry,
            search_mode=SearchMode.NOT_CONFIGURED, product_mention=ProductMention.LISTED,
        )
        self.assertIsNone(view["resource"])
        self.assertTrue(any("withheld" in n for n in view["notices"]))

    def test_portal_does_not_satisfy_an_explicit_manuals_request(self):
        from src.conversation import ConversationState
        from src.resource_types import ResourceType
        state = ConversationState(product_id="APP0438", canonical_name="Content Server Mobile",
                                  resource_type=ResourceType.DOCUMENTATION)
        response = PolicyResponse(action=ResponseAction.RETURN_RESOURCE, resource_url=PORTAL_URL)
        view = present_turn(
            response=response, state=state, registry=self.registry,
            search_mode=SearchMode.NOT_CONFIGURED, product_mention=ProductMention.LISTED,
        )
        self.assertIsNone(view["resource"])
        self.assertTrue(any("withheld" in n for n in view["notices"]))

    def test_draft_uses_only_the_resource_verified_for_the_card(self):
        from src.conversation import ConversationState, HandoffDraft
        state = ConversationState(product_id="APP0438", canonical_name="Content Server Mobile")
        draft = HandoffDraft(
            product_id=state.product_id, canonical_name=state.canonical_name,
            resource_url=CS_DOC_URL, access_note=None, version=None, version_unavailable=False,
            has_symptom=True, symptom_description="Cannot open files", error_code="E42",
            affected_users=6, sign_in_working=True, search_note=None,
        )
        for url in (CS_DOC_URL, MOBILE_DOC_URL):
            with self.subTest(url=url):
                response = PolicyResponse(action=ResponseAction.PREPARE_HANDOFF,
                                          resource_url=url, handoff_draft=draft)
                view = present_turn(
                    response=response, state=state, registry=self.registry,
                    search_mode=SearchMode.NOT_CONFIGURED, product_mention=ProductMention.LISTED,
                )
                summary = view["handoff"]["text"]
                self.assertNotIn(CS_DOC_URL, summary)
                if view["resource"] is None:
                    self.assertNotIn("Verified resource offered", summary)
                else:
                    self.assertIn(view["resource"]["url"], summary)


if __name__ == "__main__":
    unittest.main()
