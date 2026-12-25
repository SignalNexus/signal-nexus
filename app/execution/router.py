from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import Lock

import yaml

from app.config_dir import config_file
from app.venues import asset_class_of, enabled_venues, load_venues, order_symbol

REGISTRY_PATH = config_file("strategies.yml")
_strategy_lock = Lock()
_strategy_cache_key: tuple | None = None
_strategy_cache: dict[str, "Strategy"] | None = None


class RegistryRejection(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class Deployment:
    venue: str
    size_quote: float
    enabled: bool = True
    leverage: int | None = None
    protective_exit: "StopPolicy | None" = None


@dataclass(frozen=True)
class Strategy:
    strategy_id: str
    symbol: str
    size_quote: float
    venue: str = "mexc_spot"
    side: str = ""
    deployments: tuple[Deployment, ...] = ()
    leverage: int | None = None
    protective_exit: "StopPolicy | None" = None

    def __post_init__(self) -> None:
        deployments = self.deployments
        if not deployments:
            deployments = (Deployment(self.venue, float(self.size_quote), True, self.leverage),)
        object.__setattr__(self, "deployments", tuple(deployments))
        enabled = [item for item in self.deployments if item.enabled]
        primary = enabled[0] if enabled else self.deployments[0]
        object.__setattr__(self, "venue", primary.venue)
        object.__setattr__(self, "size_quote", float(primary.size_quote))
        object.__setattr__(self, "leverage", primary.leverage)
        if self.side == "":
            object.__setattr__(self, "side", _default_side(self.deployments))

    def bound(self, deployment: Deployment) -> "Strategy":
        return Strategy(
            self.strategy_id,
            order_symbol(self.symbol, deployment.venue),
            deployment.size_quote,
            deployment.venue,
            self.side,
            (deployment,),
            deployment.leverage,
            self.protective_exit,
        )


def invalidate_strategy_cache() -> None:
    global _strategy_cache_key, _strategy_cache
    with _strategy_lock:
        _strategy_cache_key = None
        _strategy_cache = None


def _digest_or_missing(path: Path) -> str:
    try:
        return sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"


def _strategy_cache_identity(path: Path) -> tuple:
    from app.execution.protective_stop import defaults_path, load_exit_defaults
    from app.venues import REGISTRY_PATH as VENUE_REGISTRY_PATH

    return (
        str(path),
        _digest_or_missing(path),
        str(VENUE_REGISTRY_PATH),
        _digest_or_missing(VENUE_REGISTRY_PATH),
        str(defaults_path()),
        _digest_or_missing(defaults_path()),
        id(load_venues),
        id(load_exit_defaults),
    )


def load_strategies(path: Path | None = None) -> dict[str, Strategy]:
    global _strategy_cache_key, _strategy_cache
    if path is None:
        path = REGISTRY_PATH
    try:
        key = _strategy_cache_identity(path)
    except OSError:
        invalidate_strategy_cache()
        raise RegistryRejection("strategy registry is invalid") from None
    with _strategy_lock:
        if _strategy_cache_key == key and _strategy_cache is not None:
            return dict(_strategy_cache)
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise RegistryRejection("strategy registry is invalid")
        strategies: dict[str, Strategy] = {}
        for strategy_id, raw in loaded.items():
            if not isinstance(strategy_id, str) or not isinstance(raw, dict):
                raise RegistryRejection("strategy registry is invalid")
            strategies[strategy_id] = _strategy(strategy_id, raw)
        _reject_mixed_directions(strategies)
        _reject_leverage(strategies)
        from app.execution.protective_stop import load_exit_defaults

        load_exit_defaults()
        from app.execution.config_receipt import maybe_record_load

        maybe_record_load(strategies, path)
    except RegistryRejection:
        invalidate_strategy_cache()
        raise
    except (OSError, yaml.YAMLError):
        invalidate_strategy_cache()
        raise RegistryRejection("strategy registry is invalid") from None
    except Exception:
        invalidate_strategy_cache()
        raise
    with _strategy_lock:
        _strategy_cache_key = key
        _strategy_cache = strategies
    return dict(strategies)


def leverage_book(venue: str) -> dict[str, int]:
    book: dict[str, int] = {}
    if venue not in enabled_venues():
        return book
    for strategy in load_strategies().values():
        for deployment in strategy.deployments:
            if deployment.venue != venue or not deployment.enabled or deployment.leverage is None:
                continue
            book[order_symbol(strategy.symbol, venue)] = deployment.leverage
    return book


def route(strategy_id: str, symbol: str) -> Strategy:
    strategy = load_strategies().get(strategy_id)
    if strategy is None:
        raise RegistryRejection("strategy_id is not registered")
    if symbol != strategy.symbol:
        raise RegistryRejection("symbol does not match")
    return strategy


def targets_for(strategy: Strategy, action: str) -> tuple[Deployment, ...]:
    return tuple(
        deployment
        for deployment in strategy.deployments
        if _orderable(deployment) and _accepts(strategy.side, deployment.venue, action)
    )


def rejection_reason(strategy: Strategy, action: str) -> str | None:
    if targets_for(strategy, action):
        return None
    enabled = [deployment for deployment in strategy.deployments if _orderable(deployment)]
    if not enabled and any(deployment.enabled for deployment in strategy.deployments):
        return "venue is disabled"
    if not enabled:
        return "strategy has no enabled deployment"
    kinds = {asset_class_of(deployment.venue) for deployment in enabled}
    if action in ("SHORT", "COVER"):
        if kinds == {"spot"}:
            return f"{action} is not accepted for a spot strategy"
        if strategy.side == "long":
            return f"{action} is not accepted for a long strategy"
        return f"{action} is not accepted for this strategy"
    if action in ("BUY", "SELL", "STOP"):
        if "spot" not in kinds:
            return f"{action} is not accepted for a futures strategy"
        return f"{action} is not accepted for a short strategy"
    if action in ("LONG", "FLAT"):
        if strategy.side == "short":
            return f"{action} is not accepted for a short strategy"
        if "futures" not in kinds:
            return f"{action} is not accepted for a spot strategy"
    return f"{action} is not accepted for this strategy"


def _strategy(strategy_id: str, raw: dict) -> Strategy:
    symbol = raw.get("symbol")
    if not isinstance(symbol, str):
        raise RegistryRejection("strategy registry is invalid")
    if "side" not in raw:
        raise RegistryRejection("side is required")
    side = raw.get("side")
    if side not in ("long", "short"):
        raise RegistryRejection("strategy registry is invalid")
    if "deployments" in raw:
        if "size_quote" in raw or "venue" in raw:
            raise RegistryRejection("strategy registry is invalid")
        rows = raw.get("deployments")
        if not isinstance(rows, list) or not rows:
            raise RegistryRejection("strategy registry is invalid")
        deployments = tuple(_deployment(row) for row in rows)
        if len({item.venue for item in deployments}) != len(deployments):
            raise RegistryRejection("strategy registry is invalid")
        parent_stop = _row_stop(raw)
    else:
        deployments = (_deployment(raw),)
        parent_stop = None
    strategy = Strategy(
        strategy_id,
        symbol,
        deployments[0].size_quote,
        deployments[0].venue,
        side,
        deployments,
        protective_exit=parent_stop,
    )
    if strategy.side == "short" and any(asset_class_of(item.venue) != "futures" for item in strategy.deployments):
        raise RegistryRejection("a short strategy cannot deploy to a spot venue")
    return strategy


def _deployment(raw: object) -> Deployment:
    if not isinstance(raw, dict):
        raise RegistryRejection("strategy registry is invalid")
    venue = raw.get("venue", "mexc_spot")
    size_quote = raw.get("size_quote")
    enabled = raw.get("enabled", True)
    if "leverage" not in raw and isinstance(venue, str) and asset_class_of(venue) != "futures":
        leverage = 1
    elif "leverage" in raw:
        leverage = _leverage_value(raw.get("leverage"))
    else:
        leverage = None
    stop = _row_stop(raw)
    if (
        not isinstance(venue, str)
        or venue not in load_venues()
        or isinstance(size_quote, bool)
        or not isinstance(size_quote, (int, float))
        or size_quote <= 0
        or not isinstance(enabled, bool)
    ):
        raise RegistryRejection("strategy registry is invalid")
    return Deployment(venue, float(size_quote), enabled, leverage, stop)


def _row_stop(raw: dict):
    if "protective_exit" not in raw:
        return None
    from app.execution.protective_stop import policy_from_mapping

    return policy_from_mapping(raw.get("protective_exit"))


def _leverage_value(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise RegistryRejection("leverage is invalid")
    return value


def _default_side(deployments: tuple[Deployment, ...]) -> str:
    if deployments and all(asset_class_of(item.venue) == "futures" for item in deployments):
        return "short"
    return "long"


def _orderable(deployment: Deployment) -> bool:
    return deployment.enabled and deployment.venue in enabled_venues()


def _accepts(side: str, venue: str, action: str) -> bool:
    kind = asset_class_of(venue)
    if side == "short":
        return kind == "futures" and action in ("SHORT", "COVER")
    if side == "long" and kind == "spot":
        return action in ("BUY", "SELL", "STOP")
    if side == "long" and kind == "futures":
        return action in ("LONG", "FLAT")
    return False


def _reject_mixed_directions(strategies: dict[str, Strategy]) -> None:
    sides: dict[tuple[str, str], str] = {}
    for strategy in strategies.values():
        for deployment in strategy.deployments:
            key = (deployment.venue, order_symbol(strategy.symbol, deployment.venue))
            previous = sides.get(key)
            if previous is not None and previous != strategy.side:
                raise RegistryRejection(f"{strategy.symbol} on {deployment.venue} cannot mix long and short")
            sides[key] = strategy.side


def _reject_leverage(strategies: dict[str, Strategy]) -> None:
    found: dict[tuple[str, str], int] = {}
    for strategy in strategies.values():
        for deployment in strategy.deployments:
            key = (deployment.venue, order_symbol(strategy.symbol, deployment.venue))
            if asset_class_of(deployment.venue) != "futures":
                if deployment.leverage != 1:
                    raise RegistryRejection(f"leverage for {strategy.symbol} on {deployment.venue} is 1")
                continue
            if deployment.leverage is None:
                raise RegistryRejection(f"leverage is required for {strategy.symbol} on {deployment.venue}")
            previous = found.get(key)
            if previous is not None and previous != deployment.leverage:
                raise RegistryRejection(f"{strategy.symbol} on {deployment.venue} has more than one leverage")
            found[key] = deployment.leverage
