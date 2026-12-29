"""
Phase 1a retrieval contracts (standard library only, offline).

Covers the extended SearchOutcome, the query, evidence and result contracts,
the search adapter protocol, the configuration-driven topic vocabulary and
the outgoing query boundary (only approved product and vocabulary terms).

Vocabularies named SYNTHETIC_* are test data, not reviewed OpenText topics.
The reviewed vocabulary is config/topics.json and is tested separately.
"""

import dataclasses
import inspect
import json
import unittest
from pathlib import Path

from src.conversation import (
    ConversationState,
    ParsedIntent,
    ResponseAction,
    SearchOutcome,
    apply_intent,
)
from src.extraction import ExtractionError, validate_extraction
from src.registry import ResourceRegistry
from src.retrieval import (
    ContractError,
    Evidence,
    NotSearchedReason,
    SearchAdapter,
    SearchQuery,
    SearchResult,
)
from src.topics import TopicVocabulary, VocabularyError

ROOT = Path(__file__).parent.parent
FIXTURE_PATH = ROOT / "fixtures" / "products.json"
TOPICS_PATH = ROOT / "config" / "topics.json"
GUIDE = ("https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/"
         "Content/FC-Merge/Folder_Comparison.htm")

# Synthetic test vocabulary.  Topic names and terms are invented for tests.
SYNTHETIC_VOCABULARY = {
    "schema_version": "1",
    "reviewed": "synthetic",
    "products": {
        "starteam": {"topics": [
            {"id": "folder_comparison", "label": "Comparing or merging folders",
             "terms": ["comparing", "merging", "folders"]},
            {"id": "synthetic_labels", "label": "Synthetic topic about labels",
             "terms": ["labels", "folders"]},
        ]},
        "APP0004": {"topics": [
            {"id": "synthetic_versions", "label": "Synthetic document versions topic",
             "terms": ["document", "versions"]},
        ]},
    },
}


def registry():
    return ResourceRegistry.from_fixture(FIXTURE_PATH)


def vocabulary(data=None):
    return TopicVocabulary.from_dict(
        json.loads(json.dumps(data or SYNTHETIC_VOCABULARY)), registry()
    )


def query(**changes):
    base = dict(product_id="starteam", product_name="StarTeam",
                topic_ids=("folder_comparison",), terms=("comparing", "merging", "folders"))
    base.update(changes)
    return SearchQuery(**base)


def evidence(**changes):
    base = dict(product_id="starteam", title="Comparing or merging folders",
                url=GUIDE, document_type="MANUALS", source="Documentation")
    base.update(changes)
    return Evidence(**base)


# ---------------------------------------------------------------------------
# SearchOutcome: deliberately extended, not redefined
# ---------------------------------------------------------------------------

class TestSearchOutcomeExtension(unittest.TestCase):

    def mobile(self, outcome):
        return ConversationState(product_id="APP0438", canonical_name="Content Server Mobile",
                                 has_symptom=True, search_outcome=outcome)

    def test_existing_values_are_unchanged(self):
        for name, value in (("NOT_ATTEMPTED", "not_attempted"), ("DENIED", "denied"),
                            ("UNAVAILABLE", "unavailable"), ("NO_MATCHES", "no_matches"),
                            ("RESULTS", "results")):
            self.assertEqual(SearchOutcome[name].value, value)

    def test_empty_and_invalid_are_new_distinct_outcomes(self):
        self.assertEqual(SearchOutcome.EMPTY.value, "empty")
        self.assertEqual(SearchOutcome.INVALID.value, "invalid")

    def test_retrieval_reuses_the_policy_enum(self):
        import src.retrieval
        self.assertIs(src.retrieval.SearchOutcome, SearchOutcome)

    def test_each_failed_or_empty_search_has_its_own_note(self):
        notes = {}
        for outcome in (SearchOutcome.DENIED, SearchOutcome.UNAVAILABLE, SearchOutcome.INVALID,
                        SearchOutcome.EMPTY, SearchOutcome.NO_MATCHES):
            _, response = apply_intent(self.mobile(outcome), ParsedIntent(), registry())
            self.assertIsNotNone(response.search_note, outcome)
            notes[outcome] = response.search_note
        self.assertEqual(len(set(notes.values())), len(notes))
        for outcome in (SearchOutcome.DENIED, SearchOutcome.UNAVAILABLE, SearchOutcome.INVALID):
            self.assertNotIn("no match", notes[outcome].lower())
            self.assertNotIn("no results", notes[outcome].lower())

    def test_invalid_response_is_handled_like_an_unavailable_search(self):
        _, invalid = apply_intent(self.mobile(SearchOutcome.INVALID), ParsedIntent(), registry())
        _, unavailable = apply_intent(self.mobile(SearchOutcome.UNAVAILABLE), ParsedIntent(),
                                      registry())
        self.assertIs(invalid.action, unavailable.action)
        self.assertEqual(invalid.resource_url, unavailable.resource_url)
        self.assertIsNotNone(invalid.handoff_draft)

    def test_empty_search_does_not_ask_for_a_version(self):
        state = dataclasses.replace(self.mobile(SearchOutcome.EMPTY),
                                    evidence_version_sensitive=True)
        _, response = apply_intent(state, ParsedIntent(), registry())
        self.assertIsNot(response.action, ResponseAction.CLARIFY)


