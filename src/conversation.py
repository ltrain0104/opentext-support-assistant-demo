"""
Conversation policy: decide whether to clarify, return a verified resource
or prepare an editable support handoff.

The extraction layer (model) supplies structured intent.  All policy
decisions — product resolution, when to clarify, URL selection, handoff
construction — are made in application code.

The model cannot set the search outcome or the evidence sensitivity flag.
The search adapter sets SearchOutcome on ConversationState independently
of apply_intent.

Security note: ParsedIntent fields are untrusted.  apply_intent validates
version, component, error_code and affected_users before storing them.
Symptom text is never copied verbatim; only the validated SymptomCategory
reaches the draft.  Component labels are matched against an allowlist of
known values.  Version must match a bounded numeric format.  Impact is
stored only as a validated integer count of affected users, never as
free-form text.
"""

import dataclasses
import re
from dataclasses import dataclass
from enum import StrEnum

from src.registry import RegistryError, ResourceRegistry
from src.resource_types import ResourceType


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class SearchOutcome(StrEnum):
    """Outcome of one knowledge search.  Shared by the policy and src/retrieval.

    EMPTY (no rows at all) and NO_MATCHES (rows, none valid for the confirmed
    product and topic) are distinct.  INVALID is a response that failed
    validation; the policy treats it like UNAVAILABLE with its own note.
    TIMEOUT (phase 1b) is a search that did not answer in time; it is handled
    like UNAVAILABLE but worded separately.
    """
    NOT_ATTEMPTED = "not_attempted"
    DENIED = "denied"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    INVALID = "invalid"
    EMPTY = "empty"
    NO_MATCHES = "no_matches"
    RESULTS = "results"


class ResponseAction(StrEnum):
    CLARIFY = "clarify"
    RETURN_RESOURCE = "return_resource"
    PREPARE_HANDOFF = "prepare_handoff"


class SymptomCategory(StrEnum):
    """Application-controlled symptom labels.

    The extraction layer maps customer text to one of these values.
    The label (never the raw customer text) is what appears in the draft.
    """
    CANNOT_OPEN_FILES = "cannot_open_files"
    LOGIN_ISSUE = "login_issue"
    UPGRADE_ISSUE = "upgrade_issue"
    PERFORMANCE = "performance"
    OTHER = "other"


_SYMPTOM_DESCRIPTIONS: dict[SymptomCategory, str] = {
    SymptomCategory.CANNOT_OPEN_FILES: "Cannot open files",
    SymptomCategory.LOGIN_ISSUE: "Login issue",
    SymptomCategory.UPGRADE_ISSUE: "Issue after upgrade",
    SymptomCategory.PERFORMANCE: "Performance issue",
    SymptomCategory.OTHER: "Issue reported",
}


# ---------------------------------------------------------------------------
# Data contracts
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ParsedIntent:
    """Structured representation of one customer turn.

    Supplied by the extraction layer or directly by tests.
    The policy never reads free-form customer text.
    """
    product_name: str | None = None
    is_ambiguous: bool = False         # extraction layer signals uncertain match
    resource_type: ResourceType | None = None
    version: str | None = None
    version_unavailable: bool = False  # customer explicitly cannot supply version
    component: str | None = None       # e.g. "Mobile client", "server"
    has_symptom: bool = False
    symptom_category: SymptomCategory | None = None
    error_code: str | None = None
    affected_users: int | None = None  # validated integer count only; no free text
    sign_in_working: bool | None = None
    is_lifecycle_question: bool = False


@dataclass
class ConversationState:
    """Per-conversation state.  apply_intent returns a new instance each turn.

    search_outcome and evidence_version_sensitive are set by the search
    adapter or test harness, not by apply_intent.  The model cannot set
    either field.
    """
    product_id: str | None = None
    canonical_name: str | None = None
    product_clarification_pending: bool = False
    lifecycle_question_pending: bool = False  # preserved through clarification turns
    resource_type: ResourceType | None = None
    version: str | None = None
    version_unavailable: bool = False
    version_pending: bool = False       # True after first version question
    version_component: str | None = None
    has_symptom: bool = False
    symptom_category: SymptomCategory | None = None
    sign_in_working: bool | None = None
    error_code: str | None = None
    affected_users: int | None = None   # validated count of affected users
    search_outcome: SearchOutcome = SearchOutcome.NOT_ATTEMPTED
    evidence_version_sensitive: bool = False   # synthetic signal for offline tests


