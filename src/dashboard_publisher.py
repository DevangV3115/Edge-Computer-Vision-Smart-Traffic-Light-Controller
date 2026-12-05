"""Copy this file into the existing laptop project. Standard library only.

Call update_counts on frames, and signal_changed after successful MQTT phase
commands. All network I/O happens on one daemon thread.
"""
import json
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from numbers import Integral, Real
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import (HTTPRedirectHandler, Request, build_opener)

LOG = logging.getLogger(__name__)
LANES = ("north", "south", "east", "west")
PHASES = ("GREEN", "YELLOW", "ALL_RED")

def utc_iso():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

def normalize_lane(value):
    if isinstance(value, Integral) and not isinstance(value, bool):
        if 1 <= value <= 4:
            return LANES[value - 1]
    if isinstance(value, str):
        key = " ".join(value.strip().lower().split())
        for i, lane in enumerate(LANES, 1):
            if key in (lane, str(i), f"lane {i}", f"lane {i} - {lane}",
                       f"lane {i}-{lane}"):
                return lane
    raise ValueError(f"Unknown lane: {value!r}")

def normalize_counts(counts):
    result = {}
    for key, val in counts.items():
        lane = normalize_lane(key)
        if lane in result:
            raise ValueError(f"Duplicate lane: {lane}")
        if isinstance(val, bool) or not isinstance(val, Integral) or val < 0:
            raise ValueError(f"Invalid vehicle count for {lane}")
        result[lane] = int(val)
    if set(result) != set(LANES):
        raise ValueError("All four lane counts are required")
    return result

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward the bearer token to a redirected URL.
        return None

