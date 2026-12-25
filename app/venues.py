from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import Lock

import yaml

from app.config_dir import config_file

REGISTRY_PATH = config_file("venues.yml")
STABLE_QUOTES = frozenset({"USD", "USDC", "USDG", "USDT"})
_venue_lock = Lock()
_venue_cache_key: tuple[str, str] | None = None
_venue_cache: dict[str, "Venue"] | None = None


@dataclass(frozen=True)
class Venue:
    id: str
    asset_class: str
    enabled: bool
    quote: str | None = None


def invalidate_venue_cache() -> None:
    global _venue_cache_key, _venue_cache
    with _venue_lock:
        _venue_cache_key = None
        _venue_cache = None


def _file_digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def load_venues(path: Path | None = None) -> dict[str, Venue]:
    global _venue_cache_key, _venue_cache
    if path is None:
        path = REGISTRY_PATH
    try:
        digest = _file_digest(path)
    except OSError:
        invalidate_venue_cache()
        raise
    key = (str(path), digest)
    with _venue_lock:
        if _venue_cache_key == key and _venue_cache is not None:
            return dict(_venue_cache)
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        rows = loaded.get("venues") if isinstance(loaded, dict) else None
        if not isinstance(rows, list):
            raise ValueError("venue registry is invalid")
        venues: dict[str, Venue] = {}
        for raw in rows:
            if not isinstance(raw, dict):
                raise ValueError("venue registry is invalid")
            venue_id = raw.get("id")
            asset_class = raw.get("asset_class")
            enabled = raw.get("enabled")
            quote = raw.get("quote")
            if (
                not isinstance(venue_id, str)
                or not venue_id
                or venue_id in venues
                or asset_class not in ("spot", "futures")
                or not isinstance(enabled, bool)
                or (quote is not None and (not isinstance(quote, str) or not quote))
            ):
                raise ValueError("venue registry is invalid")
            venues[venue_id] = Venue(venue_id, asset_class, enabled, quote)
    except ValueError:
        invalidate_venue_cache()
        raise
    except (OSError, yaml.YAMLError):
        invalidate_venue_cache()
        raise ValueError("venue registry is invalid") from None
    except Exception:
        invalidate_venue_cache()
        raise
    with _venue_lock:
        _venue_cache_key = key
        _venue_cache = venues
    return dict(venues)


def asset_class_of(venue: str | None) -> str:
    if venue in (None, ""):
        venue = "mexc_spot"
    found = load_venues().get(venue)
    if found is None:
        return "unknown"
    return found.asset_class


def is_spot(venue: str | None) -> bool:
    return asset_class_of(venue) == "spot"


def is_futures(venue: str | None) -> bool:
    return asset_class_of(venue) == "futures"


def order_symbol(symbol: str, venue: str | None) -> str:
    """Use the venue's stable quote. The TradingView symbol stays unchanged."""
    target = _explicit_quote(venue)
    if target is None or "/" not in symbol:
        return symbol
    base, quote = symbol.split("/", 1)
    if quote.upper() not in STABLE_QUOTES or target.upper() not in STABLE_QUOTES:
        return symbol
    return f"{base}/{target}"


def _explicit_quote(venue: str | None) -> str | None:
    if not venue:
        return None
    try:
        found = load_venues().get(venue)
    except (OSError, ValueError):
        return None
    if found is None or not found.quote:
        return None
    return found.quote


def quote_currency(venue: str | None) -> str:
    if venue:
        try:
            found = load_venues().get(venue)
        except (OSError, ValueError):
            found = None
        if found is not None and found.quote:
            return found.quote
    if venue == "arcus":
        return "USD"
    return "USDT"


def enabled_venues() -> dict[str, Venue]:
    return {venue_id: venue for venue_id, venue in load_venues().items() if venue.enabled}