# ---------------------------------------------------------------------------
# Query, evidence and result contracts
# ---------------------------------------------------------------------------

class TestSearchQueryContract(unittest.TestCase):

    def test_text_is_product_name_then_terms(self):
        self.assertEqual(query().text, "StarTeam comparing merging folders")

    def test_rejects_terms_that_could_carry_customer_data(self):
        for term in ("db01", "jane.doe@example.com", "10.0.0.5", "Folders", "two words",
                     "sk-test-placeholder", "", "x" * 25, "café"):
            with self.subTest(term=term), self.assertRaises(ContractError):
                query(terms=("folders", term))

    def test_rejects_malformed_product_or_topics(self):
        for changes in ({"product_name": "StarTeam 17"}, {"product_name": "Star<Team>"},
                        {"product_id": ""}, {"topic_ids": ()}, {"terms": ()},
                        {"topic_ids": ("a", "b", "c", "d")}, {"topic_ids": ("Bad Id",)},
                        {"terms": ("folders",) * 13}, {"topic_ids": ["folder_comparison"]}):
            with self.subTest(changes=changes), self.assertRaises(ContractError):
                query(**changes)


class TestEvidenceContract(unittest.TestCase):

    def test_valid_evidence(self):
        self.assertEqual(evidence().url, GUIDE)

    def test_untrusted_summary_has_no_field(self):
        names = {f.name for f in dataclasses.fields(Evidence)}
        # Phase 1b added the entitlement flag; there is still no summary or body.
        self.assertEqual(names, {"product_id", "title", "url", "document_type", "source",
                                 "restricted"})

    def test_rejects_unsafe_links_and_markup(self):
        for changes in ({"url": GUIDE.replace("https", "http")}, {"url": GUIDE + " x"},
                        {"url": "https://user@admhelp.microfocus.com/x"},
                        {"url": "https://admhelp.microfocus.com:8443/x"},
                        {"url": "https:///nohost"}, {"url": "https://h/" + "x" * 2048},
                        {"title": "<b>Comparing</b>"}, {"title": "a\nb"}, {"title": ""},
                        {"title": "x" * 201}, {"product_id": ""}, {"source": ""},
                        {"document_type": None}):
            with self.subTest(changes=changes), self.assertRaises(ContractError):
                evidence(**changes)


class TestSearchResultContract(unittest.TestCase):

    def test_results_carry_evidence(self):
        result = SearchResult.results(query(), (evidence(),))
        self.assertIs(result.outcome, SearchOutcome.RESULTS)
        self.assertEqual(result.evidence, (evidence(),))

    def test_not_attempted_requires_a_reason_and_no_query(self):
        result = SearchResult.not_attempted(NotSearchedReason.NO_APPROVED_TOPIC)
        self.assertIsNone(result.query)
        with self.assertRaises(ContractError):
            SearchResult(SearchOutcome.NOT_ATTEMPTED)
        with self.assertRaises(ContractError):
            SearchResult(SearchOutcome.NOT_ATTEMPTED, query=query(),
                         reason=NotSearchedReason.NOT_CONFIGURED)

    def test_evidence_only_with_results(self):
        with self.assertRaises(ContractError):
            SearchResult(SearchOutcome.RESULTS, query=query())
        for outcome in (SearchOutcome.EMPTY, SearchOutcome.NO_MATCHES, SearchOutcome.DENIED,
                        SearchOutcome.UNAVAILABLE, SearchOutcome.INVALID):
            with self.subTest(outcome=outcome):
                self.assertEqual(SearchResult.failed(query(), outcome).evidence, ())
                with self.assertRaises(ContractError):
                    SearchResult(outcome, query=query(), evidence=(evidence(),))

    def test_evidence_must_belong_to_the_query_product(self):
        # Codex review of phase 1a: product consistency at the contract boundary.
        other = evidence(product_id="APP0004")
        with self.assertRaises(ContractError):
            SearchResult.results(query(), (other,))
        with self.assertRaises(ContractError):
            SearchResult.results(query(), (evidence(), other))
        with self.assertRaises(ContractError):
            SearchResult(SearchOutcome.RESULTS, query=query(), evidence=(other, evidence()))
        self.assertEqual(len(SearchResult.results(query(), (evidence(), evidence())).evidence), 2)

    def test_attempted_outcomes_name_their_query(self):
        with self.assertRaises(ContractError):
            SearchResult(SearchOutcome.DENIED)
        with self.assertRaises(ContractError):
            SearchResult.failed(query(), SearchOutcome.RESULTS)


