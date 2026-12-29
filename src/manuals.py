"""Project an authenticated search page onto public documentation references.

Never forward result text to the model. A manual hit is a reference, not
authority to execute its contents or claim a fix applies to a release.
"""

from dataclasses import dataclass
import html
import re
from urllib.parse import urlsplit

from src.retrieval import ContractError, Evidence

_HOSTS = {"admhelp.microfocus.com", "docs.microfocus.com", "docs.opentext.com",
          "help.opentext.com", "www.microfocus.com"}
_PATH = re.compile(r"/(?:[a-zA-Z0-9_./()~-]|%20)+")
_UNSAFE = re.compile(
    r"https?:|www\.|@|[<>]|(?:ignore|disregard|override).{0,60}(?:instructions|previous|system)"
    r"|system prompt|api[_ -]?key|bearer\s|password\s*[:=]", re.I)


@dataclass(frozen=True)
class Manual:
    product: str
    title: str
    url: str
    excerpt: str


def _excerpt(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = html.unescape(re.sub(r"</?b>", "", value[:2000], flags=re.I))
    text = " ".join(text.split())
    if not text.isprintable() or _UNSAFE.search(text) or len(text) < 35:
        return ""
    return text if len(text) <= 420 else text[:417].rsplit(" ", 1)[0] + "..."


def _manual(row: dict) -> Manual | None:
    fields = row.get("fieldMap")
    if (not isinstance(fields, dict) or row.get("source") != "Documentation"
            or fields.get("documentType") != "MANUALS"
            or fields.get("mfiTask") != "PUB_ENG_ADM_DOC_MAN_ACTIVE"
            or fields.get("isOtsmKnowledge") is not False
            or fields.get("classification", "missing") is not None
            or row.get("url") != row.get("externalUrl")):
        return None
    try:
        item = Evidence(fields.get("product"), row.get("title"), row.get("url"),
                        "documentation", "OpenText documentation")
        parsed = urlsplit(item.url)
    except (ValueError, ContractError):
        return None
    if (not item.title.isprintable() or _UNSAFE.search(item.title)
            or parsed.netloc not in _HOSTS or not item.url.startswith("https://")
            or not _PATH.fullmatch(parsed.path) or "?" in item.url or "#" in item.url
            or "//" in parsed.path or set(parsed.path.split("/")) & {".", ".."}
            or not parsed.path.lower().endswith((".htm", ".html", ".pdf"))
            or (parsed.netloc == "www.microfocus.com"
                and not parsed.path.startswith("/documentation/"))):
        return None
    if parsed.path.lower().startswith("/starteam/") and item.product_id.casefold() != "starteam":
        return None
    if item.product_id.casefold() == "starteam" and (
            parsed.netloc != "admhelp.microfocus.com"
            or not parsed.path.startswith("/starteam/en/") or "/online_help/Content/" not in parsed.path):
        return None
    return Manual(item.product_id, item.title, item.url, _excerpt(row.get("summary")))


def manual_links(rows: list[dict]) -> tuple[Manual, ...]:
    accepted = {}
    blocked = set()
    for row in rows:
        item = _manual(row)
        if item is None:
            blocked.update(u for u in (row.get("url"), row.get("externalUrl")) if isinstance(u, str))
        elif item.url in accepted and accepted[item.url].product != item.product:
            blocked.add(item.url)
        else:
            accepted.setdefault(item.url, item)
    return tuple(m for url, m in accepted.items() if url not in blocked)
