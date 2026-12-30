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
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

USER_AGENT = "firmware-tracker-sync/1.0 (+https://github.com/)"
MAX_RESPONSE_BYTES = 32 * 1024 * 1024
RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}


APPLE_CATALOGUE = "https://gdmf.apple.com/v2/pmv"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class ScanClient:
    """One cache and retry policy per scan, with a deadline per worker."""

    def __init__(self, retries=3, retry_backoff=1.5):
        self.retries = max(0, int(retries))
        self.retry_backoff = max(0.1, float(retry_backoff))
        self.lock = threading.Lock()
        self.cache: dict[str, Future[bytes]] = {}
        self.parsed = {}
        self.parse_lock = threading.Lock()
        self.host_slots: dict[str, threading.BoundedSemaphore] = {}
        self.metrics: dict[str, float] = {}
        self.local = threading.local()

    def activate(self):
        """Bind the same client to the scanner and each of its pool workers."""
        _client.set(self)

    @contextmanager
    def bound(self):
        """Use this scan's cached evidence, restoring the enclosing context on exit."""
        token = _client.set(self)
        try:
            yield
        finally:
            _client.reset(token)

    def worker_pool(self, workers: int) -> ThreadPoolExecutor:
        return ThreadPoolExecutor(max_workers=max(1, workers), initializer=self.activate)

    def _metric(self, name: str, amount: float = 1) -> None:
        with self.lock:
            self.metrics[name] = self.metrics.get(name, 0) + amount

    def fetch_metrics(self) -> dict[str, float]:
        with self.lock:
            return {**dict.fromkeys(("requests", "retries", "cache_hits", "bytes_downloaded", "network_seconds"), 0), **self.metrics}

    @contextmanager
    def fetch_budget(self, seconds: float = 120):
        """Bound network waits/retries across all fallbacks for one device."""
        previous = getattr(self.local, "deadline", None)
        self.local.deadline = time.monotonic() + seconds
        self.local.fetch_seconds = 0.0
        try:
            yield
        finally:
            self.local.deadline = previous

    def device_fetch_seconds(self) -> float:
        return getattr(self.local, "fetch_seconds", 0.0)

    def _remaining(self, timeout: float) -> float:
        deadline = getattr(self.local, "deadline", None)
        remaining = timeout if deadline is None else min(timeout, deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError("Device fetch budget exhausted")
        return remaining

    def _retry_delay(self, attempt: int, retry_after: str = "") -> float:
        if retry_after:
            try:
                return max(0.0, float(retry_after))
            except ValueError:
                try:
                    return max(0.0, (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
                except (TypeError, ValueError, OverflowError):
                    pass
        return self.retry_backoff * (2**attempt) + random.uniform(0, self.retry_backoff)

    def _open_request(self, req, timeout):
        try:
            return urllib.request.urlopen(req, timeout=self._remaining(timeout))
        except urllib.error.URLError as exc:
            if req.full_url != APPLE_CATALOGUE or not isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise
            # Some Linux trust stores omit Apple Root CA. Scope the extra trust
            # to this single endpoint, including on redirects.
            context = ssl.create_default_context(cafile=Path(__file__).with_name("apple-root.pem"))
            opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _NoRedirect())
            self._metric("requests")
            self._metric("apple_ca_retries")
            return opener.open(req, timeout=self._remaining(timeout))

    def _download(self, url: str, timeout: int) -> bytes:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"https", "http"} or not parsed.hostname:
            raise ValueError("Source URL must be HTTP(S)")
        host = parsed.hostname.lower()
        with self.lock:
            slots = self.host_slots.setdefault(host, threading.BoundedSemaphore(2))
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
        attempt = 0
        while True:
            retry_after = ""
            if not slots.acquire(timeout=self._remaining(timeout)):
                raise TimeoutError("Timed out waiting for vendor request slot")
            started = time.monotonic()
            try:
                self._metric("requests")
                with self._open_request(req, timeout) as response:
                    data = response.read(MAX_RESPONSE_BYTES + 1)
                    self._metric("bytes_downloaded", len(data))
                    if len(data) > MAX_RESPONSE_BYTES:
                        raise ValueError("Source response exceeds 32 MiB limit")
                    self._remaining(timeout)
                    return data
            except urllib.error.HTTPError as exc:
                retry_after = str(exc.headers.get("Retry-After", "")) if exc.headers else ""
                exc.close()
                if exc.code not in RETRYABLE_HTTP or attempt >= self.retries:
                    raise
            except (urllib.error.URLError, TimeoutError) as exc:
                if isinstance(getattr(exc, "reason", None), (ssl.SSLError, ValueError)) or attempt >= self.retries:
                    raise
            finally:
                self._metric("network_seconds", time.monotonic() - started)
                slots.release()
            delay = self._retry_delay(attempt, retry_after)
            if delay >= self._remaining(float("inf")):
                raise TimeoutError("Retry delay exceeds remaining device fetch budget")
            self._metric("retries")
            time.sleep(delay)
            attempt += 1

    def cached_response(self, url: str) -> bytes | None:
        """Read an already completed download without waiting, retrying or doing I/O."""
        with self.lock:
            future = self.cache.get(urllib.parse.urldefrag(url)[0])
        if future is None or not future.done() or future.exception() is not None:
            return None
        return future.result()

    def fetch_bytes(self, url: str, timeout: int) -> bytes:
        # Fragments are browser-only and must not cause duplicate downloads.
        url = urllib.parse.urldefrag(url)[0]
        started = time.monotonic()
        with self.lock:
            future = self.cache.get(url)
            owner = future is None
            if owner:
                future = Future()
                self.cache[url] = future
        try:
            if not owner:
                self._metric("cache_hits")
                return future.result(timeout=self._remaining(timeout))
            try:
                data = self._download(url, timeout)
            except Exception as exc:
                future.set_exception(exc)
                raise
            future.set_result(data)
            return data
        finally:
            self.local.fetch_seconds = getattr(self.local, "fetch_seconds", 0.0) + time.monotonic() - started


_client: ContextVar[ScanClient] = ContextVar("scan_client")


def configure_fetch(retries: int, retry_backoff: float) -> ScanClient:
    client = ScanClient(retries, retry_backoff)
    client.activate()
    return client


def current_client() -> ScanClient:
    try:
        return _client.get()
    except LookupError:
        return configure_fetch(3, 1.5)


def fetch_bytes(url: str, timeout: int) -> bytes:
    return current_client().fetch_bytes(url, timeout)


def parse_once(parser, data: bytes):
    """Share read-only catalogues across this scan. Parsers must be pure and never fetch."""
    client = current_client()
    key = (parser, data)
    # Use a separate lock so decoding cannot block downloads or HTTP metrics.
    with client.parse_lock:
        if key not in client.parsed:
            client.parsed[key] = parser(data)
        return client.parsed[key]


def cached_response(url: str) -> bytes | None:
    return current_client().cached_response(url)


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
    return isinstance(exc, TimeoutError | socket.gaierror)


def is_http_404_error(exc: Exception) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return int(exc.code) == 404
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        return isinstance(reason, urllib.error.HTTPError) and int(reason.code) == 404
    return False
