"""受付プロセスの常駐メモリを記録する。/health の本文は変えない。"""

import gc
import logging
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 300
CENSUS_EVERY = 6
CENSUS_RSS_LIMIT_KIB = 400_000
_STATUS = Path("/proc/self/status")
_stop = threading.Event()
_started = False
_guard = threading.Lock()


def read_status(text: str) -> tuple[int | None, int | None]:
    rss = None
    hwm = None
    for line in text.splitlines():
        if line.startswith("VmRSS:"):
            rss = int(line.split()[1])
        elif line.startswith("VmHWM:"):
            hwm = int(line.split()[1])
    return rss, hwm


def current_status() -> tuple[int | None, int | None]:
    try:
        return read_status(_STATUS.read_text(encoding="utf-8"))
    except OSError:
        return None, None


def retainer_counts() -> dict[str, int]:
    counts = {"threads": threading.active_count()}
    try:
        from app.notifications.analytics import _pending

        counts["pending_audits"] = len(_pending)
    except Exception:
        logger.warning("pending audits were not counted")
    try:
        from app.execution.dedup import _seen

        counts["dedup_signals"] = len(_seen)
    except Exception:
        logger.warning("dedup signals were not counted")
    try:
        from app.portal import _board_cache

        counts["board_cache"] = len(_board_cache)
    except Exception:
        logger.warning("board cache was not counted")
    try:
        from app.execution.signal_journal import _queue

        counts["journal_queued"] = _queue.qsize()
    except Exception:
        logger.warning("journal queue was not counted")
    return counts


def object_census(limit: int = 8) -> tuple[int, list[tuple[str, int]]]:
    counts: dict[str, int] = {}
    total = 0
    for obj in gc.get_objects():
        total += 1
        name = type(obj).__name__
        counts[name] = counts.get(name, 0) + 1
    top = sorted(counts.items(), key=lambda item: item[1], reverse=True)[:limit]
    return total, top


def format_report(
    rss: int | None,
    hwm: int | None,
    retainers: dict[str, int],
    *,
    gc_objects: int | None = None,
    objects: list[tuple[str, int]] | None = None,
) -> str:
    parts = [f"memory rss_kib={_num(rss)}", f"hwm_kib={_num(hwm)}"]
    for key in ("threads", "pending_audits", "dedup_signals", "board_cache", "journal_queued"):
        if key in retainers:
            parts.append(f"{key}={retainers[key]}")
    if gc_objects is not None:
        parts.append(f"gc_objects={gc_objects}")
    if objects:
        parts.append("objects=" + ",".join(f"{name}:{count}" for name, count in objects))
    return " ".join(parts)


def report(sequence: int) -> str:
    rss, hwm = current_status()
    gc_objects = None
    objects = None
    if sequence % CENSUS_EVERY == 1 and (rss is None or rss < CENSUS_RSS_LIMIT_KIB):
        try:
            gc_objects, objects = object_census()
        except Exception:
            logger.warning("object census was not taken")
    return format_report(rss, hwm, retainer_counts(), gc_objects=gc_objects, objects=objects)


def run(stop: threading.Event) -> None:
    sequence = 0
    while not stop.is_set():
        sequence += 1
        try:
            logger.warning("%s", report(sequence))
        except Exception:
            logger.warning("memory report failed")
        if stop.wait(INTERVAL_SECONDS):
            return


def start() -> None:
    global _started
    with _guard:
        if _started:
            return
        _stop.clear()
        threading.Thread(target=run, args=(_stop,), name="process-memory", daemon=True).start()
        _started = True


def stop() -> None:
    global _started
    with _guard:
        _stop.set()
        _started = False


def _num(value: int | None) -> str:
    return "unknown" if value is None else str(value)
