"""
Product registry: load, resolve and validate OpenText resource URLs.

The registry is the application's authoritative source for all URLs presented
to users.  The model returns product and resource identifiers; the registry
maps those identifiers to verified URLs.  URL validation is a secondary
defensive control — it must pass before any proposed URL reaches the user.

Two distinct validation controls exist here:

  Ingestion validation (_validate_ingestion_url): applied at construction time
  to every URL loaded into the registry.  Checks scheme, approved hostname,
  absence of credentials, absence of unexpected ports, and absence of
  whitespace or control characters.  Runs regardless of construction path.

  Output validation (validate_url): checks whether a proposed URL exactly
  matches the registry entry for a given product and resource type.  Used as a
  defensive gate before presenting any URL to the user.  Exact string
  comparison is intentional — query parameter order and encoding are fixed by
  the fixture values recorded from the product directory.

Security note: all inputs (product names, proposed URLs, retrieved text) are
untrusted.  The registry never constructs a URL from user input.  It only
returns URLs that were explicitly recorded and passed ingestion validation.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from urllib.parse import urlparse

from src.resource_types import ResourceType


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class RegistryError(Exception):
    """Base class for registry errors."""


class UnknownProductError(RegistryError):
    """No product record exists for the given product_id."""


class UnregisteredResourceError(RegistryError):
    """The product exists but has no entry for the requested resource type."""


class InvalidFixtureError(RegistryError):
    """Registry construction failed due to a structural or policy violation."""


# ---------------------------------------------------------------------------
# Approved ingestion hosts
# ---------------------------------------------------------------------------

_APPROVED_HOSTS: frozenset[str] = frozenset({"support.opentext.com"})

# Reviewed destinations outside the approved hosts, pinned to one product,
# one resource type and one exact URL.  Kept in code, not the fixture, so a
# fixture edit can neither approve a new host nor repoint the destination.
# The product record itself (recognition) still comes from the fixture.
_REVIEWED_DESTINATIONS: Mapping[tuple[str, ResourceType], str] = MappingProxyType({
    ("starteam", ResourceType.DOCUMENTATION): (
        "https://admhelp.microfocus.com/starteam/en/17.3/online_help/Content/"
        "Resources/_TopNav/_MainHelp_Home.htm#"
    ),
})

# Product ids whose reviewed destinations above require a fixed name, so the
# pinned link cannot be shown under a different product name or vice versa.
_REVIEWED_PRODUCT_NAMES: Mapping[str, str] = MappingProxyType({"starteam": "StarTeam"})

# Source pages are attribution only (the directory product page where a link
# was observed).  They are never offered as a support destination.
_APPROVED_SOURCE_HOSTS: frozenset[str] = frozenset({"my.opentext.com"})


# ---------------------------------------------------------------------------
# Data contracts
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ResourceEntry:
    url: str
    access_note: str | None


@dataclass(frozen=True)
class ProductRecord:
    product_id: str
    canonical_name: str
    # Declared as Mapping so callers receive read-only semantics.
    # __init__ wraps whatever is supplied in MappingProxyType.
    resources: Mapping[ResourceType, ResourceEntry]
    # Directory product page the resources were observed on (attribution).
    source_page: str | None = None


@dataclass(frozen=True)
class DirectorySnapshot:
    """Where and when the fixture records were observed.  Not live coverage."""
    observed: str | None
    source: str | None


# ---------------------------------------------------------------------------
# Name normalisation
# ---------------------------------------------------------------------------

def _normalise(name: str) -> str:
    """Collapse whitespace and lowercase for case- and spacing-insensitive matching."""
    return " ".join(name.lower().split())


# ---------------------------------------------------------------------------
# URL ingestion validation
# ---------------------------------------------------------------------------

def _validate_ingestion_url(
    url: str,
    product_id: str,
    resource_type: str,
    approved_hosts: frozenset[str] = _APPROVED_HOSTS,
) -> None:
    """
    Validate a URL at ingestion time.  Raises InvalidFixtureError on any
    violation.  Does not modify or reconstruct the URL.

    Checks performed (in order):
    - No whitespace or control characters.  c.isspace() covers both ASCII and
      Unicode whitespace (e.g. U+00A0 non-breaking space, U+2009 thin space).
      ord(c) < 32 covers non-whitespace ASCII control characters.
      ord(c) == 127 covers DEL.
    - Scheme must be 'https'.
    - ValueError from any urlparse property access (alpha or malformed port,
      unclosed IPv6 bracket) is caught and re-raised as InvalidFixtureError.
    - No userinfo component; username is compared with 'is not None' so that
      an empty userinfo prefix ('@host') is also rejected.
    - No explicit empty port component ('host:/path'): Python 3.14 returns
      port=None for both absent and empty ports, so the netloc is checked
      directly for a trailing ':'.
    - Hostname must be in _APPROVED_HOSTS.
    - Port, if explicitly stated, must be 443 (the standard HTTPS port).
    """
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        raise InvalidFixtureError(
            f"{product_id}/{resource_type}: URL contains whitespace or control characters."
        )

    # urlparse() itself raises ValueError for some malformed inputs in Python 3.14
    # (e.g. unclosed IPv6 brackets).  Property access (.hostname, .port) also raises
    # for other cases (non-numeric port strings, empty port component on some
    # Python versions).  Wrap the entire parse-and-extract block so that all
    # ValueError paths become InvalidFixtureError.
    try:
        parsed = urlparse(url)
        scheme = parsed.scheme
        username = parsed.username
        password = parsed.password
        hostname = (parsed.hostname or "").lower()
        port = parsed.port
        netloc = parsed.netloc
    except ValueError as exc:
        raise InvalidFixtureError(
            f"{product_id}/{resource_type}: malformed URL — {exc}"
        ) from exc

    if scheme != "https":
        raise InvalidFixtureError(
            f"{product_id}/{resource_type}: URL must use HTTPS scheme (got '{scheme}')."
        )

    # Reject any userinfo.  Empty userinfo ("@host") gives username='' which is
    # falsy; comparing with 'is not None' catches it correctly.
    if username is not None or password is not None:
        raise InvalidFixtureError(
            f"{product_id}/{resource_type}: URL must not contain embedded credentials."
        )

    # Reject an explicit empty port component ("host:/path").
    # Python 3.14 returns port=None for both "no port" and "empty port:no-value",
    # so the netloc must be inspected directly.
    netloc_host_part = netloc.rpartition('@')[-1]
    if netloc_host_part.endswith(':'):
        raise InvalidFixtureError(
            f"{product_id}/{resource_type}: URL contains an empty port component."
        )

    if hostname not in approved_hosts:
        raise InvalidFixtureError(
            f"{product_id}/{resource_type}: hostname '{hostname}' is not in the approved list."
        )

    if port is not None and port != 443:
        raise InvalidFixtureError(
            f"{product_id}/{resource_type}: port {port} is not permitted."
        )


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class ResourceRegistry:
    """
    Immutable lookup table over ProductRecord objects.

    Loaded from a JSON fixture whose shape is validated on construction, or
    built directly from a sequence of ProductRecord objects.  The fixture can
    be replaced by a live adapter without changing the validate_url or
    resolve_url interfaces.

    All construction paths go through __init__, which enforces:
    - Non-empty, non-whitespace-only product_id and canonical_name.
    - No duplicate product_id values.
    - No duplicate normalised canonical names.
    - Ingestion validation for every resource URL.
    - Defensive copying: resources are wrapped in MappingProxyType so external
      mutation of the dict supplied at construction cannot affect registry state.
    """

    def __init__(
        self,
        records: Sequence[ProductRecord],
        snapshot: DirectorySnapshot | None = None,
    ) -> None:
        self._snapshot = snapshot
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        internal: list[ProductRecord] = []

        for r in records:
            # Reject empty or whitespace-only identifiers.
            if not r.product_id or not r.product_id.strip():
                raise InvalidFixtureError(
                    "product_id must not be empty or whitespace-only."
                )
            if not r.canonical_name or not r.canonical_name.strip():
                raise InvalidFixtureError(
                    "canonical_name must not be empty or whitespace-only."
                )

            # Reject duplicates.
            if r.product_id in seen_ids:
                raise InvalidFixtureError(f"Duplicate product_id '{r.product_id}'.")
            norm_name = _normalise(r.canonical_name)
            if norm_name in seen_names:
                raise InvalidFixtureError(
                    f"Duplicate normalised canonical name '{norm_name}'."
                )
            for pinned_id, pinned_name in _REVIEWED_PRODUCT_NAMES.items():
                if (r.product_id == pinned_id) != (norm_name == _normalise(pinned_name)):
                    raise InvalidFixtureError(
                        f"{r.product_id}: '{pinned_name}' must use product_id '{pinned_id}'."
                    )
            seen_ids.add(r.product_id)
            seen_names.add(norm_name)

            # Validate every resource URL and build a defensive copy.
            validated: dict[ResourceType, ResourceEntry] = {}
            for rt, entry in r.resources.items():
                # Reject non-enum keys.  ProductRecord can be constructed directly
                # with plain string keys (e.g. "documentation" instead of
                # ResourceType.DOCUMENTATION); isinstance distinguishes them because
                # a plain str is not an instance of the StrEnum subclass.
                if not isinstance(rt, ResourceType):
                    raise InvalidFixtureError(
                        f"{r.product_id}: resource key {rt!r} is not a valid ResourceType."
                    )
                pinned = _REVIEWED_DESTINATIONS.get((r.product_id, rt))
                if pinned is not None:
                    if entry.url != pinned:
                        raise InvalidFixtureError(
                            f"{r.product_id}/{rt}: URL differs from the reviewed destination."
                        )
                    hosts = frozenset({(urlparse(pinned).hostname or "").lower()})
                else:
                    hosts = _APPROVED_HOSTS
                _validate_ingestion_url(entry.url, r.product_id, str(rt), hosts)
                validated[rt] = entry

            if r.source_page is not None:
                _validate_ingestion_url(
                    r.source_page, r.product_id, "source_page", _APPROVED_SOURCE_HOSTS
                )

            # Replace the record's resources with a read-only MappingProxyType.
            # dataclasses.replace creates a new frozen instance; the original
            # record supplied by the caller is not modified.
            internal.append(replace(r, resources=MappingProxyType(validated)))

        self._by_id: dict[str, ProductRecord] = {r.product_id: r for r in internal}
        self._by_name: dict[str, str] = {
            _normalise(r.canonical_name): r.product_id for r in internal
        }

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @classmethod
    def from_fixture(cls, path: Path) -> "ResourceRegistry":
        """Load from a JSON file.  Raises InvalidFixtureError on any problem."""
        try:
            raw = json.loads(path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise InvalidFixtureError(f"Cannot read fixture {path}: {exc}") from exc
        return cls._from_dict(raw)

    @classmethod
    def _from_dict(cls, data: object) -> "ResourceRegistry":
        """
        Build from a parsed dict.  Validates JSON structure and field types
        before creating ProductRecord objects.  Semantic validation (duplicates,
        URL ingestion) is enforced by __init__.

        Calling this method with an in-memory dict (bypassing a file) is the
        intended approach for tests that check structural rejection.
        """
        if not isinstance(data, dict):
            raise InvalidFixtureError("Registry data must be a JSON object.")
        observed = data.get("observed")
        source = data.get("source")
        for label, value in (("observed", observed), ("source", source)):
            if value is not None and not isinstance(value, str):
                raise InvalidFixtureError(f"'{label}' must be a string or absent.")
        if source is not None:
            _validate_ingestion_url(source, "directory", "source", _APPROVED_SOURCE_HOSTS)
        snapshot = (
            DirectorySnapshot(observed=observed, source=source)
            if observed is not None or source is not None else None
        )
        products_raw = data.get("products")
        if not isinstance(products_raw, list):
            raise InvalidFixtureError("'products' must be a list.")
        records: list[ProductRecord] = []
        for item in products_raw:
            if not isinstance(item, dict):
                raise InvalidFixtureError("Each product entry must be a JSON object.")
            product_id = item.get("product_id")
            canonical_name = item.get("canonical_name")
            if not isinstance(product_id, str) or not product_id:
                raise InvalidFixtureError("Each product must have a non-empty 'product_id'.")
            if not isinstance(canonical_name, str) or not canonical_name:
                raise InvalidFixtureError("Each product must have a non-empty 'canonical_name'.")
            resources_raw = item.get("resources")
            if not isinstance(resources_raw, dict):
                raise InvalidFixtureError(f"{product_id}: 'resources' must be a JSON object.")
            resources: dict[ResourceType, ResourceEntry] = {}
            for type_str, entry_raw in resources_raw.items():
                try:
                    rt = ResourceType(type_str)
                except ValueError as exc:
                    raise InvalidFixtureError(
                        f"{product_id}: unknown resource type '{type_str}'."
                    ) from exc
                if not isinstance(entry_raw, dict):
                    raise InvalidFixtureError(
                        f"{product_id}/{type_str}: resource entry must be a JSON object."
                    )
                url = entry_raw.get("url")
                if not isinstance(url, str) or not url:
                    raise InvalidFixtureError(
                        f"{product_id}/{type_str}: 'url' must be a non-empty string."
                    )
                access_note = entry_raw.get("access_note")
                if access_note is not None and not isinstance(access_note, str):
                    raise InvalidFixtureError(
                        f"{product_id}/{type_str}: 'access_note' must be a string or null."
                    )
                resources[rt] = ResourceEntry(url=url, access_note=access_note)
            source_page = item.get("source_page")
            if source_page is not None and not isinstance(source_page, str):
                raise InvalidFixtureError(f"{product_id}: 'source_page' must be a string.")
            records.append(ProductRecord(
                product_id=product_id,
                canonical_name=canonical_name,
                resources=resources,
                source_page=source_page,
            ))
        return cls(records, snapshot)

    # ------------------------------------------------------------------
    # Resolution (primary path: model returns identifiers, app resolves)
    # ------------------------------------------------------------------

    def resolve_product_id(self, name: str) -> str | None:
        """Return the product_id for a normalised name, or None if unrecognised."""
        return self._by_name.get(_normalise(name))

    def get_canonical_name(self, product_id: str) -> str | None:
        """Return the canonical name for a product_id, or None if not found."""
        record = self._by_id.get(product_id)
        return record.canonical_name if record is not None else None

    def product_names(self) -> tuple[str, ...]:
        """Canonical names in registry order: the only names the model may return."""
        return tuple(r.canonical_name for r in self._by_id.values())

    def get_source_page(self, product_id: str) -> str | None:
        """Directory product page used for attribution, or None."""
        record = self._by_id.get(product_id)
        return record.source_page if record is not None else None

    @property
    def snapshot(self) -> DirectorySnapshot | None:
        """Observation date and directory source of the loaded fixture."""
        return self._snapshot

    def resolve_url(self, product_id: str, resource_type: ResourceType) -> ResourceEntry:
        """
        Return the ResourceEntry for a known product and resource type.

        Raises UnknownProductError if the product_id is not in the registry.
        Raises UnregisteredResourceError if the product has no entry for the type.
        """
        record = self._by_id.get(product_id)
        if record is None:
            raise UnknownProductError(f"No product with id '{product_id}'.")
        entry = record.resources.get(resource_type)
        if entry is None:
            raise UnregisteredResourceError(
                f"'{product_id}' has no registered resource of type '{resource_type}'."
            )
        return entry

    # ------------------------------------------------------------------
    # Output validation (defensive control: check a proposed URL before use)
    # ------------------------------------------------------------------

    def validate_url(
        self, product_id: str, resource_type: ResourceType, proposed_url: str
    ) -> bool:
        """
        Return True only when proposed_url exactly matches the registry entry.

        Never raises.  Returns False for unknown products, unregistered resource
        types, URL mismatches, and structurally plausible but incorrect URLs.
        Exact string comparison is intentional: query parameter order and
        encoding are fixed by the fixture values recorded from the product
        directory.
        """
        try:
            entry = self.resolve_url(product_id, resource_type)
        except RegistryError:
            return False
        return entry.url == proposed_url


# ---------------------------------------------------------------------------
# Application helper
# ---------------------------------------------------------------------------

def handle_search_unavailable(
    product_id: str,
    resource_type: ResourceType,
    registry: ResourceRegistry,
) -> dict[str, str | None]:
    """
    Return the registry URL when live search is unavailable.

    The search_note in the response explicitly states that search was not
    completed.  It does not claim that no articles exist — the cause is an
    access failure, not an absence of content.
    """
    entry = registry.resolve_url(product_id, resource_type)
    return {
        "url": entry.url,
        "access_note": entry.access_note,
        "search_note": (
            "Search could not be completed. "
            "The verified product resource link is provided below."
        ),
    }
