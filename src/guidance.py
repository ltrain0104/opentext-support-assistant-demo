"""
Reviewed guidance: configuration that maps an approved document to the steps
the assistant may show, with its source and applicability.

Two kinds of file share one schema:

- config/guidance.json is reviewed real guidance ("evidence": "reviewed").
  Every URL must sit under a product path that this module pins in code.
- fixtures/synthetic/guidance.json is synthetic test guidance
  ("evidence": "synthetic").  Its URLs must use the reserved host
  kb.synthetic.example, its titles start with "Synthetic" and it has no
  review date, so it cannot pass for real guidance.

Retrieved text never becomes guidance.  A search result only selects an
entry, by exact URL (src/evidence.py); the steps shown are the entry's own.

Applicability is explicit and never inferred from a URL:

- versions: the recorded versions (and optional component) it applies to.
- version_independent: requires a written basis.
- not_recorded: the reviewer did not record a version scope.  Candidate
  decision after the phase 1b review: the source is cited but its steps are
  withheld until applicability is reviewed.  A version collected for the
  support draft cannot establish applicability.

Standard library only.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from src.conversation import ConversationState, _safe_component, _safe_version
from src.registry import ResourceRegistry
from src.retrieval import ContractError, Evidence, SearchQuery
from src.topics import TopicVocabulary

SCHEMA_VERSION = "1"
SYNTHETIC_HOST = "kb.synthetic.example"
MAX_STEPS = 8
MAX_TEXT = 300

# Reviewed guidance may only cite documents under these product paths.  Kept
# in code so editing the configuration cannot approve a new site.
REVIEWED_PREFIXES = MappingProxyType({
    "starteam": ("https://admhelp.microfocus.com/starteam/",),
})

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_URL_HINT = re.compile(r"://|www\.|https?:", re.IGNORECASE)
_ID = re.compile(r"[a-z][a-z0-9_]{1,59}")
_ENTRY_KEYS = {"id", "product_id", "topic_id", "title", "url", "document_type", "source",
               "reviewed", "applicability", "steps", "notes", "supersedes"}


class GuidanceError(Exception):
    """The guidance configuration is invalid.  Startup must not continue."""


class Scope(StrEnum):
    VERSIONS = "versions"
    VERSION_INDEPENDENT = "version_independent"
    NOT_RECORDED = "not_recorded"


@dataclass(frozen=True)
class GuidanceEntry:
    entry_id: str
    product_id: str
    topic_id: str
    title: str
    url: str
    document_type: str
    source: str
    evidence: str                    # "reviewed" or "synthetic"
    reviewed: str | None
    scope: Scope
    versions: tuple[str, ...]
    component: str | None
    basis: str | None
    steps: tuple[str, ...]
    notes: tuple[str, ...]
    supersedes: tuple[str, ...]


def _plain(value: object, where: str, *, limit: int = MAX_TEXT) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or not value.isprintable() or "<" in value or _URL_HINT.search(value)):
        raise GuidanceError(f"{where} must be short plain text without markup or links")
    return value


def _texts(value: object, where: str, *, minimum: int) -> tuple[str, ...]:
    if not isinstance(value, list) or not minimum <= len(value) <= MAX_STEPS:
        raise GuidanceError(f"{where} must be a list of {minimum} to {MAX_STEPS} items")
    return tuple(_plain(v, where) for v in value)


def _applicability(raw: object, where: str):
    if not isinstance(raw, dict) or "scope" not in raw:
        raise GuidanceError(f"{where}: applicability needs a scope")
    try:
        scope = Scope(raw["scope"])
    except (ValueError, TypeError):
        raise GuidanceError(f"{where}: unknown applicability scope") from None
    keys = {Scope.VERSIONS: {"scope", "versions", "component"},
            Scope.VERSION_INDEPENDENT: {"scope", "basis"},
            Scope.NOT_RECORDED: {"scope"}}[scope]
    if set(raw) != keys:
        raise GuidanceError(f"{where}: applicability keys must be {sorted(keys)}")
    versions, component, basis = (), None, None
    if scope is Scope.VERSIONS:
        values = raw["versions"]
        if (not isinstance(values, list) or not values
                or not all(isinstance(v, str) and _safe_version(v) == v for v in values)):
            raise GuidanceError(f"{where}: versions must be numeric version strings")
        versions = tuple(values)
        if raw["component"] is not None:
            if not isinstance(raw["component"], str) or _safe_component(raw["component"]) != raw["component"]:
                raise GuidanceError(f"{where}: component must be a known component label")
            component = raw["component"]
    elif scope is Scope.VERSION_INDEPENDENT:
        basis = _plain(raw["basis"], f"{where}: basis")
    return scope, versions, component, basis


def _url(value: object, where: str, product_id: str, evidence: str) -> str:
    try:
        Evidence(product_id=product_id, title="check", url=value, document_type="check",
                 source="check")
    except ContractError:
        raise GuidanceError(f"{where}: url is not a safe https link") from None
    if evidence == "synthetic":
        prefixes = (f"https://{SYNTHETIC_HOST}/{product_id}/",)
    else:
        prefixes = REVIEWED_PREFIXES.get(product_id, ())
    if not any(value.startswith(p) and len(value) > len(p) for p in prefixes):
        raise GuidanceError(f"{where}: url is outside the approved paths for {product_id}")
    return value


def _entry(raw: object, where: str, evidence: str, registry: ResourceRegistry,
           vocabulary: TopicVocabulary) -> GuidanceEntry:
    if not isinstance(raw, dict) or set(raw) != _ENTRY_KEYS:
        raise GuidanceError(f"{where} must be an object with keys {sorted(_ENTRY_KEYS)}")
    entry_id, product_id, topic_id = raw["id"], raw["product_id"], raw["topic_id"]
    if not isinstance(entry_id, str) or not _ID.fullmatch(entry_id):
        raise GuidanceError(f"{where}: id has an unsupported format")
    if not isinstance(product_id, str) or registry.get_canonical_name(product_id) is None:
        raise GuidanceError(f"{where}: not a registry product")
    if topic_id not in {t.topic_id for t in vocabulary.topics_for(product_id)}:
        raise GuidanceError(f"{where}: topic is not in the product's vocabulary")
    title = _plain(raw["title"], f"{where}: title", limit=120)
    reviewed = raw["reviewed"]
    if evidence == "synthetic":
        if not title.startswith("Synthetic") or reviewed is not None:
            raise GuidanceError(f"{where}: synthetic entries need a 'Synthetic' title "
                                "and no review date")
    elif not isinstance(reviewed, str) or not _DATE.fullmatch(reviewed):
        raise GuidanceError(f"{where}: reviewed must be a YYYY-MM-DD date")
    supersedes = raw["supersedes"]
    if not isinstance(supersedes, list) or not all(
            isinstance(s, str) and _ID.fullmatch(s) for s in supersedes):
        raise GuidanceError(f"{where}: supersedes must be a list of entry ids")
    scope, versions, component, basis = _applicability(raw["applicability"], where)
    return GuidanceEntry(
        entry_id=entry_id, product_id=product_id, topic_id=topic_id, title=title,
        url=_url(raw["url"], where, product_id, evidence),
        document_type=_plain(raw["document_type"], f"{where}: document_type", limit=40),
        source=_plain(raw["source"], f"{where}: source", limit=80),
        evidence=evidence, reviewed=reviewed, scope=scope, versions=versions,
        component=component, basis=basis,
        steps=_texts(raw["steps"], f"{where}: steps",
                     minimum=0 if scope is Scope.NOT_RECORDED else 1),
        notes=_texts(raw["notes"], f"{where}: notes", minimum=0),
        supersedes=tuple(supersedes),
    )


class GuidanceLibrary:

    def __init__(self, entries: Iterable[GuidanceEntry] = ()) -> None:
        entries = tuple(sorted(entries, key=lambda e: e.entry_id))
        ids = [e.entry_id for e in entries]
        urls = [(e.product_id, e.url) for e in entries]
        if len(set(ids)) != len(ids) or len(set(urls)) != len(urls):
            raise GuidanceError("guidance ids and product URLs must be unique")
        by_id = {e.entry_id: e for e in entries}
        for e in entries:
            for old in e.supersedes:
                target = by_id.get(old)
                if (target is None or old == e.entry_id
                        or (target.product_id, target.topic_id) != (e.product_id, e.topic_id)):
                    raise GuidanceError(f"{e.entry_id}: supersedes an unknown or unrelated entry")
        self._entries = entries
        self._by_url = MappingProxyType({(e.product_id, e.url): e for e in entries})

    @classmethod
    def empty(cls) -> "GuidanceLibrary":
        return cls()

    @classmethod
    def combine(cls, *libraries: "GuidanceLibrary") -> "GuidanceLibrary":
        return cls(e for library in libraries for e in library.entries())

    @classmethod
    def from_file(cls, path: Path, registry: ResourceRegistry,
                  vocabulary: TopicVocabulary) -> "GuidanceLibrary":
        try:
            data = json.loads(Path(path).read_text("utf-8"))
        except (OSError, ValueError) as exc:
            raise GuidanceError(f"cannot read guidance {path}: {exc}") from None
        return cls.from_dict(data, registry, vocabulary)

    @classmethod
    def from_dict(cls, data: object, registry: ResourceRegistry,
                  vocabulary: TopicVocabulary) -> "GuidanceLibrary":
        if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
            raise GuidanceError("guidance must be an object with schema_version '1'")
        evidence = data.get("evidence")
        expected = {"reviewed": {"schema_version", "evidence", "entries"},
                    "synthetic": {"schema_version", "evidence", "notice", "entries"}}
        if evidence not in expected or set(data) != expected[evidence]:
            raise GuidanceError("guidance evidence must be 'reviewed' or 'synthetic' "
                                "(synthetic files also carry a notice)")
        if not isinstance(data["entries"], list):
            raise GuidanceError("entries must be a list")
        return cls(_entry(raw, f"entries[{i}]", evidence, registry, vocabulary)
                   for i, raw in enumerate(data["entries"]))

    def entries(self) -> tuple[GuidanceEntry, ...]:
        return self._entries

    def by_url(self, product_id: str, url: str) -> GuidanceEntry | None:
        return self._by_url.get((product_id, url))


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------

class Status(StrEnum):
    ANSWER = "answer"
    NEEDS_VERSION = "needs_version"
    VERSION_UNKNOWN = "version_unknown"
    NOT_APPLICABLE = "not_applicable"
    CONFLICT = "conflict"
    NOT_ESTABLISHED = "not_established"   # applicability not recorded: cite, withhold steps
    NO_EVIDENCE = "no_evidence"


@dataclass(frozen=True)
class TopicDecision:
    topic_id: str
    status: Status
    entries: tuple[GuidanceEntry, ...]   # the selected entry for ANSWER, else candidates


@dataclass(frozen=True)
class Decision:
    topics: tuple[TopicDecision, ...]
    component: str | None = None         # component to name in a version question
    ask_for_handoff_version: bool = False

    @property
    def needs_version(self) -> bool:
        return self.ask_for_handoff_version or any(
            t.status is Status.NEEDS_VERSION for t in self.topics)

    @property
    def answers(self) -> tuple[GuidanceEntry, ...]:
        return tuple(e for t in self.topics if t.status is Status.ANSWER for e in t.entries)

    @property
    def unestablished(self) -> tuple[GuidanceEntry, ...]:
        return tuple(e for t in self.topics if t.status is Status.NOT_ESTABLISHED
                     for e in t.entries)


def _topic_decision(topic_id: str, candidates: list[GuidanceEntry],
                    state: ConversationState) -> tuple[TopicDecision, set[str]]:
    if not candidates:
        return TopicDecision(topic_id, Status.NO_EVIDENCE, ()), set()
    superseded = {old for e in candidates for old in e.supersedes}
    candidates = [e for e in candidates if e.entry_id not in superseded]
    applicable, unestablished, unknown_version, components = [], [], False, set()
    for e in candidates:
        if e.scope is Scope.NOT_RECORDED:
            unestablished.append(e)
            continue
        if e.scope is Scope.VERSION_INDEPENDENT:
            applicable.append(e)
            continue
        if e.component and state.version_component and e.component != state.version_component:
            continue
        if state.version is None:
            unknown_version = True
            if e.component:
                components.add(e.component)
        elif state.version in e.versions:
            applicable.append(e)
    entries = tuple(candidates)
    if unknown_version:
        askable = not state.version_unavailable and not state.version_pending
        status = Status.NEEDS_VERSION if askable else Status.VERSION_UNKNOWN
        return TopicDecision(topic_id, status, entries), components
    if not applicable and unestablished:
        return TopicDecision(topic_id, Status.NOT_ESTABLISHED, tuple(unestablished)), set()
    if not applicable:
        return TopicDecision(topic_id, Status.NOT_APPLICABLE, entries), set()
    if len({(e.steps, e.notes) for e in applicable}) > 1:
        return TopicDecision(topic_id, Status.CONFLICT, tuple(applicable)), set()
    return TopicDecision(topic_id, Status.ANSWER, (applicable[0],)), set()


def decide(entries: Iterable[GuidanceEntry], query: SearchQuery,
           state: ConversationState) -> Decision:
    """Choose guidance for each topic of the query.

    Deterministic: entries are grouped by topic in query order and sorted by
    id, so the order of search results cannot change the outcome.
    """
    pool = sorted({e.entry_id: e for e in entries if e.product_id == query.product_id}.values(),
                  key=lambda e: e.entry_id)
    topics, components = [], set()
    for topic_id in query.topic_ids:
        decision, wanted = _topic_decision(
            topic_id, [e for e in pool if e.topic_id == topic_id], state)
        topics.append(decision)
        components |= wanted
    component = next(iter(components)) if len(components) == 1 else None
    # A reviewed citation with no verified scope can still inform a support
    # request. Keep NOT_ESTABLISHED so a reply can never unlock its steps.
    ask_for_handoff = (
        len(topics) == 1 and topics[0].status is Status.NOT_ESTABLISHED
        and all(e.evidence == "reviewed" for e in topics[0].entries)
        and state.version is None and not state.version_unavailable
        and not state.version_pending
    )
    return Decision(tuple(topics), component, ask_for_handoff_version=ask_for_handoff)
