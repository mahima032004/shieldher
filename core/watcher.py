"""Background thread that keeps the trip clock on the server."""

import logging
import threading
import time

from . import journeys

log = logging.getLogger("shieldher.watcher")
_started = False
_start_lock = threading.Lock()


def start(interval_s=2.0, retention_days=7):
    global _started
    with _start_lock:
        if _started:
            return
        _started = True
    t = threading.Thread(
        target=_loop, args=(interval_s, retention_days), name="shieldher-watcher", daemon=True
    )
    t.start()
    log.info("Watcher started (every %.1fs)", interval_s)


def _loop(interval_s, retention_days):
    last_purge = 0.0
    while True:
        try:
            journeys.tick()
            now = time.time()
            if now - last_purge > 3600:
                removed = journeys.purge(retention_days, now)
                if removed:
                    log.info("Deleted %d old trips", removed)
                last_purge = now
        except Exception:  # keep the clock running whatever happens
            log.exception("Watcher tick failed")
        time.sleep(interval_s)