class DashboardPublisher:
    def __init__(self, base_url, token, *, interval=1.0, timeout=2.0,
                 queue_limit=100, transport=None):
        url = urlsplit(base_url.strip())
        local = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or url.path not in ("", "/")
                or not (url.scheme == "https" or (url.scheme == "http" and local))):
            raise ValueError("DASHBOARD_URL must be an HTTPS origin (HTTP allowed on loopback)")
        if not token or not token.isascii() or any(c.isspace() for c in token):
            raise ValueError("DASHBOARD_TOKEN must be nonempty ASCII without whitespace")
        if interval <= 0 or timeout <= 0 or queue_limit < 1:
            raise ValueError("Invalid publisher timing or queue limit")
        self._endpoint = base_url.strip().rstrip("/") + "/api/telemetry"
        self._token = token
        self._interval = interval
        self._timeout = timeout
        self._opener = build_opener(NoRedirect())
        self._transport = transport or self._post
        self._cv = threading.Condition()
        self._events = deque(maxlen=queue_limit)
        self._counts = None
        self._phase = None
        self._latest = None
        self._revision = 0
        self._sent_revision = 0
        self._closed = False
        self._dropped = 0
        self._thread = threading.Thread(target=self._run, name="dashboard-publisher", daemon=True)
        self._thread.start()

    @classmethod
    def from_env(cls):
        url = os.getenv("DASHBOARD_URL", "").strip()
        token = os.getenv("DASHBOARD_TOKEN", "")
        if not url or not token:
            LOG.warning("Dashboard publishing disabled: configure DASHBOARD_URL and DASHBOARD_TOKEN")
            return None
        try:
            return cls(url, token)
        except Exception:
            LOG.warning("Dashboard publishing disabled: invalid configuration")
            return None

    def _snapshot_locked(self, observed_at):
        self._revision += 1
        self._latest = (
            self._revision,
            {"lane_counts": dict(self._counts), **self._phase,
             "observed_at": observed_at},
        )
        return self._latest

    def _queue_locked(self, snapshot):
        if len(self._events) == self._events.maxlen:
            self._dropped += 1
        self._events.append(snapshot)

    def update_counts(self, lane_counts):
        """Cheap, non-networking call on each completed detection frame."""
        try:
            counts = normalize_counts(lane_counts)
        except (TypeError, ValueError, AttributeError):
            return False
        with self._cv:
            if self._closed:
                return False
            first_counts = self._counts is None
            self._counts = counts
            if self._phase is not None:
                snapshot = self._snapshot_locked(utc_iso())
                if first_counts:
                    self._queue_locked(snapshot)
                self._cv.notify()
        return True

    def signal_changed(self, active_lane, phase, duration_seconds, *,
                       lane_counts=None, force_new_phase=False):
        """Call immediately after a successful MQTT command for a phase.

        Repeated identical commands keep the original start time; force_new_phase
        explicitly identifies a new interval with an identical signature.
        """
        try:
            normalized = str(phase).strip().upper()
            if normalized not in PHASES:
                raise ValueError("Unknown phase")
            lane = None if normalized == "ALL_RED" else normalize_lane(active_lane)
            if (isinstance(duration_seconds, bool) or not isinstance(duration_seconds, Real)
                    or not 0 <= duration_seconds <= 86400):
                raise ValueError("Invalid duration")
            duration = float(duration_seconds)
            counts = None if lane_counts is None else normalize_counts(lane_counts)
        except (TypeError, ValueError, AttributeError):
            return False
        signature = (lane, normalized, duration)
        with self._cv:
            if self._closed:
                return False
            if counts is not None:
                self._counts = counts
            old = self._phase
            if old and signature == (old["active_lane"], old["phase"],
                                     old["phase_duration_seconds"]) and not force_new_phase:
                return True
            started = utc_iso()
            self._phase = {"active_lane": lane, "phase": normalized,
                           "phase_duration_seconds": duration, "phase_started_at": started}
            if self._counts is not None:
                self._queue_locked(self._snapshot_locked(started))
                self._cv.notify()
        return True

    def _post(self, payload):
        request = Request(self._endpoint, data=json.dumps(payload).encode("utf-8"),
                          headers={"Content-Type": "application/json",
                                   "Authorization": "Bearer " + self._token},
                          method="POST")
        with self._opener.open(request, timeout=self._timeout) as response:
            # A 2xx response is sufficient; no response body is needed.
            return 200 <= response.status < 300

    def _run(self):
        next_periodic = 0.0
        retry_at = 0.0
        backoff = 0.5
        while True:
            with self._cv:
                while True:
                    if self._closed:
                        return
                    current = time.monotonic()
                    if current < retry_at:
                        self._cv.wait(retry_at - current)
                        continue
                    if self._events:
                        entry = self._events[0]
                        event = True
                        break
                    if self._latest and self._latest[0] > self._sent_revision:
                        if current >= next_periodic:
                            entry = self._latest
                            event = False
                            break
                        self._cv.wait(next_periodic - current)
                    else:
                        self._cv.wait()
                dropped = self._dropped
                self._dropped = 0
            if dropped:
                LOG.warning("Dashboard queue overflow: discarded %d old phase updates", dropped)
            # Never hold the condition lock during I/O or logging.
            revision, payload = entry
            permanent = False
            try:
                success = bool(self._transport(payload))
            except HTTPError as exc:
                success = False
                permanent = 300 <= exc.code < 500 and exc.code not in (408, 425, 429)
                LOG.warning("Dashboard telemetry HTTP %s", exc.code)
                exc.close()
            except Exception:
                success = False
                LOG.warning("Dashboard telemetry unavailable; retrying in background")
            with self._cv:
                current = time.monotonic()
                if success or permanent:
                    if event and self._events and self._events[0][0] == revision:
                        self._events.popleft()
                    self._sent_revision = max(self._sent_revision, revision)
                    next_periodic = current + self._interval
                    # Avoid a rapid stream of requests on bad credentials/config.
                    retry_at = current + (self._interval if permanent else 0.0)
                    backoff = 0.5
                else:
                    retry_at = current + backoff
                    backoff = min(8.0, backoff * 2)

    def close(self, wait=0.0):
        """Stop scheduling new requests. No shutdown flush or controller delay."""
        with self._cv:
            self._closed = True
            self._cv.notify_all()
        if wait > 0:
            self._thread.join(timeout=wait)
