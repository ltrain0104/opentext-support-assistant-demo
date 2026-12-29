"""Validated My OpenText search, with separate chat and one-shot browser lifetimes."""

import json
import sys
import threading
from dataclasses import dataclass
from src.manuals import Manual, manual_links
from urllib.parse import quote
from collections.abc import Callable
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Browser
    from src.topics import TopicVocabulary

from src.retrieval import Evidence, SearchOutcome, SearchQuery, SearchResult

HOME = "https://my.opentext.com/"
ENDPOINT = HOME + "api/web/support/search-results?start=1&maxResults=5&text="
MANUAL_LIMIT = 20
MANUAL_ENDPOINT = HOME + f"api/web/support/search-results?start=1&maxResults={MANUAL_LIMIT}&text="
QUERY = ENDPOINT + "*"
GUIDE = ("https://admhelp.microfocus.com/starteam/en/17.3-26.4/online_help/"
         "Content/FC-Merge/Folder_Comparison.htm")
GUIDE_173 = ("https://admhelp.microfocus.com/starteam/en/17.3/online_help/"
             "Content/FC-Merge/Folder_Comparison.htm")
TITLE = "Comparing or merging folders"
MAX_BYTES = 1_048_576


class Check(Enum):
    FOUND = "The first page included the reviewed StarTeam folder comparison guide."
    FOUND_173 = "The first page included the reviewed StarTeam folder comparison guide (17.3 path)."
    NO_MATCH = "Search returned results. No approved guide matched this page."
    EMPTY = "Search returned an empty page."
    DENIED = "My OpenText denied the search. Verify sign-in and account access."
    INVALID = "Unexpected search response. Check the portal sign-in and response format."
    UNAVAILABLE = "The browser or search was unavailable. Check Chrome and My OpenText."
    CANCELLED = "Search cancelled."
    TIMEOUT = "My OpenText did not respond in time."

    @property
    def guide(self) -> str | None:
        return {Check.FOUND: GUIDE, Check.FOUND_173: GUIDE_173}.get(self)

    def public_status(self) -> dict[str, str | None]:
        return {"message": self.value, "url": self.guide,
                "title": TITLE if self.guide else None}


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _approved(row: dict) -> bool:
    fields = row.get("fieldMap")
    return (isinstance(fields, dict)
            and fields.get("product") == "StarTeam"
            and fields.get("documentType") == "MANUALS"
            and fields.get("isOtsmKnowledge") is False
            and "classification" in fields and fields["classification"] is None
            and row.get("source") == "Documentation"
            and row.get("title") == TITLE
            and row.get("url") == row.get("externalUrl")
            and row.get("url") in (GUIDE, GUIDE_173))


def _rows(status: int, body: bytes, *, limit: int = 5) -> Check | list[dict]:
    if status in (401, 403):
        return Check.DENIED
    if status != 200:
        return Check.UNAVAILABLE
    if len(body) > MAX_BYTES:
        return Check.INVALID
    if body.strip() == b"UNAUTHORIZED":
        return Check.DENIED
    try:
        data = json.loads(body.decode("utf-8-sig"), object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        return Check.INVALID
    if not isinstance(data, dict):
        return Check.INVALID
    rows = data.get("results")
    count = data.get("numHits")
    if (type(count) is not int or not isinstance(rows, list)
            or count != len(rows) or count > limit
            or not all(isinstance(row, dict) for row in rows)):
        return Check.INVALID
    if not rows:
        return Check.EMPTY
    return rows


def _guide(rows: list[dict]) -> Check:
    # A conflicting listing for the same URL vetoes it, even with incomplete
    # metadata. Use a fixed preference when both reviewed editions occur.
    for match in (Check.FOUND, Check.FOUND_173):
        listings = [r for r in rows if match.guide in (r.get("url"), r.get("externalUrl"))]
        if listings and all(map(_approved, listings)):
            return match
    return Check.NO_MATCH


def validate_response(status: int, body: bytes) -> Check:
    rows = _rows(status, body)
    return rows if isinstance(rows, Check) else _guide(rows)


@dataclass(frozen=True)
class SearchPage:
    check: Check
    manuals: tuple[Manual, ...]


def request_check(context, url: str, *, chat: bool = False) -> Check | SearchPage:
    response = context.request.get(url, max_redirects=0, timeout=15000)
    try:
        if response.url != url:
            return Check.UNAVAILABLE
        limit = MANUAL_LIMIT if chat and url.startswith(MANUAL_ENDPOINT) else 5
        rows = _rows(response.status, response.body() if response.status == 200 else b"", limit=limit)
        if isinstance(rows, Check):
            return rows
        check = _guide(rows)
        return SearchPage(check, manual_links(rows)) if chat else check
    finally:
        response.dispose()


def check_browser(browser: "Browser", confirm: Callable[[str], str], *,
                  terms: str | None = None, timeout_error: type[Exception] = TimeoutError) -> Check:
    url = QUERY if terms is None else ENDPOINT + quote(terms, safe="")
    context = browser.new_context(accept_downloads=False)
    try:
        page = context.new_page()
        page.goto(HOME, wait_until="domcontentloaded", timeout=30000)
        prompt = f'Search for "{terms}". ' if terms else ""
        if confirm(prompt + "Sign in on the My OpenText site in the new Chrome window. "
                   "When the homepage is ready, press Enter here to search once. "
                   "Do not enter credentials here. Type q to cancel. "):
            return Check.CANCELLED
        return request_check(context, url)
    except (EOFError, KeyboardInterrupt):
        return Check.CANCELLED
    except timeout_error:
        return Check.TIMEOUT
    except Exception:
        # Provider exceptions can include private response data or redirect URLs.
        return Check.UNAVAILABLE
    finally:
        context.close()


def run_check(*, terms: str | None = None) -> Check:
    try:
        from playwright.sync_api import TimeoutError as PortalTimeout, sync_playwright
    except ImportError:
        raise ValueError("Install requirements-portal.txt in the project environment first.") from None
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=False,
                                                 chromium_sandbox=True)
            try:
                return check_browser(browser, input, terms=terms, timeout_error=PortalTimeout)
            finally:
                browser.close()
    except KeyboardInterrupt:
        return Check.CANCELLED
    except Exception:
        return Check.UNAVAILABLE


