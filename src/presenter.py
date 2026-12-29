"""
Presentation layer: PolicyResponse -> JSON-safe view for the browser.

All wording here is application-authored.  Customer text and model text never
appear in a view.  Every link is re-checked against the registry before it is
presented (output validation, A05), and source pages are kept separate from
support destinations.

The presenter, not the policy, knows whether knowledge base search is
configured.  The policy keeps SearchOutcome.NOT_ATTEMPTED when search is
unconfigured; the presenter explains that for unresolved troubleshooting.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from src.conversation import (
    ConversationState,
    HandoffDraft,
    PolicyResponse,
    ResponseAction,
    SearchOutcome,
)
from src.evidence import Screening
from src.extraction import ProductMention
from src.manuals import Manual
from src.guidance import Decision, GuidanceEntry, Scope, Status
from src.registry import ResourceRegistry
from src.resource_types import ResourceType
from src.retrieval import SearchQuery


class SearchMode(StrEnum):
    """Server-configured search availability.  Synthetic modes are labelled."""
    NOT_CONFIGURED = "not_configured"
    LIVE = "live"
    SYNTHETIC_DENIED = "synthetic_denied"
    SYNTHETIC_UNAVAILABLE = "synthetic_unavailable"
    SYNTHETIC_NO_MATCHES = "synthetic_no_matches"
    SYNTHETIC = "synthetic"     # phase 1b: synthetic adapter over a fixture


_SEARCH_OUTCOMES = {
    SearchMode.LIVE: SearchOutcome.NOT_ATTEMPTED,
    SearchMode.SYNTHETIC: SearchOutcome.NOT_ATTEMPTED,
    SearchMode.NOT_CONFIGURED: SearchOutcome.NOT_ATTEMPTED,
    SearchMode.SYNTHETIC_DENIED: SearchOutcome.DENIED,
    SearchMode.SYNTHETIC_UNAVAILABLE: SearchOutcome.UNAVAILABLE,
    SearchMode.SYNTHETIC_NO_MATCHES: SearchOutcome.NO_MATCHES,
}

_SEARCH_LABELS = {
    SearchMode.LIVE: "Live My OpenText",
    SearchMode.SYNTHETIC: "Synthetic search · offline fixture",
    SearchMode.NOT_CONFIGURED: "Not configured",
    SearchMode.SYNTHETIC_DENIED: "Synthetic · access denied",
    SearchMode.SYNTHETIC_UNAVAILABLE: "Synthetic · unavailable",
    SearchMode.SYNTHETIC_NO_MATCHES: "Synthetic · no matches",
}

NOT_CONFIGURED_NOTE = "Knowledge base search is not configured for this demo."

RESOURCE_LABELS = {
    ResourceType.DOCUMENTATION: "product documentation",
    ResourceType.DOWNLOADS: "Downloads",
    ResourceType.KNOWLEDGE: "Knowledge",
    ResourceType.SUPPORT_PORTAL: "Support Portal",
}

NOT_READ_NOTICE = "The assistant has not opened or read the linked support content."
UNLISTED_NOTICE = (
    "The product you mentioned is not in this demo's directory "
    "snapshot, so no resource can be confirmed for it."
)
WITHHELD_NOTICE = (
    "A link that does not match the registry entry for this product was withheld."
)


def search_outcome_for(mode: SearchMode) -> SearchOutcome:
    return _SEARCH_OUTCOMES[mode]


def search_status(mode: SearchMode) -> dict[str, Any]:
    return {
        "mode": mode.value,
        "label": _SEARCH_LABELS[mode],
        "synthetic": mode not in (SearchMode.NOT_CONFIGURED, SearchMode.LIVE),
    }


def resource_label(resource_type: ResourceType | None) -> str:
    return RESOURCE_LABELS.get(resource_type, "resource")


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

def _verified_resource(
    registry: ResourceRegistry, product_id: str | None, url: str | None,
    access_note: str | None, requested: ResourceType | None,
) -> dict[str, Any] | None:
    """Respect the requested resource type.  Allow a fallback only if unspecified."""
    if product_id is None or url is None:
        return None
    candidates = (requested,) if requested is not None else ResourceType
    for resource_type in candidates:
        if registry.validate_url(product_id, resource_type, url):
            return {
                "url": url,
                "resource_type": resource_type.value,
                "label": resource_label(resource_type).capitalize()
                if resource_type is ResourceType.DOCUMENTATION else resource_label(resource_type),
                "access_note": access_note,
                "general_support": resource_type is ResourceType.SUPPORT_PORTAL,
            }
    return None


def _label_of(resource: dict[str, Any]) -> str:
    return resource_label(ResourceType(resource["resource_type"]))


def _public_example(source: dict[str, Any]) -> dict[str, str] | None:
    """Fixed public citations.  Keep these distinct from selectable support destinations."""
    product = source["product_id"], source["product_name"]
    if product == ("APP0004", "Content Server"):
        return {
            "title": "Retrieve an earlier document version",
            "summary": (
                "In the Content Server REST API, list the document's versions with "
                "GET api/v1/nodes/{id}/versions.  Choose the version number, then request "
                "GET api/v1/nodes/{id}/versions/{version_number}/content.  "
                "The shorter api/v1/nodes/{id}/content path returns the current version."
            ),
            "label": "OpenText Developer · REST API Quick Start Guide, Versions",
            "url": "https://developer.opentext.com/ce/products/content-management/documentation/"
                   "content-server-rest-api-quick-start-guide/6",
            "reviewed": "2026-12-13",
        }
    if product == ("APP0438", "Content Server Mobile"):
        return {
            "title": "Offline access for field teams",
            "summary": (
                "OpenText describes making content available offline in Content Server Mobile "
                "for Content Suite 16.  Check your app and server versions before relying on "
                "this feature in your deployment."
            ),
            "label": "OpenText Blog · Upgrading to OpenText Content Suite 16",
            "url": "https://blogs.opentext.com/upgrading-to-opentext-content-suite-16-the-time-is-now/",
            "reviewed": "2026-12-13",
        }
    return None


def source_view(registry: ResourceRegistry, state: ConversationState) -> dict[str, Any] | None:
    if state.product_id is None or state.product_clarification_pending:
        return None
    snapshot = registry.snapshot
    return {
        "product_id": state.product_id,
        "product_name": state.canonical_name,
        "product_page": registry.get_source_page(state.product_id),
        "directory_url": snapshot.source if snapshot else None,
        "observed": snapshot.observed if snapshot else None,
        "label": "Product directory snapshot",
    }


def _product_list(registry: ResourceRegistry) -> str:
    names = list(registry.product_names())
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _search_line(draft: HandoffDraft, mode: SearchMode) -> str:
    if mode is SearchMode.LIVE:
        return "No live search was run for this request."
    if mode is SearchMode.NOT_CONFIGURED:
        return NOT_CONFIGURED_NOTE
    return f"{draft.search_note} (synthetic scenario)" if draft.search_note else "Not stated."


def handoff_text(
    draft: HandoffDraft, mode: SearchMode, source: dict[str, Any] | None,
    resource: dict[str, Any] | None, *, topic: str | None = None,
    search_line: str | None = None, requested: str | None = None,
) -> str:
    """Editable support summary built only from validated, allowlisted fields."""
    if draft.sign_in_working is None:
        sign_in = "not stated"
    else:
        sign_in = "working" if draft.sign_in_working else "not working"
    if draft.version:
        version = draft.version + (f" ({draft.version_component})" if draft.version_component else "")
    elif draft.version_unavailable:
        version = "customer cannot determine the version"
    else:
        version = "not provided"
    lines = [
        "Support summary (draft)",
        "",
        f"Product: {draft.canonical_name}" + (
            "" if draft.product_id == "search_only" else f" ({draft.product_id})"),
        f"Issue: {draft.symptom_description or 'not stated'}",
        f"Error code: {draft.error_code or 'not provided'}",
        f"Affected users: {draft.affected_users if draft.affected_users is not None else 'not provided'}",
        f"Sign-in: {sign_in}",
        f"Version: {version}",
    ]
    if topic:
        lines.insert(3, f"Topic: {topic}")
    if requested:
        lines.insert(3, f"Requested: {requested}, not listed in the directory snapshot "
                        "for this product")
    if resource is not None:
        access = f" ({resource['access_note']})" if resource["access_note"] else ""
        lines.append(f"Verified resource offered: {resource['url']}{access}")
    lines.append(f"Knowledge base search: {search_line or _search_line(draft, mode)}")
    if source and source.get("product_page"):
        lines.append(
            f"Directory source: {source['product_page']} (observed {source.get('observed')})"
        )
    lines += [
        "",
        "This draft has not been submitted.  Review and edit it before sending it to support.",
    ]
    return "\n".join(lines)


def empty_view() -> dict[str, Any]:
    return {
        "action": None,
        "message": "",
        "resource": None,
        "public_reference": None,
        "retrieval": None,
        "guidance": [],
        "citations": [],
        "manuals": [],
        "source": None,
        "search": None,
        "handoff": None,
        "lifecycle_note": None,
        "notices": [],
        "outstanding": None,
    }


# ---------------------------------------------------------------------------
# Turn views
# ---------------------------------------------------------------------------

def present_turn(
    *,
    response: PolicyResponse,
    state: ConversationState,
    registry: ResourceRegistry,
    search_mode: SearchMode,
    product_mention: ProductMention,
    example_product: str | None = None,
) -> dict[str, Any]:
    view = empty_view()
    view["action"] = response.action.value
    view["search"] = {**search_status(search_mode), "note": None}
    notices: list[str] = view["notices"]

    if product_mention is ProductMention.UNLISTED:
        notices.append(UNLISTED_NOTICE)

    if response.action is ResponseAction.CLARIFY:
        question = response.clarification_question or "Could you tell me more?"
        if state.product_id is None or state.product_clarification_pending:
            question += f" This demo's directory snapshot covers {_product_list(registry)}."
        view["message"] = question
        return view

    resource = _verified_resource(
        registry, state.product_id, response.resource_url, response.access_note, state.resource_type
    )
    if response.resource_url is not None and resource is None:
        notices.append(WITHHELD_NOTICE)
    view["resource"] = resource
    view["source"] = source_view(registry, state)
    view["lifecycle_note"] = response.lifecycle_note
    product = state.canonical_name or state.product_id
    if resource is not None:
        notices.append(NOT_READ_NOTICE)

    if (response.handoff_draft is not None and not state.has_symptom
            and state.resource_type is not None and resource is None):
        label = resource_label(state.resource_type)
        view["handoff"] = {"text": handoff_text(response.handoff_draft, search_mode,
                                                view["source"], None, requested=label)}
        view["message"] = (
            f"This demo's directory snapshot lists no {label} for {product}, so I cannot "
            "give a verified link for it.  You can review and edit the support summary "
            "below.  Nothing has been submitted."
        )
        return view

    if response.handoff_draft is not None:
        note = (NOT_CONFIGURED_NOTE if search_mode is SearchMode.NOT_CONFIGURED
                else response.search_note)
        view["search"]["note"] = note
        view["handoff"] = {
            "text": handoff_text(response.handoff_draft, search_mode, view["source"], resource)
        }
        reason = ("The synthetic search returned no matching articles"
                  if search_mode is SearchMode.SYNTHETIC_NO_MATCHES
                  else "I could not check knowledge base articles for this issue")
        offered = (f"Here is the verified {_label_of(resource)} link for {product}."
                   if resource else f"I could not confirm a verified link for {product}.")
        view["message"] = (
            f"{reason}, so I cannot suggest verified troubleshooting steps.  {offered}  "
            "You can review and edit the support summary below.  Nothing has been submitted."
        )
        return view

    if resource is None:
        view["message"] = f"I could not confirm a verified link for {product}."
    else:
        view["message"] = f"Here is the verified {_label_of(resource)} link for {product}."
        kind = ResourceType(resource["resource_type"])
        if kind is ResourceType.KNOWLEDGE:
            view["message"] = f"Browse the Knowledge section for {product}.  Sign-in may be required."
            if search_mode is SearchMode.NOT_CONFIGURED:
                view["search"]["note"] = NOT_CONFIGURED_NOTE
        elif kind is ResourceType.DOWNLOADS:
            view["message"] = (
                f"Open Downloads for {product} to check which releases your account can access.  "
                "Sign-in may be required."
            )
        elif (kind is ResourceType.DOCUMENTATION and state.resource_type is kind
              and example_product and example_product == state.canonical_name
              and view["source"] and not response.lifecycle_note):
            view["public_reference"] = _public_example(view["source"])
    return view


def present_goal_question(
    *,
    current: ResourceType,
    proposed: ResourceType,
    state: ConversationState,
    search_mode: SearchMode,
    lifecycle_note: str | None = None,
) -> dict[str, Any]:
    """Ask the customer to confirm a change of the requested resource.

    A lifecycle note produced on the same turn is shown here: the policy has
    already marked it delivered, and the answer does not depend on the
    resource the customer chooses.
    """
    view = empty_view()
    view["action"] = "confirm_goal"
    view["search"] = {**search_status(search_mode), "note": None}
    view["lifecycle_note"] = lifecycle_note
    product = f" for {state.canonical_name}" if state.canonical_name else ""
    view["message"] = (
        f"You asked for the {resource_label(current)}{product}.  "
        f"Do you want the {resource_label(proposed)} instead, "
        f"or should I keep the {resource_label(current)}?"
    )
    return view


# ---------------------------------------------------------------------------
# Question-driven retrieval (phase 1b)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RetrievalTurn:
    """One search decision and optional plain-text documentation matches."""
    adapter_mode: str
    adapter_label: str
    query: SearchQuery | None
    outcome: SearchOutcome           # NO_MATCHES when results held nothing usable
    screening: Screening
    decision: Decision | None
    topic_labels: tuple[str, ...]
    followup: bool = False
    manuals: tuple[Manual, ...] = ()

    @property
    def synthetic(self) -> bool:
        return self.adapter_mode != "live"


_NO_STEPS = "so I cannot suggest verified steps."

_FAILURE_LEADS = {
    SearchOutcome.CANCELLED: "You cancelled the search, " + _NO_STEPS,
    SearchOutcome.DENIED: "The knowledge search was denied access, " + _NO_STEPS,
    SearchOutcome.UNAVAILABLE: "The knowledge search is unavailable, " + _NO_STEPS,
    SearchOutcome.TIMEOUT: "The knowledge search did not respond in time, " + _NO_STEPS,
    SearchOutcome.INVALID: ("The knowledge search returned a response that could not be "
                            "verified, " + _NO_STEPS),
    SearchOutcome.EMPTY: "The knowledge search returned no results for this question, " + _NO_STEPS,
}

_FAILURE_NOTES = {
    SearchOutcome.CANCELLED: "Search cancelled before sending the query.",
    SearchOutcome.DENIED: "The search was denied access.",
    SearchOutcome.UNAVAILABLE: "The search service was unavailable.",
    SearchOutcome.TIMEOUT: "The search did not respond in time.",
    SearchOutcome.INVALID: "The search response could not be verified.",
    SearchOutcome.EMPTY: "The search returned no results.",
}

_WITHHELD = {
    Status.CONFLICT: ("The guidance found for this question disagrees and neither source "
                      "supersedes the other, so I have withheld its steps."),
    Status.VERSION_UNKNOWN: ("The guidance found depends on the version, which is not known, "
                             "so I have withheld its steps."),
    Status.NO_EVIDENCE: "No reviewed guidance was found for this topic.",
}

UNESTABLISHED_NOTE = ("Steps withheld: the versions this source applies to have not been "
                      "verified.")


def _citation(entry: GuidanceEntry) -> dict[str, Any]:
    """A cited source whose steps are withheld.  Title and link only."""
    return {
        "id": entry.entry_id,
        "title": entry.title,
        "url": entry.url,
        "label": f"{entry.source} · {entry.title}",
        "evidence": entry.evidence,
        "reviewed": entry.reviewed,
        "note": _applicability(entry) if entry.scope is Scope.VERSIONS else UNESTABLISHED_NOTE,
        "version_scoped": entry.scope is Scope.VERSIONS,
    }


def _applicability(entry: GuidanceEntry) -> str:
    if entry.scope is Scope.NOT_RECORDED:
        return ("The versions this guide covers have not been reviewed.  "
                "Check that it matches your installation.")
    if entry.scope is Scope.VERSION_INDEPENDENT:
        return f"Recorded as version-independent.  Basis: {entry.basis}"
    target = entry.component or ("StarTeam" if entry.product_id == "starteam" else "this product")
    return f"Reviewed for {target} versions {' and '.join(entry.versions)}."


def _guidance_card(entry: GuidanceEntry) -> dict[str, Any]:
    return {
        "id": entry.entry_id,
        "title": entry.title,
        "steps": list(entry.steps),
        "notes": list(entry.notes),
        "evidence": entry.evidence,
        "applicability": _applicability(entry),
        "citation": {"url": entry.url, "label": f"{entry.source} · {entry.title}",
                     "reviewed": entry.reviewed},
    }


def _retrieval_note(turn: RetrievalTurn, product: str) -> str | None:
    if turn.query is None:
        return f"No search was run: this question is outside the reviewed topics for {product}."
    if turn.outcome in _FAILURE_NOTES:
        return _FAILURE_NOTES[turn.outcome]
    parts = []
    if turn.outcome is SearchOutcome.NO_MATCHES:
        parts.append(f"The search returned no usable results for {product} and this topic.")
    if turn.screening.set_aside:
        count = turn.screening.set_aside
        parts.append(f"{count} result{'s' if count != 1 else ''} set aside: another product, "
                     "restricted access, an unreviewed destination or a mismatched type or source.")
    return "  ".join(parts) or None


def _not_applicable(state: ConversationState) -> str:
    target = " ".join(v for v in (state.version_component, state.version) if v)
    return (f"The guidance found does not cover {target or 'your version'}, "
            "so I have withheld its steps.")


def present_retrieval(
    *,
    retrieval: RetrievalTurn,
    state: ConversationState,
    registry: ResourceRegistry,
    search_mode: SearchMode,
    product_mention: ProductMention,
    resource_url: str | None,
    access_note: str | None,
    draft: HandoffDraft,
    answer: dict | None = None,
) -> dict[str, Any]:
    """Answer, ask for the version, or withhold steps and offer a handoff."""
    view = empty_view()
    product = state.canonical_name or state.product_id
    note = _retrieval_note(retrieval, product)
    view["search"] = {**search_status(search_mode), "note": note}
    view["retrieval"] = None if retrieval.followup else {
        "synthetic": retrieval.synthetic,
        "label": retrieval.adapter_label,
        "query": retrieval.query.text if retrieval.query else None,
        "topics": list(retrieval.topic_labels),
        "outcome": retrieval.outcome.value,
        "set_aside": retrieval.screening.set_aside,
        "note": note,
    }
    view["manuals"] = [{"title": m.title, "url": m.url, "excerpt": m.excerpt}
                       for m in retrieval.manuals]
    decision = retrieval.decision
    if decision and not decision.answers:
        view["citations"] = [_citation(e) for t in decision.topics for e in t.entries
                             if e.evidence == "reviewed" and e.scope is Scope.VERSIONS]
    if decision is not None and decision.needs_version:
        view["action"] = "clarify"
        if decision.ask_for_handoff_version:
            view["citations"] = [_citation(e) for e in decision.unestablished]
            view["message"] = (
                f"Which version of {product} are you running? I found the guide below, "
                "but the versions it covers have not been verified. I can include your "
                "version in a draft for support to check. If you're unsure, say so."
            )
            return view
        target = decision.component or product
        view["message"] = (f"Which version of {target} are you running? "
                           "I'll check whether the instructions match your release.")
        return view

    resource = _verified_resource(registry, state.product_id, resource_url, access_note,
                                  state.resource_type)
    view["resource"] = resource
    view["source"] = None if state.product_id == "search_only" else source_view(registry, state)
    if resource is not None:
        view["notices"].append(NOT_READ_NOTICE)
    offered = (f"Here is the verified {_label_of(resource)} link for {product}."
               if resource else f"I could not confirm a verified link for {product}.")
    topic = ", ".join(retrieval.topic_labels) or None
    terms = f"  Search terms: {retrieval.query.text}." if retrieval.query else ""
    kind = "synthetic search" if retrieval.synthetic else "live search"
    answers = decision.answers if decision is not None else ()
    cited = decision.unestablished if decision is not None else ()
    view["citations"].extend(_citation(e) for e in cited)
    summary = note or ("Applicable guidance found." if answers
                       else "Guidance found; steps withheld.")
    if retrieval.manuals and not answers:
        summary = "Documentation matches found. Please verify the procedure."
    search_line = f"{summary}{terms}  ({kind})"
    handoff = {"text": handoff_text(draft, search_mode, view["source"], resource,
                                    topic=topic, search_line=search_line)}
    closing = "You can review and edit the support summary below.  Nothing has been submitted."

    if answer is not None:
        view["synthesis"] = answer
        status = answer["outcome"]
        if status in ("answer", "clarify"):
            view["action"] = status
            view["message"] = (answer["points"][0]["text"] if status == "clarify"
                               else f"Here’s what the public {product} documentation says.")
            if status == "answer" and state.has_symptom:
                view["handoff"] = handoff
        else:
            reason = {
                "conflict": "The manuals disagree. I can’t recommend a procedure.",
                "insufficient": "The public manuals don’t fully answer the question.",
                "invalid": "The proposed answer didn’t pass the source and safety checks.",
                "truncated": "The generated answer was cut off before I could verify it.",
                "refused": "The model declined to generate an answer.",
                "unavailable": ("The answer service didn’t respond." if answer["attempted"]
                                else "I couldn’t read a relevant public manual."),
            }[status]
            view["action"] = "prepare_handoff"
            view["message"] = f"{reason} The manual links are below. {closing}"
            view["handoff"] = handoff
        view["notices"] = []
        return view

    if answers:
        view["action"] = "answer"
        view["guidance"] = [_guidance_card(e) for e in answers]
        synthetic_only = all(e.evidence == "synthetic" for e in answers)
        what = "synthetic test steps" if synthetic_only else "reviewed steps"
        message = (f"Here are the {what} for {topic.lower() if topic else 'this question'} "
                   f"in {product}, with their source.  Check the cited source before you "
                   "rely on them.")
        if (not synthetic_only and state.version and state.product_id == "starteam"
                and answers[0].topic_id == "folder_comparison"):
            message = (f"In StarTeam {state.version}, use the standalone File Compare/Merge "
                       "tool to see the differences before you merge.")
        unresolved = [t for t in decision.topics if t.status is not Status.ANSWER]
        if unresolved:
            message += "  Some of your question is not covered by reviewed guidance."
        if state.has_symptom or unresolved:
            message += ("  If the steps do not help, review and edit the support summary "
                        "below.  Nothing has been submitted.")
            view["handoff"] = handoff
        view["message"] = message
        return view

    if retrieval.manuals and decision is None:
        view["action"] = "return_resource"
        count = len(retrieval.manuals)
        noun = "manual" if count == 1 else "manuals"
        view["message"] = (f"I found {count} {product} {noun} in My OpenText. "
                           "Check the linked documentation for instructions specific to your release.")
        if state.has_symptom:
            view["handoff"] = handoff
            view["message"] += " " + closing
        return view

    view["action"] = "prepare_handoff"
    view["handoff"] = handoff
    if retrieval.query is None:
        lead = (f"I did not search: this question is outside the reviewed topics for "
                f"{product}, " + _NO_STEPS)
    elif retrieval.outcome in _FAILURE_LEADS:
        lead = _FAILURE_LEADS[retrieval.outcome]
    elif decision is None:
        lead = (f"I couldn't verify a matching {product} manual in the search results. "
                "Try a different feature name or a more specific question."
                if search_mode is SearchMode.LIVE else
                f"The knowledge search returned no usable results for {product} and this "
                "topic, " + _NO_STEPS)
    else:
        status = next(t.status for t in decision.topics if t.status is not Status.ANSWER)
        if status is Status.NOT_APPLICABLE:
            lead = _not_applicable(state)
        elif status is Status.NOT_ESTABLISHED:
            lead = (f"I found {'reviewed' if cited[0].evidence == 'reviewed' else 'synthetic'} "
                    f"guidance for {topic.lower() if topic else 'this question'} in {product}, "
                    "but the versions it applies to have not been verified, so I have "
                    "withheld its steps.  Its source is cited below.")
        else:
            lead = _WITHHELD[status]
    view["message"] = f"{lead}  {offered}  {closing}"
    return view
