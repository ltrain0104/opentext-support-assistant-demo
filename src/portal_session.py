"""One temporary Chrome window, bound to one local chat owner.

All Playwright operations, including expiry and cleanup, happen on the same
thread. The web layer can signal the worker but never sees browser state.
"""

import queue
import re
import threading
import time
from concurrent.futures import Future
from contextlib import ExitStack
from urllib.parse import urlsplit

from src.opentext import Check, HOME, SearchPage, request_check


class _Window:
    def __init__(self, owner: object, idle_seconds: float):
        self.owner = owner
        self.idle_seconds = idle_seconds
        self.requests = queue.Queue()
        self.stop = threading.Event()
        self.confirm = threading.Event()
        self.state = "opening"
        self.thread = threading.Thread(target=self._run, name="portal-window", daemon=True)

    def close(self):
        self.stop.set()
        self.requests.put(None)
        self.thread.join()

    def _wait_for_login(self, page) -> Check | None:
        self.state = "waiting"
        deadline = time.monotonic() + 300
        left_home = False
        returned = None
        while time.monotonic() < deadline:
            if self.stop.is_set() or page.is_closed():
                return Check.CANCELLED
            if self.confirm.is_set():
                return None
            # Navigation and UI cues only decide when to try the fixed query.
            # Only the validated API response determines access.
            location = urlsplit(page.url)
            portal = location.scheme == "https" and location.netloc == "my.opentext.com"
            if not portal or location.path.rstrip("/") in ("/signin", "/login"):
                left_home = True
                returned = None
            else:
                sign_out = page.get_by_text(re.compile(r"^(sign out|log out|logout)$", re.I))
                if sign_out.first.is_visible():
                    return None
                if left_home and location.path.rstrip("/") in ("", "/home"):
                    returned = returned or time.monotonic()
                    if time.monotonic() - returned > 1:
                        return None
                else:
                    returned = None
            self.stop.wait(0.25)
            # Dispatch navigation/close events even on an external sign-in page.
            page.wait_for_timeout(1)
        return Check.TIMEOUT

    def _run(self):
        job = self.requests.get()
        if job is None:
            return
        outcome = Check.UNAVAILABLE
        try:
            from playwright.sync_api import TimeoutError as PortalTimeout, sync_playwright
            with ExitStack() as stack:
                driver = stack.enter_context(sync_playwright())
                browser = driver.chromium.launch(channel="chrome", headless=False,
                                                 chromium_sandbox=True)
                stack.callback(browser.close)
                context = browser.new_context(accept_downloads=False)
                stack.callback(context.close)
                page = context.new_page()
                try:
                    page.goto(HOME, wait_until="domcontentloaded", timeout=30000)
                    failure = self._wait_for_login(page)
                    if failure is not None:
                        outcome = failure
                        return
                    while job is not None and not self.stop.is_set():
                        url, future = job
                        self.state = "searching"
                        outcome = request_check(context, url, chat=True)
                        if self.stop.is_set():
                            outcome = Check.CANCELLED
                            return
                        if not isinstance(outcome, SearchPage) and outcome is not Check.EMPTY:
                            return
                        self.expires = time.monotonic() + self.idle_seconds
                        self.state = "ready"
                        future.set_result(outcome)
                        job = None
                        outcome = Check.UNAVAILABLE
                        job = self._next_job(page)
                except PortalTimeout:
                    outcome = Check.TIMEOUT
                except Exception:
                    outcome = Check.CANCELLED if page.is_closed() else Check.UNAVAILABLE
        except Exception:
            # Driver errors can include private data. Return a fixed outcome only.
            pass
        finally:
            self.state = "disconnected"
            if job is not None and not job[1].done():
                job[1].set_result(outcome)

    def _next_job(self, page):
        while not self.stop.is_set():
            remaining = self.expires - time.monotonic()
            if remaining <= 0 or page.is_closed():
                return None
            try:
                job = self.requests.get(timeout=min(remaining, 1))
                return job if time.monotonic() < self.expires else None
            except queue.Empty:
                page.wait_for_timeout(1)
        return None


class PortalSession:
    """Serialize window ownership. PortalSearch admits one lookup at a time."""

    def __init__(self, idle_seconds: float = 1800):
        self.idle_seconds = idle_seconds
        self._lock = threading.Lock()
        self._window: _Window | None = None

    def _current(self):
        window = self._window
        if window and (window.state == "disconnected" or
                       (window.state == "ready" and time.monotonic() >= window.expires)):
            window.close()
            self._window = None
        return self._window

    def lookup(self, owner: object, url: str) -> Check | SearchPage:
        future = Future()
        with self._lock:
            window = self._current()
            if window and window.owner is not owner:
                return Check.UNAVAILABLE
            if not window:
                window = self._window = _Window(owner, self.idle_seconds)
                window.thread.start()
            window.requests.put((url, future))
        # A simultaneous manual close/idle cutoff may leave a job unclaimed.
        while not future.done():
            window.thread.join(timeout=0.1)
            if not window.thread.is_alive() and not future.done():
                return Check.CANCELLED
        return future.result()

    def control(self, owner: object, action: str) -> str:
        with self._lock:
            window = self._current()
            if not window or window.owner is not owner:
                return "disconnected"
            if action == "disconnect":
                window.close()
                self._window = None
                return "disconnected"
            if action == "continue" and window.state == "waiting":
                window.confirm.set()
            return window.state

    def close(self):
        with self._lock:
            if self._window:
                self._window.close()
                self._window = None