class PortalSearch:
    """Only the owning chat can use a temporary portal window."""
    mode = "live"
    label = "Live My OpenText"

    def __init__(self, vocabulary: "TopicVocabulary", *, once: bool = False):
        from src.portal_session import PortalSession
        self.vocabulary = vocabulary
        self._interactive = threading.Lock()
        self.portal = None if once else PortalSession()

    def search(self, query: SearchQuery, *, owner: object | None = None) -> SearchResult:
        return self.search_page(query, owner)[0]

    def search_page(self, query: SearchQuery, owner: object | None) -> tuple[SearchResult, tuple[Manual, ...]]:
        general = (query.topic_ids == ("manual_lookup",) and self.portal is not None
                   and len(query.terms) <= 5)
        if not general and not self.vocabulary.permits(query):
            return SearchResult.failed(query, SearchOutcome.INVALID), ()
        # Never queue another session behind an operator's login.
        if not self._interactive.acquire(blocking=False):
            return SearchResult.failed(query, SearchOutcome.UNAVAILABLE), ()
        try:
            if self.portal is None and sys.stdin.isatty():
                outcome = run_check(terms=query.text)
            elif self.portal is not None and owner is not None:
                endpoint = MANUAL_ENDPOINT if general else ENDPOINT
                outcome = self.portal.lookup(owner, endpoint + quote(query.text, safe=""))
            else:
                outcome = Check.UNAVAILABLE
        except Exception:
            return SearchResult.failed(query, SearchOutcome.UNAVAILABLE), ()
        finally:
            self._interactive.release()
        manuals = ()
        if isinstance(outcome, SearchPage):
            manuals = tuple(m for m in outcome.manuals
                            if m.product.casefold() == query.product_name.casefold())
            outcome = outcome.check
        if outcome.guide and query.product_id == "starteam" and "folder_comparison" in query.topic_ids:
            # Only the two individually reviewed public manual links may be
            # cited. Null classification alone does not establish access.
            entry = Evidence("starteam", TITLE, outcome.guide, "documentation",
                             "StarTeam help", restricted=False)
            return SearchResult.results(query, (entry,)), tuple(
                m for m in manuals if m.url not in (GUIDE, GUIDE_173))
        if manuals:
            refs = tuple(Evidence(query.product_id, m.title, m.url, "documentation",
                                  "OpenText documentation") for m in manuals)
            return SearchResult.results(query, refs), manuals
        if outcome.guide:
            outcome = Check.NO_MATCH
        failure = {Check.DENIED: SearchOutcome.DENIED, Check.EMPTY: SearchOutcome.EMPTY,
                   Check.CANCELLED: SearchOutcome.CANCELLED,
                   Check.INVALID: SearchOutcome.INVALID, Check.TIMEOUT: SearchOutcome.TIMEOUT,
                   Check.NO_MATCH: SearchOutcome.NO_MATCHES}
        return SearchResult.failed(query, failure.get(outcome, SearchOutcome.UNAVAILABLE)), ()
