"""
Retrieval contracts: query, evidence, result and the search adapter protocol.

The server builds every query from the confirmed product and approved topic
vocabulary (src/topics.py).  Customer text never reaches a query.  An adapter
receives only a SearchQuery and returns a SearchResult; it cannot see the
conversation, the message or a session.

Evidence carries the fields needed to cite a document.  It has no summary
field: retrieved summaries and HTML are untrusted and are not carried.

Standard library only.  No adapter is implemented in this module.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable
from urllib.parse import urlparse

from src.conversation import SearchOutcome

__all__ = [
    "ContractError", "Evidence", "NotSearchedReason", "SearchAdapter",
    "SearchOutcome", "SearchQuery", "SearchResult",
]

MAX_TOPICS = 3
MAX_TERMS = 12
MAX_TITLE = 200
MAX_URL = 2048

# Lowercase ASCII words, optionally one hyphenated part.  No digits, dots, @
# or spaces, so identifiers, addresses, hosts and versions cannot appear.
TERM = re.compile(r"[a-z]{2,24}(?:-[a-z]{2,24})?")
TOPIC_ID = re.compile(r"[a-z][a-z0-9_]{1,39}")
PRODUCT_NAME = re.compile(r"[A-Za-z][A-Za-z ]{0,59}")


class ContractError(ValueError):
    """A retrieval value violates its contract.  Never contains customer text."""


class NotSearchedReason(StrEnum):
    NO_APPROVED_TOPIC = "no_approved_topic"   # product has no matching vocabulary topic
    NOT_CONFIGURED = "not_configured"         # no search adapter for this server


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True)
class SearchQuery:
    """An outgoing search.  Construct through TopicVocabulary.build_query."""
    product_id: str
    product_name: str
    topic_ids: tuple[str, ...]
    terms: tuple[str, ...]

    def __post_init__(self) -> None:
        _text(self.product_id, "product_id")
        if not isinstance(self.product_name, str) or not PRODUCT_NAME.fullmatch(self.product_name):
            raise ContractError("product_name has an unsupported format")
        for name, values, pattern, limit in (("topic_ids", self.topic_ids, TOPIC_ID, MAX_TOPICS),
                                             ("terms", self.terms, TERM, MAX_TERMS)):
            if not isinstance(values, tuple) or not 1 <= len(values) <= limit:
                raise ContractError(f"{name} must be a tuple of 1 to {limit} values")
            if not all(isinstance(v, str) and pattern.fullmatch(v) for v in values):
                raise ContractError(f"{name} contains an unsupported value")

    @property
    def text(self) -> str:
        return " ".join((self.product_name, *self.terms))


@dataclass(frozen=True)
class Evidence:
    """A citable search result, bound to a product.  No summary or body.

    restricted marks a result the searching account could see but that needs
    additional entitlement to open.  Restricted results are never used.
    """
    product_id: str
    title: str
    url: str
    document_type: str
    source: str
    restricted: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.restricted, bool):
            raise ContractError("restricted must be a bool")
        for name in ("product_id", "document_type", "source"):
            _text(getattr(self, name), name)
        title = _text(self.title, "title")
        if len(title) > MAX_TITLE or any(c in "<>" or ord(c) < 32 or ord(c) == 127 for c in title):
            raise ContractError("title is too long or contains markup or control characters")
        url = _text(self.url, "url")
        if len(url) > MAX_URL or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
            raise ContractError("url is too long or contains whitespace")
        try:
            parsed = urlparse(url)
            port = parsed.port
        except ValueError:
            raise ContractError("url is malformed") from None
        if (parsed.scheme != "https" or not parsed.hostname or "@" in parsed.netloc
                or port not in (None, 443)):
            raise ContractError("url must be https on the default port without credentials")


@dataclass(frozen=True)
class SearchResult:
    """One search outcome.  Evidence appears only with RESULTS, and every item
    belongs to the queried product."""
    outcome: SearchOutcome
    query: SearchQuery | None = None
    evidence: tuple[Evidence, ...] = ()
    reason: NotSearchedReason | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.outcome, SearchOutcome):
            raise ContractError("outcome must be a SearchOutcome")
        if not isinstance(self.evidence, tuple) or not all(
                isinstance(e, Evidence) for e in self.evidence):
            raise ContractError("evidence must be a tuple of Evidence")
        if self.outcome is SearchOutcome.NOT_ATTEMPTED:
            if self.query is not None or not isinstance(self.reason, NotSearchedReason):
                raise ContractError("a search not attempted has a reason and no query")
        elif not isinstance(self.query, SearchQuery) or self.reason is not None:
            raise ContractError("an attempted search names its query and has no reason")
        if (self.outcome is SearchOutcome.RESULTS) != bool(self.evidence):
            raise ContractError("evidence is present exactly when the outcome is RESULTS")
        if any(e.product_id != self.query.product_id for e in self.evidence):
            raise ContractError("evidence must belong to the query's product")

    @classmethod
    def not_attempted(cls, reason: NotSearchedReason) -> "SearchResult":
        return cls(SearchOutcome.NOT_ATTEMPTED, reason=reason)

    @classmethod
    def failed(cls, query: SearchQuery, outcome: SearchOutcome) -> "SearchResult":
        """Denied, unavailable, invalid, empty or no matches."""
        if outcome in (SearchOutcome.RESULTS, SearchOutcome.NOT_ATTEMPTED):
            raise ContractError("failed() takes an attempted outcome without evidence")
        return cls(outcome, query=query)

    @classmethod
    def results(cls, query: SearchQuery, evidence: tuple[Evidence, ...]) -> "SearchResult":
        return cls(SearchOutcome.RESULTS, query=query, evidence=evidence)


@runtime_checkable
class SearchAdapter(Protocol):
    """Read-only search.  Implementations must call TopicVocabulary.permits()
    before sending and map every failure to a SearchResult, never raise."""
    mode: str     # "synthetic" or "live"
    label: str    # human-readable label for the interface

    def search(self, query: SearchQuery) -> SearchResult: ...