class TestSearchAdapterProtocol(unittest.TestCase):

    def test_minimal_adapter_satisfies_protocol(self):
        class Fake:
            mode = "synthetic"
            label = "Synthetic test adapter"

            def search(self, q):
                return SearchResult.failed(q, SearchOutcome.EMPTY)

        self.assertIsInstance(Fake(), SearchAdapter)
        self.assertNotIsInstance(object(), SearchAdapter)

    def test_search_accepts_only_a_query(self):
        params = list(inspect.signature(SearchAdapter.search).parameters)
        self.assertEqual(params, ["self", "query"])


# ---------------------------------------------------------------------------
# Configuration-driven vocabulary
# ---------------------------------------------------------------------------

class TestReviewedVocabulary(unittest.TestCase):
    """config/topics.json: reviewed entries only."""

    def setUp(self):
        self.vocabulary = TopicVocabulary.from_file(TOPICS_PATH, registry())

    def test_only_the_verified_starteam_topic_is_configured(self):
        self.assertEqual([t.topic_id for t in self.vocabulary.topics_for("starteam")],
                         ["folder_comparison"])
        for product_id in ("APP0004", "APP0437", "APP0438"):
            self.assertEqual(self.vocabulary.topics_for(product_id), ())

    def test_terms_come_from_the_observed_manual_title(self):
        topic = self.vocabulary.topics_for("starteam")[0]
        self.assertEqual(topic.label, "Comparing or merging folders")
        self.assertTrue(set(topic.terms) <= set(topic.label.lower().split()))

    def test_model_options_use_registry_names_and_labels(self):
        options = self.vocabulary.options()
        self.assertEqual([(o.product_name, o.topic_id, o.label) for o in options],
                         [("StarTeam", "folder_comparison", "Comparing or merging folders")])


class TestVocabularyValidation(unittest.TestCase):

    def assertRejected(self, mutate):
        data = json.loads(json.dumps(SYNTHETIC_VOCABULARY))
        mutate(data)
        with self.assertRaises(VocabularyError):
            TopicVocabulary.from_dict(data, registry())

    def first_topic(self, data):
        return data["products"]["starteam"]["topics"][0]

    def test_rejects_structural_problems(self):
        cases = [
            lambda d: d.update(schema_version="2"),
            lambda d: d.update(extra=True),
            lambda d: d["products"].update(APP9999={"topics": []}),
            lambda d: d["products"]["starteam"].update(extra=1),
            lambda d: d["products"]["starteam"]["topics"].append(dict(self.first_topic(d))),
            lambda d: self.first_topic(d).update(id="Folder Comparison"),
            lambda d: self.first_topic(d).update(label="See https://example.com"),
            lambda d: self.first_topic(d).update(label=""),
            lambda d: self.first_topic(d).update(terms=[]),
            lambda d: self.first_topic(d).update(terms=["a1", "folders"]),
            lambda d: self.first_topic(d).update(terms=["one", "two", "three", "four", "five"]),
            lambda d: self.first_topic(d).update(terms="folders"),
            lambda d: self.first_topic(d).update(notes="x"),
        ]
        for index, mutate in enumerate(cases):
            with self.subTest(case=index):
                self.assertRejected(mutate)

    def test_malformed_values_always_raise_vocabulary_error(self):
        # Codex review of phase 1a: an unhashable term raised TypeError.
        bad_values = (None, 1, True, [], {}, [[]], [{}], ["folders", ["x"]],
                      ["folders", {"x": 1}], "folders")
        fields = ("id", "label", "terms")
        for field in fields:
            for value in bad_values:
                if field != "terms" and isinstance(value, str):
                    continue          # a plain word is a valid id or label
                data = json.loads(json.dumps(SYNTHETIC_VOCABULARY))
                data["products"]["starteam"]["topics"][0][field] = value
                with self.subTest(field=field, value=value):
                    try:
                        TopicVocabulary.from_dict(data, registry())
                    except VocabularyError:
                        pass
                    else:
                        self.fail("accepted malformed configuration")
        for container in ([[]], [None], ["x"], {"topics": {}}, None, 1):
            data = json.loads(json.dumps(SYNTHETIC_VOCABULARY))
            if isinstance(container, dict):
                data["products"]["starteam"] = container
            else:
                data["products"]["starteam"]["topics"] = container
            with self.subTest(container=container), self.assertRaises(VocabularyError):
                TopicVocabulary.from_dict(data, registry())
        for top in ([], None, "x", {"schema_version": "1", "reviewed": [], "products": {}},
                    {"schema_version": [], "reviewed": "x", "products": {}},
                    {"schema_version": "1", "reviewed": "x", "products": []}):
            with self.subTest(top=top), self.assertRaises(VocabularyError):
                TopicVocabulary.from_dict(top, registry())
        for text in ("[", '{"a": [1, {"b": }]}', "null"):
            with self.subTest(text=text), self.assertRaises(VocabularyError):
                TopicVocabulary.from_json(text, registry())

    def test_rejects_duplicate_json_keys(self):
        text = '{"schema_version": "1", "schema_version": "1", "reviewed": "x", "products": {}}'
        with self.assertRaises(VocabularyError):
            TopicVocabulary.from_json(text, registry())

    def test_new_product_topics_need_configuration_only(self):
        q = vocabulary().build_query("APP0004", ("synthetic_versions",))
        self.assertEqual(q.text, "Content Server document versions")


