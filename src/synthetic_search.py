"""
Synthetic search adapter for CI and the labelled offline demonstration.

Deterministic and offline.  Responses come from fixtures/synthetic/search.json
(or a dict in tests) keyed by product and topic.  Rows are deliberately
untrusted: they may be malformed, for another product, restricted or carry
injected instructions.  They pass through src/evidence.build_result exactly as
a live adapter's rows would.

The adapter receives only a SearchQuery.  It records each query it was sent so
tests can prove nothing else reached it.  It never raises for a search: a
query this vocabulary would not build is answered INVALID without a lookup.

Standard library only.
"""

import json
from pathlib import Path

from src.conversation import SearchOutcome
from src.evidence import build_result
from src.registry import ResourceRegistry
from src.retrieval import SearchQuery, SearchResult
from src.topics import TopicVocabulary

__all__ = ["SyntheticFixtureError", "SyntheticSearchAdapter"]

_FAILURES = frozenset(SearchOutcome) - {SearchOutcome.NOT_ATTEMPTED, SearchOutcome.RESULTS}


class SyntheticFixtureError(Exception):
    """The synthetic search fixture is invalid."""


class SyntheticSearchAdapter:
    mode = "synthetic"
    label = "Synthetic search · offline fixture"

    def __init__(self, vocabulary: TopicVocabulary,
                 responses: dict[tuple[str, str], tuple[SearchOutcome, list]] | None = None,
                 forced: SearchOutcome | None = None) -> None:
        if forced is not None and forced not in _FAILURES:
            raise SyntheticFixtureError("a forced outcome must be a failure outcome")
        self.vocabulary = vocabulary
        self._responses = dict(responses or {})
        self._forced = forced
        self.queries: list[SearchQuery] = []

    @classmethod
    def forced(cls, vocabulary: TopicVocabulary, outcome: SearchOutcome) -> "SyntheticSearchAdapter":
        """Every search returns this failure outcome (denied, timeout, ...)."""
        return cls(vocabulary, forced=SearchOutcome(outcome))

    @classmethod
    def from_file(cls, path: Path, registry: ResourceRegistry,
                  vocabulary: TopicVocabulary) -> "SyntheticSearchAdapter":
        try:
            data = json.loads(Path(path).read_text("utf-8"))
        except (OSError, ValueError) as exc:
            raise SyntheticFixtureError(f"cannot read {path}: {exc}") from None
        return cls.from_dict(data, registry, vocabulary)

    @classmethod
    def from_dict(cls, data: object, registry: ResourceRegistry,
                  vocabulary: TopicVocabulary) -> "SyntheticSearchAdapter":
        if (not isinstance(data, dict) or set(data) != {"synthetic", "notice", "responses"}
                or data["synthetic"] is not True or not isinstance(data["responses"], list)):
            raise SyntheticFixtureError(
                "fixture must be marked synthetic and list responses")
        responses = {}
        for i, item in enumerate(data["responses"]):
            if not isinstance(item, dict) or set(item) != {"product_id", "topic_id",
                                                            "outcome", "rows"}:
                raise SyntheticFixtureError(f"responses[{i}] has unexpected keys")
            product_id, topic_id = item["product_id"], item["topic_id"]
            if topic_id not in {t.topic_id for t in vocabulary.topics_for(product_id)}:
                raise SyntheticFixtureError(f"responses[{i}]: unknown product or topic")
            try:
                outcome = SearchOutcome(item["outcome"])
            except ValueError:
                raise SyntheticFixtureError(f"responses[{i}]: unknown outcome") from None
            if outcome is SearchOutcome.NOT_ATTEMPTED or not isinstance(item["rows"], list):
                raise SyntheticFixtureError(f"responses[{i}]: invalid outcome or rows")
            if (product_id, topic_id) in responses:
                raise SyntheticFixtureError(f"responses[{i}]: duplicate product and topic")
            # Rows stay raw on purpose: validating them is src/evidence.py's job.
            responses[(product_id, topic_id)] = (outcome, item["rows"])
        return cls(vocabulary, responses)

    def search(self, query: SearchQuery) -> SearchResult:
        self.queries.append(query)
        if not self.vocabulary.permits(query):
            return SearchResult.failed(query, SearchOutcome.INVALID)
        if self._forced is not None:
            return SearchResult.failed(query, self._forced)
        rows: list = []
        for topic_id in query.topic_ids:
            outcome, topic_rows = self._responses.get(
                (query.product_id, topic_id), (SearchOutcome.RESULTS, []))
            if outcome is not SearchOutcome.RESULTS:
                return SearchResult.failed(query, outcome)
            rows.extend(topic_rows)
        return build_result(query, rows)
