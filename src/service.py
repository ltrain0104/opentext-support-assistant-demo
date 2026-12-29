"""
Assistant service: server-side sessions and turn orchestration.

One turn:  bound the input -> extract (model or scripted double) -> validate
-> resolve a change of goal -> apply_intent (policy + registry) -> retrieve
(phase 1b) -> present.

Retrieval runs only for a confirmed product, outside a product or resource
clarification and lifecycle answer.  The query is built from the confirmed
product and the session's validated topic ids; the adapter never sees the
message. Only a reviewed guide's local id can survive until a version reply.

Authoritative state lives here, keyed by a random session id.  A failed
extraction raises and leaves the session exactly as it was.  Message bodies,
model replies, drafts and session ids are never logged.

Framework independent and standard library only.  The web layer wraps it.
"""

import dataclasses
import logging
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from src.answers import AnswerEngine
from src.conversation import (
    ConversationState,
    ResponseAction,
    SearchOutcome,
    apply_intent,
    best_resource,
    build_draft,
)
from src.evidence import Screening, screen
from src.extraction import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    Extractor,
    ProductMention,
    public_example_product,
    scripted_examples,
)
from src.guidance import GuidanceLibrary, decide
from src.opentext import Check, PortalSearch
from src.public_docs import rank_results
from src.presenter import (
    RetrievalTurn,
    SearchMode,
    present_goal_question,
    present_retrieval,
    present_turn,
    search_outcome_for,
    search_status,
)
from src.registry import ResourceRegistry
from src.resource_types import ResourceType
from src.retrieval import SearchAdapter, SearchQuery, SearchResult
from src.synthetic_search import SyntheticSearchAdapter
from src.topics import TopicVocabulary

__all__ = [
    "AssistantService", "MessageRejected", "SearchMode", "SessionBusy",
    "SessionNotFound", "TurnLimitReached",
]

log = logging.getLogger("assistant")


class SessionNotFound(Exception):
    """Unknown, expired, evicted or replaced session."""


class SessionBusy(Exception):
    """Another turn for the same session is in progress."""


class TurnLimitReached(Exception):
    """The session has used its turn allowance."""


class MessageRejected(Exception):
    """The message is empty or too long.  It was not sent to the extractor."""


@dataclass
class _Session:
    state: ConversationState
    created: float
    last_used: float
    portal_owner: object = field(default_factory=object, repr=False)
    turns: int = 0
    last_question: str | None = None
    outstanding: str | None = None
    pending_resource: ResourceType | None = None
    topic_ids: tuple[str, ...] = ()       # validated ids for the current issue
    held_topic_ids: tuple[str, ...] = ()  # from a turn awaiting product clarification
    pending_guide: str | None = None
    pending_manual_url: str | None = None
    pending_external_issue: ConversationState | None = None
    held_terms: tuple[str, ...] = ()
    external_product: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