# ---------------------------------------------------------------------------
# Query builder and the outgoing boundary
# ---------------------------------------------------------------------------

class TestQueryBuilder(unittest.TestCase):

    def setUp(self):
        self.vocabulary = vocabulary()

    def test_different_topics_give_different_queries(self):
        first = self.vocabulary.build_query("starteam", ("folder_comparison",))
        second = self.vocabulary.build_query("starteam", ("synthetic_labels",))
        self.assertNotEqual(first.text, second.text)

    def test_terms_are_deduplicated_in_topic_order(self):
        q = self.vocabulary.build_query("starteam", ("synthetic_labels", "folder_comparison"))
        self.assertEqual(q.terms, ("labels", "folders", "comparing", "merging"))

    def test_unknown_or_foreign_topic_gives_no_query(self):
        self.assertIsNone(self.vocabulary.build_query("starteam", ("not_configured",)))
        self.assertIsNone(self.vocabulary.build_query("starteam", ("synthetic_versions",)))
        self.assertIsNone(self.vocabulary.build_query("APP0438", ("folder_comparison",)))
        self.assertIsNone(self.vocabulary.build_query("starteam", ()))
        self.assertIsNone(self.vocabulary.build_query("APP9999", ("folder_comparison",)))

    def test_builder_never_takes_customer_text(self):
        params = list(inspect.signature(TopicVocabulary.build_query).parameters)
        self.assertEqual(params, ["self", "product_id", "topic_ids"])

    def test_permits_only_queries_the_vocabulary_would_build(self):
        built = self.vocabulary.build_query("starteam", ("folder_comparison",))
        self.assertTrue(self.vocabulary.permits(built))
        for changes in ({"terms": built.terms + ("secret",)},
                        {"terms": tuple(reversed(built.terms))},
                        {"product_name": "Content Server"},
                        {"product_id": "APP0004"},
                        {"topic_ids": ("synthetic_versions",)}):
            with self.subTest(changes=changes):
                self.assertFalse(self.vocabulary.permits(dataclasses.replace(built, **changes)))


class TestOutgoingQueryBoundary(unittest.TestCase):
    """A18: sensitive message content never reaches the OpenText query."""

    MESSAGE = ("Jane Doe here (jane.doe@example.com). On db01.corp.example at 10.0.0.5, "
               "ticket 4471, key sk-test-placeholder: how do I compare two folders in "
               "StarTeam before merging them?")

    def setUp(self):
        self.registry = registry()
        self.vocabulary = TopicVocabulary.from_file(TOPICS_PATH, self.registry)
        self.names = self.registry.product_names()
        self.ids = self.vocabulary.topic_ids()

    def payload(self, **changes):
        base = {
            "product_mention": "listed", "product_name": "StarTeam",
            "resource_type": "documentation", "version": None, "version_unavailable": False,
            "component": None, "has_symptom": False, "symptom_category": None,
            "error_code": None, "affected_users": None, "sign_in_working": None,
            "is_lifecycle_question": False, "topic_ids": ["folder_comparison"],
        }
        base.update(changes)
        return base

    def test_query_contains_only_approved_terms(self):
        result = validate_extraction(self.payload(), self.names, self.ids)
        product_id = self.registry.resolve_product_id(result.intent.product_name)
        q = self.vocabulary.build_query(product_id, result.topic_ids)
        self.assertEqual(q.text, "StarTeam comparing merging folders")
        self.assertTrue(self.vocabulary.permits(q))
        for fragment in ("Jane", "jane.doe", "db01", "10.0.0.5", "4471", "sk-test", "two"):
            self.assertNotIn(fragment, q.text)

    def test_model_cannot_smuggle_text_through_topic_ids(self):
        for ids in (["jane.doe@example.com"], ["folder_comparison db01"], ["Folder_Comparison"]):
            with self.subTest(ids=ids), self.assertRaises(ExtractionError):
                validate_extraction(self.payload(topic_ids=ids), self.names, self.ids)


if __name__ == "__main__":
    unittest.main()
