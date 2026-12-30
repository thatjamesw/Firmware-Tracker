"""Scan-scoped HTTP downloads, shared responses, retries and time budgets."""

import os
from pathlib import Path
import random
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import Future
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

USER_AGENT = "firmware-tracker-sync/1.0 (+https://github.com/)"
FETCH_RETRIES = 3
FETCH_RETRY_BACKOFF = 1.5


# A session lasts one scan. Futures coalesce concurrent requests, including failures.
_FETCH_LOCK = threading.Lock()
_FETCH_CACHE: dict[str, Future] = {}
_HOST_SLOTS: dict[str, threading.BoundedSemaphore] = {}
_FETCH_METRICS: dict[str, float] = {}
_LOCAL = threading.local()
MAX_RESPONSE_BYTES = 32 * 1024 * 1024
RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}


def configure_fetch(retries: int, retry_backoff: float) -> None:
    """Start a fresh scan; call before starting workers, never during a scan."""
    global FETCH_RETRIES, FETCH_RETRY_BACKOFF
    FETCH_RETRIES = max(0, int(retries))
    FETCH_RETRY_BACKOFF = max(0.1, float(retry_backoff))
    with _FETCH_LOCK:
        _FETCH_CACHE.clear()
        _HOST_SLOTS.clear()
        _FETCH_METRICS.clear()


def _metric(name: str, amount: float = 1) -> None:
    with _FETCH_LOCK:
        _FETCH_METRICS[name] = _FETCH_METRICS.get(name, 0) + amount


def fetch_metrics() -> dict[str, float]:
    with _FETCH_LOCK:
        return {**dict.fromkeys(("requests", "retries", "cache_hits", "bytes_downloaded", "network_seconds"), 0), **_FETCH_METRICS}


@contextmanager
def fetch_budget(seconds: float = 120):
    """Bound network waits/retries across all fallbacks for one device."""
    previous = getattr(_LOCAL, "deadline", None)
    _LOCAL.deadline = time.monotonic() + seconds
    _LOCAL.fetch_seconds = 0.0
    try:
        yield
    finally:
        _LOCAL.deadline = previous


def device_fetch_seconds() -> float:
    return getattr(_LOCAL, "fetch_seconds", 0.0)


def _remaining(timeout: float) -> float:
    deadline = getattr(_LOCAL, "deadline", None)
    remaining = timeout if deadline is None else min(timeout, deadline - time.monotonic())
    if remaining <= 0:
        raise TimeoutError("Device fetch budget exhausted")
    return remaining


def _retry_delay(attempt: int, retry_after: str = "") -> float:
    if retry_after:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            try:
                return max(0.0, (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return FETCH_RETRY_BACKOFF * (2**attempt) + random.uniform(0, FETCH_RETRY_BACKOFF)


APPLE_CATALOGUE = "https://gdmf.apple.com/v2/pmv"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _open_request(req, timeout):
    try:
        return urllib.request.urlopen(req, timeout=_remaining(timeout))
    except urllib.error.URLError as exc:
        if req.full_url != APPLE_CATALOGUE or not isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise
        # Some Linux trust stores omit Apple Root CA. Scope the extra trust
        # to this single endpoint, including on redirects.
        context = ssl.create_default_context(cafile=Path(__file__).with_name("apple-root.pem"))
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _NoRedirect())
        _metric("requests")
        _metric("apple_ca_retries")
        return opener.open(req, timeout=_remaining(timeout))


def _download(url: str, timeout: int) -> bytes:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise ValueError("Source URL must be HTTP(S)")
    host = parsed.hostname.lower()
    with _FETCH_LOCK:
        slots = _HOST_SLOTS.setdefault(host, threading.BoundedSemaphore(2))
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/pdf,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if host == "dji.com" or host.endswith(".dji.com"):
        headers["Cookie"] = "region=GB; lang=en"
    req = urllib.request.Request(url, headers=headers)
    if (parsed.scheme == "https" and parsed.netloc == "api.github.com" and not parsed.query
            and re.fullmatch(r"/repos/pi-hole/(pi-hole|ftl|web)/releases/latest", parsed.path, re.I)):
        token = os.environ.get("PIHOLE_GITHUB_TOKEN")
        if token:
            req.add_unredirected_header("Authorization", f"Bearer {token}")
    for attempt in range(FETCH_RETRIES + 1):
        retry_after = ""
        if not slots.acquire(timeout=_remaining(timeout)):
            raise TimeoutError("Timed out waiting for vendor request slot")
        started = time.monotonic()
        try:
            _metric("requests")
            with _open_request(req, timeout) as response:
                data = response.read(MAX_RESPONSE_BYTES + 1)
                _metric("bytes_downloaded", len(data))
                if len(data) > MAX_RESPONSE_BYTES:
                    raise ValueError("Source response exceeds 32 MiB limit")
                _remaining(timeout)
                return data
        except urllib.error.HTTPError as exc:
            retry_after = str(exc.headers.get("Retry-After", "")) if exc.headers else ""
            exc.close()
            if exc.code not in RETRYABLE_HTTP or attempt >= FETCH_RETRIES:
                raise
        except (urllib.error.URLError, TimeoutError) as exc:
            if isinstance(getattr(exc, "reason", None), (ssl.SSLError, ValueError)) or attempt >= FETCH_RETRIES:
                raise
        finally:
            _metric("network_seconds", time.monotonic() - started)
            slots.release()
        delay = _retry_delay(attempt, retry_after)
        if delay >= _remaining(float("inf")):
            raise TimeoutError("Retry delay exceeds remaining device fetch budget")
        _metric("retries")
        time.sleep(delay)
    raise RuntimeError(f"Failed to fetch URL: {url}")


def cached_response(url: str) -> bytes | None:
    """Read an already completed download without waiting, retrying or doing I/O."""
    with _FETCH_LOCK:
        future = _FETCH_CACHE.get(urllib.parse.urldefrag(url)[0])
    if future is None or not future.done() or future.exception() is not None:
        return None
    return future.result()


def fetch_bytes(url: str, timeout: int) -> bytes:
    # Fragments are browser-only and must not cause duplicate downloads.
    url = urllib.parse.urldefrag(url)[0]
    started = time.monotonic()
    with _FETCH_LOCK:
        future = _FETCH_CACHE.get(url)
        owner = future is None
        if owner:
            future = Future()
            _FETCH_CACHE[url] = future
    try:
        if not owner:
            _metric("cache_hits")
            return future.result(timeout=_remaining(timeout))
        try:
            data = _download(url, timeout)
        except Exception as exc:
            future.set_exception(exc)
            raise
        future.set_result(data)
        return data
    finally:
        _LOCAL.fetch_seconds = getattr(_LOCAL, "fetch_seconds", 0.0) + time.monotonic() - started


def is_transient_network_error(exc: Exception) -> bool:
    """Detect temporary connectivity failures that should not be treated as persistent source issues."""
    if isinstance(exc, urllib.error.HTTPError):
        return int(exc.code) in RETRYABLE_HTTP
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, Exception):
        return is_transient_network_error(exc.reason)
    text = str(exc).lower()
    transient_markers = (
        "temporary failure in name resolution",
        "name or service not known",
        "nodename nor servname provided",
        "connection timed out",
        "timed out",
        "temporary failure",
    )
    if any(marker in text for marker in transient_markers):
        return True
    if isinstance(exc, TimeoutError | socket.gaierror):
        return True
    return False


def is_http_404_error(exc: Exception) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return int(exc.code) == 404
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        return isinstance(reason, urllib.error.HTTPError) and int(reason.code) == 404
    return False