@dataclass(frozen=True)
class HandoffDraft:
    """Allowlisted, validated fields for an editable support handoff.

    Only confirmed registry values and validated structured fields appear.
    Symptom text is never copied verbatim — only the application-controlled
    description derived from SymptomCategory.  No ticket is submitted.
    """
    product_id: str
    canonical_name: str
    resource_url: str | None
    access_note: str | None
    version: str | None
    version_unavailable: bool
    has_symptom: bool
    symptom_description: str | None   # from SymptomCategory, never raw customer text
    error_code: str | None            # validated: alphanumeric + hyphen/underscore ≤20
    affected_users: int | None        # validated integer count only
    sign_in_working: bool | None
    search_note: str | None
    version_component: str | None = None


@dataclass(frozen=True)
class PolicyResponse:
    """What the policy decided for this turn."""
    action: ResponseAction
    clarification_question: str | None = None
    resource_url: str | None = None
    access_note: str | None = None
    search_note: str | None = None
    handoff_draft: HandoffDraft | None = None
    lifecycle_note: str | None = None


# ---------------------------------------------------------------------------
# Field validation
# ---------------------------------------------------------------------------

# \Z anchors to the true end of the string; $ matches before a trailing \n.
_ERROR_CODE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_\-]{0,19}\Z')

# Version: must start with a digit; only digits, dots and hyphens.
# Rejects auth tokens (no leading digit), URLs (colon after scheme),
# and free-text strings with spaces or letters not part of a version number.
_VERSION_RE = re.compile(r'^\d[\d.\-]{0,19}\Z')

# Component allowlist: positive validation against recognised labels.
# Matching is case-insensitive and whitespace-normalised; the canonical
# form is returned so that downstream output is application-controlled.
_KNOWN_COMPONENTS: frozenset[str] = frozenset({
    "Mobile client",
    "server",
    "web client",
    "desktop client",
    "client",
})
_KNOWN_COMPONENTS_LOWER: dict[str, str] = {c.lower(): c for c in _KNOWN_COMPONENTS}

# Affected users: positive integer in a reasonable range.
_MAX_AFFECTED_USERS = 9999


def _safe_error_code(code: str | None) -> str | None:
    if code is None:
        return None
    return code if _ERROR_CODE_RE.match(code) else None


def _safe_version(version: str | None) -> str | None:
    if version is None:
        return None
    return version if _VERSION_RE.match(version) else None


def _safe_component(component: str | None) -> str | None:
    """Return the canonical component label if recognised, else None."""
    if component is None:
        return None
    normalised = " ".join(component.lower().split())
    return _KNOWN_COMPONENTS_LOWER.get(normalised)


def _safe_affected_users(count: int | None) -> int | None:
    if count is None:
        return None
    # bool is an int subclass, but a yes/no answer is not a headcount.
    if type(count) is int and 1 <= count <= _MAX_AFFECTED_USERS:
        return count
    return None


# ---------------------------------------------------------------------------
# Internal resource helpers
# ---------------------------------------------------------------------------

def _try_get_resource(
    product_id: str,
    resource_type: ResourceType | None,
    registry: ResourceRegistry,
) -> tuple[str | None, str | None]:
    if resource_type is None:
        return None, None
    try:
        entry = registry.resolve_url(product_id, resource_type)
        return entry.url, entry.access_note
    except RegistryError:
        return None, None


def best_resource(
    product_id: str,
    preferred_type: ResourceType | None,
    registry: ResourceRegistry,
) -> tuple[str | None, str | None]:
    """Public entry point for the service's retrieval turns (phase 1b)."""
    return _best_resource(product_id, preferred_type, registry)


def _best_resource(
    product_id: str,
    preferred_type: ResourceType | None,
    registry: ResourceRegistry,
) -> tuple[str | None, str | None]:
    """Return the best available resource URL for a product.

    Priority: explicit resource_type → documentation → support_portal.
    """
    url, note = _try_get_resource(product_id, preferred_type, registry)
    if url is not None:
        return url, note
    url, note = _try_get_resource(product_id, ResourceType.DOCUMENTATION, registry)
    if url is not None:
        return url, note
    return _try_get_resource(product_id, ResourceType.SUPPORT_PORTAL, registry)


# ---------------------------------------------------------------------------
# Search note
# ---------------------------------------------------------------------------

