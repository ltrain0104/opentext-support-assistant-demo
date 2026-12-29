"""
Evidence validation, in two independent stages.

1. build_result (used by every adapter): untrusted rows -> Evidence.
   Metadata is validated before any Evidence exists.  Each row must carry an
   explicit access classification, "public" or "restricted"; a missing or
   unknown value makes the row unusable.  Summaries, bodies and unknown
   fields are discarded unread.  Rows for another product are dropped
   so the SearchResult contract holds.

2. screen (run by the service on whatever an adapter returns): Evidence ->
   reviewed guidance entries.  A result is usable only if, for the queried
   product and one of the queried topics, its URL is exactly a reviewed
   guidance URL and its document type and source match that entry, and it
   is not restricted.  A document listed as both public and restricted is
   excluded entirely.  Retrieved titles are never shown; the entry's own
   title and steps are.  The outcome does not depend on result order.

The synthetic row shape is defined here for offline tests.  It is not the
OpenText response format, which must be verified live before a live adapter
maps it (phase 3).

Standard library only.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType

from src.conversation import SearchOutcome
from src.guidance import GuidanceEntry, GuidanceLibrary
from src.retrieval import ContractError, Evidence, SearchQuery, SearchResult

_REQUIRED = ("product_id", "title", "url", "document_type", "source")
# Synthetic classification only.  The live API's entitlement signal is
# unverified and must be mapped explicitly by a live adapter (phase 3).
_ACCESS = {"public": False, "restricted": True}


class Rejection(StrEnum):
    OTHER_PRODUCT = "other_product"
    RESTRICTED = "restricted"
    CONFLICTING_ACCESS = "conflicting_access"
    UNREVIEWED = "unreviewed_destination"
    OTHER_TOPIC = "other_topic"
    DOCUMENT_TYPE = "document_type"
    SOURCE = "source"


def parse_row(row: object) -> Evidence | None:
    """Evidence from one untrusted row, or None if its metadata is unusable."""
    if not isinstance(row, dict) or not all(k in row for k in (*_REQUIRED, "access")):
        return None
    access = row["access"]
    if not isinstance(access, str) or access not in _ACCESS:
        return None
    try:
        return Evidence(**{k: row[k] for k in _REQUIRED}, restricted=_ACCESS[access])
    except (ContractError, TypeError):
        return None


def build_result(query: SearchQuery, rows: object) -> SearchResult:
    if not isinstance(rows, (list, tuple)):
        return SearchResult.failed(query, SearchOutcome.INVALID)
    if not rows:
        return SearchResult.failed(query, SearchOutcome.EMPTY)
    parsed = [(r, parse_row(r)) for r in rows]
    # A restricted listing wins even when its other metadata is unusable.
    # Complete restricted rows are handled by screen(); here a malformed one
    # still marks its product and URL as restricted before it is dropped.
    restricted = {(r["product_id"], r["url"]) for r, e in parsed
                  if e is None and isinstance(r, dict) and r.get("access") == "restricted"
                  and isinstance(r.get("product_id"), str) and isinstance(r.get("url"), str)}
    parsed = [replace(e, restricted=True) if (e.product_id, e.url) in restricted else e
              for _, e in parsed if e is not None]
    if not parsed:
        return SearchResult.failed(query, SearchOutcome.INVALID)
    own = tuple(e for e in parsed if e.product_id == query.product_id)
    if not own:
        return SearchResult.failed(query, SearchOutcome.NO_MATCHES)
    return SearchResult.results(query, own)


@dataclass(frozen=True)
class Screening:
    entries: tuple[GuidanceEntry, ...] = ()
    rejected: Mapping[Rejection, int] = field(default_factory=dict)

    @property
    def set_aside(self) -> int:
        return sum(self.rejected.values())


def _reason(evidence: Evidence, query: SearchQuery,
            library: GuidanceLibrary) -> tuple[Rejection | None, GuidanceEntry | None]:
    if evidence.product_id != query.product_id:
        return Rejection.OTHER_PRODUCT, None
    if evidence.restricted:
        return Rejection.RESTRICTED, None
    entry = library.by_url(query.product_id, evidence.url)
    if entry is None:
        return Rejection.UNREVIEWED, None
    if entry.topic_id not in query.topic_ids:
        return Rejection.OTHER_TOPIC, None
    if evidence.document_type != entry.document_type:
        return Rejection.DOCUMENT_TYPE, None
    if evidence.source != entry.source:
        return Rejection.SOURCE, None
    return None, entry


def screen(result: SearchResult, query: SearchQuery, library: GuidanceLibrary) -> Screening:
    if result.outcome is not SearchOutcome.RESULTS or result.query != query:
        return Screening()
    usable: dict[str, GuidanceEntry] = {}
    rejected: Counter[Rejection] = Counter()
    # Any restricted listing of a document taints every listing of it, so the
    # outcome cannot depend on which classification arrives first.
    restricted = {(e.product_id, e.url) for e in result.evidence if e.restricted}
    for evidence in result.evidence:
        if not evidence.restricted and (evidence.product_id, evidence.url) in restricted:
            rejected[Rejection.CONFLICTING_ACCESS] += 1
            continue
        reason, entry = _reason(evidence, query, library)
        if reason is None:
            usable[entry.entry_id] = entry
        else:
            rejected[reason] += 1
    entries = tuple(sorted(usable.values(),
                           key=lambda e: (query.topic_ids.index(e.topic_id), e.entry_id)))
    return Screening(entries, MappingProxyType(dict(rejected)))
