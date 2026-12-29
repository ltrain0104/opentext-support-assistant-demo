"""
Configuration-driven topic vocabulary: the only source of outgoing search terms.

config/topics.json lists, for each registry product, reviewed topics with a
stable id, a customer-facing label and a few search terms.  The model may
only choose topic ids; the server maps ids to terms and adds the registry's
canonical product name.  Adding a product or topic is a configuration change
and a review, not a code change.

Loading validates the whole file and fails closed: unknown keys, duplicate
JSON keys, unknown products, malformed ids, labels or terms reject it.

Standard library only.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from src.extraction import TopicOption
from src.registry import ResourceRegistry
from src.retrieval import MAX_TOPICS, PRODUCT_NAME, TERM, TOPIC_ID, SearchQuery

SCHEMA_VERSION = "1"
MAX_TOPICS_PER_PRODUCT = 50
MAX_TERMS_PER_TOPIC = 4
MAX_LABEL = 80
_URL_HINT = re.compile(r"://|www\.|https?:", re.IGNORECASE)


class VocabularyError(Exception):
    """The topic configuration is invalid.  Startup must not continue."""


@dataclass(frozen=True)
class Topic:
    topic_id: str
    label: str
    terms: tuple[str, ...]


def _exact_keys(value: object, keys: set[str], where: str) -> dict:
    if not isinstance(value, dict) or set(value) != keys:
        raise VocabularyError(f"{where} must be an object with keys {sorted(keys)}")
    return value


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise VocabularyError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _topic(raw: object, where: str) -> Topic:
    raw = _exact_keys(raw, {"id", "label", "terms"}, where)
    topic_id, label, terms = raw["id"], raw["label"], raw["terms"]
    if not isinstance(topic_id, str) or not TOPIC_ID.fullmatch(topic_id):
        raise VocabularyError(f"{where}: id has an unsupported format")
    if (not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL
            or not label.isprintable() or any(c in "<>" for c in label)
            or _URL_HINT.search(label)):
        raise VocabularyError(f"{where}: label must be short plain text")
    # Element types are checked before duplicates: set() of a nested list or
    # object would raise TypeError instead of a configuration error.
    if (not isinstance(terms, list) or not 1 <= len(terms) <= MAX_TERMS_PER_TOPIC
            or not all(isinstance(t, str) and TERM.fullmatch(t) for t in terms)
            or len(set(terms)) != len(terms)):
        raise VocabularyError(
            f"{where}: terms must be 1 to {MAX_TERMS_PER_TOPIC} distinct lowercase words")
    return Topic(topic_id, label, tuple(terms))


class TopicVocabulary:

    def __init__(self, registry: ResourceRegistry,
                 products: Mapping[str, Iterable[Topic]] | None = None) -> None:
        self._registry = registry
        topics: dict[str, tuple[Topic, ...]] = {}
        for product_id, entries in (products or {}).items():
            name = registry.get_canonical_name(product_id)
            if name is None:
                raise VocabularyError(f"{product_id}: not a registry product")
            if not PRODUCT_NAME.fullmatch(name):
                raise VocabularyError(f"{product_id}: product name cannot be used in a query")
            entries = tuple(entries)
            ids = [t.topic_id for t in entries]
            if len(entries) > MAX_TOPICS_PER_PRODUCT or len(set(ids)) != len(ids):
                raise VocabularyError(f"{product_id}: too many or duplicate topics")
            topics[product_id] = entries
        self._topics = MappingProxyType(topics)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    @classmethod
    def empty(cls, registry: ResourceRegistry) -> "TopicVocabulary":
        return cls(registry)

    @classmethod
    def combine(cls, registry: ResourceRegistry,
                *vocabularies: "TopicVocabulary") -> "TopicVocabulary":
        """Merge separately validated files, such as the reviewed vocabulary and
        the synthetic demo vocabulary.  A topic id defined twice for one
        product is rejected."""
        products: dict[str, list[Topic]] = {}
        for vocabulary in vocabularies:
            for product_id, topics in vocabulary._topics.items():
                products.setdefault(product_id, []).extend(topics)
        return cls(registry, products)

    @classmethod
    def from_file(cls, path: Path, registry: ResourceRegistry) -> "TopicVocabulary":
        try:
            text = Path(path).read_text("utf-8")
        except OSError as exc:
            raise VocabularyError(f"cannot read {path}: {exc}") from exc
        return cls.from_json(text, registry)

    @classmethod
    def from_json(cls, text: str, registry: ResourceRegistry) -> "TopicVocabulary":
        try:
            data = json.loads(text, object_pairs_hook=_no_duplicates)
        except (ValueError, RecursionError):
            raise VocabularyError("topic configuration is not valid JSON") from None
        return cls.from_dict(data, registry)

    @classmethod
    def from_dict(cls, data: object, registry: ResourceRegistry) -> "TopicVocabulary":
        data = _exact_keys(data, {"schema_version", "reviewed", "products"}, "configuration")
        if data["schema_version"] != SCHEMA_VERSION:
            raise VocabularyError(f"schema_version must be {SCHEMA_VERSION!r}")
        if not isinstance(data["reviewed"], str) or not data["reviewed"].strip():
            raise VocabularyError("reviewed must be a non-empty string")
        if not isinstance(data["products"], dict):
            raise VocabularyError("products must be an object")
        products = {}
        for product_id, entry in data["products"].items():
            entry = _exact_keys(entry, {"topics"}, product_id)
            if not isinstance(entry["topics"], list):
                raise VocabularyError(f"{product_id}: topics must be a list")
            products[product_id] = [_topic(t, f"{product_id}[{i}]")
                                    for i, t in enumerate(entry["topics"])]
        return cls(registry, products)

    # ------------------------------------------------------------------
    # Model context
    # ------------------------------------------------------------------

    def topics_for(self, product_id: str) -> tuple[Topic, ...]:
        return self._topics.get(product_id, ())

    def options(self) -> tuple[TopicOption, ...]:
        """Ids and labels offered to the model.  Terms are never sent to it."""
        return tuple(
            TopicOption(self._registry.get_canonical_name(pid), t.topic_id, t.label)
            for pid, topics in self._topics.items() for t in topics
        )

    def topic_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(t.topic_id for ts in self._topics.values() for t in ts))

    # ------------------------------------------------------------------
    # Outgoing queries
    # ------------------------------------------------------------------

    def build_query(self, product_id: str, topic_ids: Iterable[str]) -> SearchQuery | None:
        """The approved query for a confirmed product and validated topic ids.

        None when the product has no vocabulary or no id belongs to it.  The
        signature takes no customer text by design.
        """
        by_id = {t.topic_id: t for t in self.topics_for(product_id)}
        selected = list(dict.fromkeys(i for i in topic_ids if i in by_id))[:MAX_TOPICS]
        if not selected:
            return None
        terms = dict.fromkeys(term for i in selected for term in by_id[i].terms)
        return SearchQuery(product_id=product_id,
                           product_name=self._registry.get_canonical_name(product_id),
                           topic_ids=tuple(selected), terms=tuple(terms))

    def permits(self, query: object) -> bool:
        """True only for a query this vocabulary would build.  Adapters check it."""
        if not isinstance(query, SearchQuery):
            return False
        return self.build_query(query.product_id, query.topic_ids) == query