def _search_note(outcome: SearchOutcome) -> str | None:
    if outcome == SearchOutcome.DENIED:
        return (
            "Search could not be completed: access was denied. "
            "The verified product resource is provided below."
        )
    if outcome == SearchOutcome.UNAVAILABLE:
        return (
            "Search is currently unavailable. "
            "The verified product resource is provided below."
        )
    if outcome == SearchOutcome.TIMEOUT:
        return (
            "Search did not respond in time. "
            "The verified product resource is provided below."
        )
    if outcome == SearchOutcome.INVALID:
        return (
            "Search returned a response that could not be verified. "
            "The verified product resource is provided below."
        )
    if outcome == SearchOutcome.EMPTY:
        return "Search returned no results for this question."
    if outcome == SearchOutcome.NO_MATCHES:
        return "Search returned no matching articles for this product."
    return None


# ---------------------------------------------------------------------------
# Version question
# ---------------------------------------------------------------------------

def _version_question(state: ConversationState) -> str:
    # state.version_component was validated by _safe_component before storage.
    if state.version_component:
        component = _safe_component(state.version_component)
        label = component if component is not None else "the product"
        return f"Which version of {label} is installed?"
    return "Which version of the product are you using?"


def _should_ask_version(state: ConversationState) -> bool:
    """True only on the first turn that warrants a version question.

    Requires search_outcome == RESULTS so that stale evidence_version_sensitive
    flags left over from a denied/unavailable/no-matches search do not trigger
    a redundant question.
    """
    return (
        state.product_id is not None
        and not state.product_clarification_pending
        and not state.lifecycle_question_pending
        and state.has_symptom
        and state.evidence_version_sensitive
        and state.search_outcome == SearchOutcome.RESULTS
        and state.version is None
        and not state.version_unavailable
        and not state.version_pending
    )


# ---------------------------------------------------------------------------
# Draft builder
# ---------------------------------------------------------------------------

def _symptom_description(
    has_symptom: bool,
    category: SymptomCategory | None,
) -> str | None:
    if not has_symptom:
        return None
    return _SYMPTOM_DESCRIPTIONS.get(category, "Issue reported — please describe")


def build_draft(state: ConversationState, registry: ResourceRegistry) -> HandoffDraft:
    """Public entry point for the service's retrieval turns (phase 1b)."""
    return _build_draft(state, registry)


def _build_draft(state: ConversationState, registry: ResourceRegistry) -> HandoffDraft:
    url, note = _best_resource(state.product_id, state.resource_type, registry)
    # Re-validate at draft-build time: state may have been constructed
    # directly in tests with unsafe field values.
    safe_version = _safe_version(state.version)
    return HandoffDraft(
        product_id=state.product_id,
        canonical_name=state.canonical_name or state.product_id,
        resource_url=url,
        access_note=note,
        version=safe_version,
        version_component=_safe_component(state.version_component),
        # Draft must never show both a known version and version_unavailable=True.
        version_unavailable=state.version_unavailable if safe_version is None else False,
        has_symptom=state.has_symptom,
        symptom_description=_symptom_description(state.has_symptom, state.symptom_category),
        error_code=_safe_error_code(state.error_code),
        affected_users=_safe_affected_users(state.affected_users),
        sign_in_working=state.sign_in_working,
        search_note=_search_note(state.search_outcome),
    )


# ---------------------------------------------------------------------------
# State update
# ---------------------------------------------------------------------------