class AssistantService:

    def __init__(
        self,
        registry: ResourceRegistry,
        extractor: Extractor,
        *,
        search_mode: SearchMode = SearchMode.NOT_CONFIGURED,
        portal_check: Check | None = None,
        vocabulary: TopicVocabulary | None = None,
        guidance: GuidanceLibrary | None = None,
        search_adapter: SearchAdapter | None = None,
        answer_engine: AnswerEngine | None = None,
        clock: Callable[[], float] = time.monotonic,
        session_ttl: float = 1800.0,
        max_sessions: int = 200,
        max_turns: int = 40,
        max_message_chars: int = 1000,
    ) -> None:
        self.registry = registry
        self.extractor = extractor
        self.search_mode = SearchMode(search_mode)
        # Startup check outcome: status display only.  It never changes the
        # directory or selects guidance (phase 1a).
        self.portal_check = portal_check
        self.vocabulary = vocabulary or TopicVocabulary.empty(registry)
        self.guidance = guidance or GuidanceLibrary.empty()
        if self.search_mode is SearchMode.LIVE and getattr(search_adapter, "mode", None) != "live":
            raise ValueError("Live search requires a live adapter.")
        if search_adapter is None and self.search_mode not in (SearchMode.NOT_CONFIGURED,
                                                               SearchMode.SYNTHETIC):
            # Older synthetic_* modes: every topic search returns that outcome.
            search_adapter = SyntheticSearchAdapter.forced(
                self.vocabulary, search_outcome_for(self.search_mode))
        if (search_adapter is None) != (self.search_mode is SearchMode.NOT_CONFIGURED):
            raise ValueError("A search adapter is required exactly when search is configured.")
        self.search_adapter = search_adapter
        self.answer_engine = answer_engine
        self.session_ttl = session_ttl
        self.max_sessions = max_sessions
        self.max_turns = max_turns
        self.max_message_chars = max_message_chars
        self._clock = clock
        self._sessions: OrderedDict[str, _Session] = OrderedDict()
        self._store_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------

    def new_session(self, replace: str | None = None) -> str:
        """Create a session.  Passing the previous id invalidates it."""
        now = self._clock()
        session_id = secrets.token_urlsafe(32)
        with self._store_lock:
            self._expire(now)
            previous = self._sessions.pop(replace, None)
            while len(self._sessions) >= self.max_sessions:
                self._sessions.popitem(last=False)   # least recently used
            self._sessions[session_id] = _Session(
                state=ConversationState(), created=now, last_used=now,
                portal_owner=previous.portal_owner if previous else object(),
            )
        log.info("session created")
        return session_id

    def portal_action(self, session_id: str, action: str) -> str:
        session = self._get(session_id, touch=action != "status")
        adapter = self.search_adapter
        if isinstance(adapter, PortalSearch) and adapter.portal is not None:
            return adapter.portal.control(session.portal_owner, action)
        return "disconnected"

    def close(self) -> None:
        adapter = self.search_adapter
        if isinstance(adapter, PortalSearch) and adapter.portal is not None:
            adapter.portal.close()

    def _expire(self, now: float) -> None:
        stale = [sid for sid, s in self._sessions.items()
                 if now - s.last_used > self.session_ttl]
        for sid in stale:
            del self._sessions[sid]

    def _get(self, session_id: str, *, touch: bool = True) -> _Session:
        now = self._clock()
        with self._store_lock:
            self._expire(now)
            session = self._sessions.get(session_id)
            if session is None:
                raise SessionNotFound()
            if touch:
                session.last_used = now
                self._sessions.move_to_end(session_id)
            return session

    def session_state(self, session_id: str) -> ConversationState:
        return dataclasses.replace(self._get(session_id).state)

    def turn_count(self, session_id: str) -> int:
        return self._get(session_id).turns

    @contextmanager
    def hold_session_for_test(self, session_id: str) -> Iterator[None]:
        """Hold a session's turn lock (used to test turn serialization)."""
        session = self._get(session_id)
        with session.lock:
            yield

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        snapshot = self.registry.snapshot
        offline = self.extractor.mode == "offline"
        return {
            "model": {
                "mode": self.extractor.mode,
                "synthesis": self.answer_engine.model if self.answer_engine else None,
                "label": self.extractor.label,
                "model": self.extractor.model,
                "sends_text_to_provider": not offline,
            },
            "search": search_status(self.search_mode),
            "portal_check": self.portal_check.public_status() if self.portal_check else None,
            "directory": {
                "observed": snapshot.observed if snapshot else None,
                "source": snapshot.source if snapshot else None,
                "product_count": len(self.registry.product_names()),
                "products": list(self.registry.product_names()),
            },
            "limits": {"max_message_chars": self.max_message_chars,
                       "max_turns": self.max_turns},
            "examples": scripted_examples(self.vocabulary.topic_ids(),
                                           live_search=self.search_mode is SearchMode.LIVE) if offline else [],
        }

    # ------------------------------------------------------------------
    # Turns
    # ------------------------------------------------------------------

    def handle_turn(self, session_id: str, message: str) -> dict[str, Any]:
        if not isinstance(message, str) or not message.strip():
            raise MessageRejected("empty")
        if len(message) > self.max_message_chars:
            raise MessageRejected("too_long")

        session = self._get(session_id)
        if not session.lock.acquire(blocking=False):
            raise SessionBusy()
        try:
            if session.turns >= self.max_turns:
                raise TurnLimitReached()
            context = self._context(session)
            started = time.perf_counter()
            try:
                result = self.extractor.extract(message.strip(), context)
            except ExtractionError as error:
                log.warning("turn failed kind=%s mode=%s", error.kind, self.extractor.mode)
                raise
            latency_ms = round((time.perf_counter() - started) * 1000)
            example = public_example_product(message)
            view = self._apply(session, result, example, message.strip())
            # A first lookup can include several minutes of interactive sign-in.
            if self.search_mode is SearchMode.LIVE:
                with self._store_lock:
                    session.last_used = self._clock()
            view["meta"] = {
                "mode": self.extractor.mode,
                "model": result.model,
                "latency_ms": latency_ms,
                "usage": result.usage,
            }
            usage = result.usage or {}
            log.info(
                "turn completed action=%s mode=%s latency_ms=%d input_tokens=%s output_tokens=%s",
                view["action"], self.extractor.mode, latency_ms,
                usage.get("input_tokens"), usage.get("output_tokens"),
            )
            return view
        finally:
            session.lock.release()

    def _context(self, session: _Session) -> ExtractionContext:
        state = session.state
        selected = (state.canonical_name
                    if state.product_id is not None and not state.product_clarification_pending
                    else None)
        return ExtractionContext(
            product_names=self.registry.product_names(),
            last_question=session.last_question,
            confirmed_goal=state.resource_type,
            selected_product=selected or session.external_product,
            topics=self.vocabulary.options(),
            live_search=self.search_mode is SearchMode.LIVE,
        )

    def _apply(self, session: _Session, result: ExtractionResult,
               example_product: str | None, message: str) -> dict[str, Any]:
        """Apply a validated extraction.  Commits session state only at the end."""
        previous = session.state
        state = dataclasses.replace(
            session.state, search_outcome=search_outcome_for(self.search_mode)
        )
        intent = result.intent
        # A specific question can search even if there is no curated topic.
        # A product outside the snapshot may be used only as a search filter.
        terms = result.search_terms or (session.held_terms if session.outstanding == "product" else ())
        external = result.search_product
        if result.product_mention is ProductMention.NONE:
            external = session.external_product
        manual_lookup = (isinstance(self.search_adapter, PortalSearch) and not result.topic_ids
                and not intent.is_lifecycle_question and not state.lifecycle_question_pending
                and result.product_mention is not ProductMention.AMBIGUOUS
                and (result.product_mention is not ProductMention.UNLISTED or external is not None))
        if manual_lookup:
            product = intent.product_name or external or (
                state.canonical_name if not state.product_clarification_pending else None)
            followup = (session.outstanding == "manual_detail" and result.answers_question
                        and product == (session.external_product or state.canonical_name))
            if followup:
                terms = session.held_terms
            if product and terms:
                return self._manual_turn(session, result, product, terms, message, followup)
        current = state.resource_type
        proposed = intent.resource_type
        pending = session.pending_resource

        # A confirmed switch starts a new issue.  Do not strip the requested
        # destination based on the previous product's goal.
        if (state.product_id and result.product_mention is ProductMention.LISTED
                and intent.product_name
                and self.registry.resolve_product_id(intent.product_name) != state.product_id):
            pending = None
        elif pending is not None:
            if proposed == pending or (proposed is not None and proposed == current):
                pending = None
            else:
                intent = dataclasses.replace(intent, resource_type=None)
        elif current is not None and proposed is not None and proposed != current:
            pending = proposed
            intent = dataclasses.replace(intent, resource_type=None)

        # A new goal or issue for the same product starts the issue afresh:
        # topics, pending version question, applicability and incident details
        # belong to the old one.  Genuine follow-up answers keep them.
        fresh = self._starts_fresh(session, state, result, intent, current)
        if fresh:
            state = ConversationState(
                product_id=state.product_id, canonical_name=state.canonical_name,
                lifecycle_question_pending=state.lifecycle_question_pending,
                resource_type=state.resource_type, search_outcome=state.search_outcome,
            )

        new_state, response = apply_intent(state, intent, self.registry)
        topics, held = self._next_topics(session, previous, new_state, result, fresh)
        pending_guide = None

        if response.action is ResponseAction.CLARIFY:
            product_question = (new_state.product_id is None
                                or new_state.product_clarification_pending)
            outstanding = "product" if product_question else "version"
            view = present_turn(
                response=response, state=new_state, registry=self.registry,
                search_mode=self.search_mode, product_mention=result.product_mention,
            )
        elif pending is not None and new_state.resource_type is not None:
            outstanding = "resource_change"
            # apply_intent clears lifecycle_question_pending when it returns a
            # lifecycle note, so the note must be presented on this turn.
            view = present_goal_question(
                current=new_state.resource_type, proposed=pending,
                state=new_state, search_mode=self.search_mode,
                lifecycle_note=response.lifecycle_note,
            )
        else:
            pending = None
            outstanding = None
            followup = (not fresh and previous.product_id == new_state.product_id
                        and topics == session.topic_ids and previous.version_pending
                        and result.product_mention in (ProductMention.NONE, ProductMention.LISTED)
                        and (intent.version is not None or intent.version_unavailable))
            retrieval = self._retrieve(new_state, topics, result, response, session.portal_owner,
                                       session.pending_guide if followup else None)
            if retrieval is None:
                view = present_turn(
                    response=response, state=new_state, registry=self.registry,
                    search_mode=self.search_mode, product_mention=result.product_mention,
                    example_product=example_product,
                )
            else:
                if retrieval.decision is not None and retrieval.decision.needs_version:
                    outstanding = "version"
                    entries = retrieval.screening.entries
                    if len(entries) == 1 and entries[0].evidence == "reviewed":
                        pending_guide = entries[0].entry_id
                    new_state = dataclasses.replace(
                        new_state, version_pending=True,
                        version_component=(new_state.version_component
                                           or retrieval.decision.component))
                new_state = dataclasses.replace(new_state, search_outcome=retrieval.outcome)
                url, note = best_resource(new_state.product_id, new_state.resource_type,
                                          self.registry)
                view = present_retrieval(
                    retrieval=retrieval, state=new_state, registry=self.registry,
                    search_mode=self.search_mode, product_mention=result.product_mention,
                    resource_url=url, access_note=note,
                    draft=build_draft(new_state, self.registry),
                )

        # Keep an explicit search-only product when keywords are missing.
        # Repeating the directory question cannot resolve a missing feature.
        if manual_lookup and external and not terms and outstanding == "product":
            outstanding = "feature"
            view["message"] = (f"Which feature or task should I search for in {external}? "
                               "A few technical keywords are enough.")
            view["notices"] = []
            new_state = ConversationState()
            pending = None
            topics = held = ()
        view["outstanding"] = outstanding
        session.topic_ids = topics
        session.external_product = external if outstanding == "feature" else None
        session.held_terms = terms if outstanding == "product" and not result.topic_ids else ()
        session.held_topic_ids = held
        session.pending_guide = pending_guide
        session.pending_manual_url = None
        session.pending_external_issue = None
        session.state = new_state
        session.pending_resource = pending
        session.outstanding = outstanding
        session.last_question = view["message"] if outstanding else None
        session.turns += 1
        return view

    # ------------------------------------------------------------------
    # Retrieval (phase 1b)
    # ------------------------------------------------------------------

    def _manual_turn(self, session: _Session, result: ExtractionResult,
                     name: str, terms: tuple[str, ...], message: str, followup: bool) -> dict[str, Any]:
        pid = self.registry.resolve_product_id(name)
        query = SearchQuery(pid or "search_only", name, ("manual_lookup",), terms)
        found, manuals = self.search_adapter.search_page(query, session.portal_owner)
        # Rank after access, conflict and product checks over the full page.
        manuals = rank_results(manuals, message, terms, relevant_only=False)
        if followup:
            manuals = tuple(sorted(manuals, key=lambda m: m.url != session.pending_manual_url))
        manuals = manuals[:5]
        turn = RetrievalTurn("live", self.search_adapter.label, query, found.outcome,
                             Screening(), None, (" ".join(terms),), manuals=manuals)
        # Build a fresh issue. A name outside the directory never becomes a
        # registry record or authorizes a destination for another product.
        intent = dataclasses.replace(result.intent, product_name=None, is_ambiguous=False)
        # Only a direct reply on the same product can reuse issue facts.
        # Keep search-only identities out of the registry conversation.
        prior = session.state if pid else session.pending_external_issue
        initial = (prior if followup and prior is not None else ConversationState(
            product_id=pid or "search_only", canonical_name=name))
        state, _ = apply_intent(dataclasses.replace(initial, search_outcome=found.outcome),
                                intent, self.registry)
        answer = None
        if self.answer_engine and manuals:
            answer = self.answer_engine.answer(
                message, name, terms, manuals, version=state.version,
                prior_question=session.last_question if followup else None,
                prior_url=session.pending_manual_url if followup else None)
            if followup and answer["outcome"] == "clarify":
                answer.update(outcome="insufficient", points=[])
        draft = build_draft(state, self.registry)
        view = present_retrieval(retrieval=turn, state=state, registry=self.registry,
                                 search_mode=self.search_mode, product_mention=result.product_mention,
                                 resource_url=draft.resource_url, access_note=draft.access_note,
                                 draft=draft, answer=answer)
        asking = answer is not None and answer["outcome"] == "clarify"
        session.state = state if pid else ConversationState()
        session.pending_external_issue = state if asking and not pid else None
        session.pending_manual_url = answer["points"][0]["url"] if asking else None
        session.external_product = None if pid else name
        session.topic_ids = session.held_topic_ids = session.held_terms = ()
        session.last_question = session.outstanding = session.pending_resource = session.pending_guide = None
        if asking:
            session.outstanding = view["outstanding"] = "manual_detail"
            session.held_terms = terms
            session.last_question = view["message"]
        session.turns += 1
        return view

    def _starts_fresh(self, session: _Session, state: ConversationState,
                      result: ExtractionResult, intent, current: ResourceType | None) -> bool:
        """True when this turn establishes a new goal or issue for the same product.

        New goal: a resource request without a problem or topic that differs
        from the current goal, including a confirmed resource change.  (An
        unconfirmed change was removed from the intent above; a declined one
        equals the current goal.)
        New issue: a different topic, a different symptom category, or a first
        problem after a how-to question.
        A product change is handled by the policy; an ambiguous or unlisted
        product mention must not disturb the confirmed issue.
        """
        same_product = (
            state.product_id is not None and not state.product_clarification_pending
            and not intent.is_ambiguous
            and result.product_mention in (ProductMention.NONE, ProductMention.LISTED)
            and (intent.product_name is None
                 or self.registry.resolve_product_id(intent.product_name) == state.product_id))
        if not same_product:
            return False
        new_goal = (intent.resource_type is not None and intent.resource_type != current
                    and not intent.has_symptom and not result.topic_ids)
        new_topic = bool(result.topic_ids and session.topic_ids
                         and set(result.topic_ids) != set(session.topic_ids))
        new_symptom = (intent.symptom_category is not None and state.symptom_category is not None
                       and intent.symptom_category != state.symptom_category)
        problem_after_how_to = (intent.has_symptom and not state.has_symptom
                                and bool(session.topic_ids))
        return new_goal or new_topic or new_symptom or problem_after_how_to

    @staticmethod
    def _next_topics(session: _Session, old: ConversationState, new: ConversationState,
                     result: ExtractionResult, fresh: bool) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """The topic ids for the current issue, and any held for a pending product.

        A new topic replaces the old one.  A product change, a switch of
        component or a fresh goal or issue drops the old topic, so stale
        evidence cannot be selected.  A version answer keeps it.
        """
        if new.product_clarification_pending:
            return session.topic_ids, result.topic_ids or session.held_topic_ids
        if old.product_id is not None and new.product_id != old.product_id:
            base = session.held_topic_ids
        elif fresh:
            base = ()
        elif old.version_component is not None and new.version_component != old.version_component:
            base = ()
        else:
            base = session.topic_ids
        return result.topic_ids or base, ()

    def _retrieve(self, state: ConversationState, topics: tuple[str, ...],
                  result: ExtractionResult, response, owner: object,
                  prior_guide: str | None = None) -> RetrievalTurn | None:
        adapter = self.search_adapter
        if (adapter is None or response.action is ResponseAction.CLARIFY
                or response.lifecycle_note is not None
                or state.product_id is None or state.product_clarification_pending):
            return None
        labels = {t.topic_id: t.label for t in self.vocabulary.topics_for(state.product_id)}
        query = self.vocabulary.build_query(state.product_id, topics) if topics else None
        if query is None:
            # A24: a topic outside this product's vocabulary, or a problem with
            # no approved topic.  Nothing is searched.
            if result.topic_ids or (state.has_symptom and self.search_mode in
                                    (SearchMode.SYNTHETIC, SearchMode.LIVE)):
                return RetrievalTurn(adapter.mode, adapter.label, None,
                                     SearchOutcome.NOT_ATTEMPTED, Screening(), None, ())
            return None
        if prior_guide:
            for entry in self.guidance.entries():
                if (entry.entry_id == prior_guide and entry.evidence == "reviewed"
                        and entry.product_id == query.product_id
                        and query.topic_ids == (entry.topic_id,)):
                    return RetrievalTurn(adapter.mode, adapter.label, query, SearchOutcome.RESULTS,
                                         Screening((entry,)), decide((entry,), query, state),
                                         (labels[entry.topic_id],), followup=True)
        manuals = ()
        try:
            if isinstance(adapter, PortalSearch):
                found, manuals = adapter.search_page(query, owner)
            else:
                found = adapter.search(query)
        except Exception:   # an adapter must not raise; treat it as unavailable
            log.warning("search failed kind=adapter_error mode=%s", adapter.mode)
            found = SearchResult.failed(query, SearchOutcome.UNAVAILABLE)
        if not isinstance(found, SearchResult) or found.query != query:
            found = SearchResult.failed(query, SearchOutcome.INVALID)
        screening = screen(found, query, self.guidance)
        if manuals and not screening.entries:
            # Link-only matches have no reviewed procedural content to screen.
            screening = Screening()
        outcome = found.outcome
        if outcome is SearchOutcome.RESULTS and not screening.entries and not manuals:
            outcome = SearchOutcome.NO_MATCHES
        decision = decide(screening.entries, query, state) if screening.entries else None
        log.info("search completed outcome=%s mode=%s set_aside=%d",
                 outcome.value, adapter.mode, screening.set_aside)
        return RetrievalTurn(adapter.mode, adapter.label, query, outcome, screening, decision,
                             tuple(labels[i] for i in query.topic_ids), manuals=manuals)