def _update_state(
    state: ConversationState,
    intent: ParsedIntent,
    registry: ResourceRegistry,
) -> ConversationState:
    """Apply intent facts to state.  Returns a new ConversationState.

    Product handling:
    - Ambiguous signal (is_ambiguous=True, with or without product_name) while a
      product is confirmed: set product_clarification_pending and preserve all
      existing state without applying other facts from this turn.
    - Ambiguous signal before first identification (null or tentative name):
      leave the product unresolved and apply this turn's validated facts.
    - Unregistered name while a product is already confirmed: same isolation.
    - Unambiguous name that resolves to a different product: clears all
      issue-specific state (product change), then applies new-turn facts.
    - Unambiguous name that resolves while product_id was None (first
      identification): preserves accumulated facts from prior turns.
    - No product mention, no ambiguity: ordinary follow-up; apply other facts.
    - If product_clarification_pending is already True and not resolved this
      turn: preserve state without applying new facts.

    Lifecycle:
    - is_lifecycle_question is accumulated into lifecycle_question_pending so
      the goal survives product clarification turns.

    Component:
    - A change of component invalidates the version AND the evidence bound to
      the old component (evidence_version_sensitive, version_pending).
    """
    new_lc_pending = state.lifecycle_question_pending or intent.is_lifecycle_question

    # Before first identification, remember what the customer requested.
    # An ambiguous switch must leave an already confirmed issue untouched.
    if state.product_id is None and isinstance(intent.resource_type, ResourceType):
        state = dataclasses.replace(state, resource_type=intent.resource_type)
    if intent.is_ambiguous and intent.product_name is None and state.product_id is not None:
        return dataclasses.replace(
            state,
            product_clarification_pending=True,
            lifecycle_question_pending=new_lc_pending,
        )

    # --- Product resolution ---
    new_product_clarification_pending = state.product_clarification_pending

    if intent.product_name is not None:
        if intent.is_ambiguous:
            # Cannot resolve regardless of whether name would match.
            if state.product_id is not None:
                # A confirmed issue exists: isolate it from this turn's facts.
                return dataclasses.replace(
                    state,
                    product_clarification_pending=True,
                    lifecycle_question_pending=new_lc_pending,
                )
            # Before first identification there is no other issue to
            # contaminate.  A tentative name, like a null product, leaves the
            # product unresolved but keeps this turn's validated facts.
        else:
            resolved = registry.resolve_product_id(intent.product_name)
            if resolved is not None:
                new_product_clarification_pending = False
                if resolved != state.product_id:
                    resolved_name = registry.get_canonical_name(resolved) or resolved
                    if state.product_id is not None:
                        # Product change: start fresh for the new product.
                        state = ConversationState(
                            product_id=resolved,
                            canonical_name=resolved_name,
                            lifecycle_question_pending=new_lc_pending,
                        )
                        # new_lc_pending is now part of state; don't double-apply.
                        new_lc_pending = state.lifecycle_question_pending
                    else:
                        # First identification: preserve accumulated facts.
                        state = dataclasses.replace(
                            state,
                            product_id=resolved,
                            canonical_name=resolved_name,
                            product_clarification_pending=False,
                        )
                else:
                    # Same product confirmed again (e.g. resolving pending state).
                    state = dataclasses.replace(state, product_clarification_pending=False)
            else:
                # Unregistered name: isolate if a product was already confirmed.
                if state.product_id is not None:
                    return dataclasses.replace(
                        state,
                        product_clarification_pending=True,
                        lifecycle_question_pending=new_lc_pending,
                    )
                # product_id is None: stay unresolved, don't set pending.

    # If clarification is still pending for a confirmed product (either already
    # was, or nothing resolved it), preserve state without applying other facts.
    if new_product_clarification_pending and state.product_id is not None:
        return dataclasses.replace(
            state,
            product_clarification_pending=True,
            lifecycle_question_pending=new_lc_pending,
        )

    # --- Version and component ---
    new_version = state.version
    new_version_unavailable = state.version_unavailable
    new_version_pending = state.version_pending
    new_version_component = state.version_component
    new_evidence_version_sensitive = state.evidence_version_sensitive

    if intent.component is not None:
        safe_comp = _safe_component(intent.component)
        if safe_comp is not None:
            # Naming the component for the first time clarifies the current
            # issue. Only switching away from a known component invalidates it.
            if state.version_component is not None and safe_comp != state.version_component:
                new_version = None
                new_version_pending = False
                new_version_unavailable = False
                new_evidence_version_sensitive = False
            new_version_component = safe_comp
        # If safe_comp is None (not in allowlist): ignore silently.

    if intent.version_unavailable:
        # Explicit "cannot provide version" supersedes any previously known value.
        new_version_unavailable = True
        new_version_pending = False
        new_version = None  # V2: cannot be both known and unavailable
    elif intent.version is not None:
        safe_ver = _safe_version(intent.version)
        if safe_ver is not None:
            new_version = safe_ver
            new_version_pending = False
            new_version_unavailable = False
        # If safe_ver is None (not a numeric version): ignore silently.

    # --- Other facts (accumulate; never overwrite a known value with None) ---
    new_has_symptom = state.has_symptom or intent.has_symptom
    new_symptom_category = (
        intent.symptom_category if intent.symptom_category is not None
        else state.symptom_category
    )
    new_sign_in = (
        intent.sign_in_working if intent.sign_in_working is not None
        else state.sign_in_working
    )

    # Validate incoming error_code; keep the old safe value if the new one is unsafe.
    if intent.error_code is not None:
        validated_error = _safe_error_code(intent.error_code)
        new_error = validated_error if validated_error is not None else state.error_code
    else:
        new_error = state.error_code

    # Validate incoming affected_users; keep the old value if the new one is invalid.
    if intent.affected_users is not None:
        validated_users = _safe_affected_users(intent.affected_users)
        new_affected_users = validated_users if validated_users is not None else state.affected_users
    else:
        new_affected_users = state.affected_users

    return ConversationState(
        product_id=state.product_id,
        canonical_name=state.canonical_name or state.product_id,
        product_clarification_pending=False,
        lifecycle_question_pending=new_lc_pending,
        resource_type=intent.resource_type or state.resource_type,
        version=new_version,
        version_unavailable=new_version_unavailable,
        version_pending=new_version_pending,
        version_component=new_version_component,
        has_symptom=new_has_symptom,
        symptom_category=new_symptom_category,
        sign_in_working=new_sign_in,
        error_code=new_error,
        affected_users=new_affected_users,
        search_outcome=state.search_outcome,
        evidence_version_sensitive=new_evidence_version_sensitive,
    )


# ---------------------------------------------------------------------------
# Response decision
# ---------------------------------------------------------------------------

_LIFECYCLE_NOTE = (
    "Support status cannot be confirmed from the product directory alone. "
    "Please contact support for lifecycle information."
)


def _decide_response(
    state: ConversationState,
    will_ask_version: bool,
    is_lifecycle_question: bool,
    registry: ResourceRegistry,
) -> PolicyResponse:
    # No product confirmed, or a pending clarification about which product.
    if state.product_id is None or state.product_clarification_pending:
        return PolicyResponse(
            action=ResponseAction.CLARIFY,
            clarification_question="Which product are you using?",
        )

    # Lifecycle question: return resource alongside an explicit no-entitlement note.
    if is_lifecycle_question:
        url, note = _best_resource(state.product_id, state.resource_type, registry)
        return PolicyResponse(
            action=ResponseAction.RETURN_RESOURCE,
            resource_url=url,
            access_note=note,
            lifecycle_note=_LIFECYCLE_NOTE,
        )

    # Version question (computed before version_pending was set this turn).
    if will_ask_version:
        return PolicyResponse(
            action=ResponseAction.CLARIFY,
            clarification_question=_version_question(state),
        )

    resource_url, access_note = _try_get_resource(
        state.product_id, state.resource_type, registry
    )
    search_note = _search_note(state.search_outcome)

    # Simple resource lookup: no symptom.
    if not state.has_symptom:
        url = resource_url
        note = access_note
        if url is None and state.resource_type is not None:
            # The directory lists no such resource for this product.  Another
            # resource type would not satisfy the request (A05), so offer a
            # handoff instead of a substitute link.
            return PolicyResponse(
                action=ResponseAction.PREPARE_HANDOFF,
                search_note=search_note,
                handoff_draft=_build_draft(state, registry),
            )
        if url is None:
            url, note = _try_get_resource(
                state.product_id, ResourceType.SUPPORT_PORTAL, registry
            )
        return PolicyResponse(
            action=ResponseAction.RETURN_RESOURCE,
            resource_url=url,
            access_note=note,
            search_note=search_note,
        )

    # Troubleshooting: search denied or unavailable — return registry resource.
    if state.search_outcome in (SearchOutcome.DENIED, SearchOutcome.UNAVAILABLE,
                                SearchOutcome.TIMEOUT, SearchOutcome.INVALID):
        url, note = _best_resource(state.product_id, state.resource_type, registry)
        draft = _build_draft(state, registry)
        return PolicyResponse(
            action=ResponseAction.RETURN_RESOURCE,
            resource_url=url,
            access_note=note,
            search_note=search_note,
            handoff_draft=draft,
        )

    # Troubleshooting: issue unresolved — prepare handoff.
    url, note = _best_resource(state.product_id, state.resource_type, registry)
    draft = _build_draft(state, registry)
    return PolicyResponse(
        action=ResponseAction.PREPARE_HANDOFF,
        resource_url=url,
        access_note=note,
        search_note=search_note,
        handoff_draft=draft,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def apply_intent(
    state: ConversationState,
    intent: ParsedIntent,
    registry: ResourceRegistry,
) -> tuple[ConversationState, PolicyResponse]:
    """Apply one customer turn to the conversation state.

    Returns (new_state, response).  The original state is never modified.
    The caller decides whether to advance or discard the returned state.
    """
    new_state = _update_state(state, intent, registry)

    will_ask_version = _should_ask_version(new_state)
    if will_ask_version:
        new_state = dataclasses.replace(new_state, version_pending=True)

    # Lifecycle goal is now read from state (preserved through clarification turns).
    is_lifecycle = new_state.lifecycle_question_pending

    response = _decide_response(new_state, will_ask_version, is_lifecycle, registry)

    # Clear lifecycle_question_pending after the lifecycle response is delivered.
    if response.lifecycle_note is not None:
        new_state = dataclasses.replace(new_state, lifecycle_question_pending=False)

    return new_state, response
