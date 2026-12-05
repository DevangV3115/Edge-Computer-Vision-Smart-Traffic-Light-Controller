"""Independent MQTT-to-HTTPS environmental relay; no traffic control changes."""
import json
import logging
import math
import os
import queue
import threading
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

import paho.mqtt.client as mqtt
from src.dashboard_publisher import NoRedirect

LOG = logging.getLogger(__name__)
TOPIC = "traffic/environment"

class EnvironmentRelay:
    def __init__(self, broker, url, token):
        self.endpoint = url.rstrip("/") + "/api/environment"
        self.token = token
        self.samples = queue.Queue(maxsize=1)
        self.stop = threading.Event()
        self.opener = build_opener(NoRedirect())
        # paho 1.x and 2.x support the legacy callback API.
        self.client = mqtt.Client(client_id="env-" + uuid.uuid4().hex[:12])
        self.client.on_connect = self._connected
        self.client.on_message = self._message
        self.client.connect_async(broker, 1883, keepalive=30)
        self.client.loop_start()
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.worker.start()

    @classmethod
    def from_env(cls, broker):
        url = os.getenv("DASHBOARD_URL", "").strip()
        token = os.getenv("DASHBOARD_TOKEN", "")
        try:
            u = urlsplit(url)
            if not token or not token.isascii() or any(c.isspace() for c in token):
                return None
            if (not u.hostname or u.username or u.password or u.query or u.fragment
                or u.path not in ("", "/") or not (u.scheme == "https" or
                    (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1")))):
                return None
            return cls(broker, url, token)
        except Exception:
            LOG.warning("Environment relay unavailable; traffic controller unaffected")
            return None

    def _connected(self, client, userdata, flags, rc):
        if rc == 0:
            client.subscribe(TOPIC, qos=0)

    def _message(self, client, userdata, message):
        if message.retain or self.stop.is_set():
            return
        try:
            data = json.loads(message.payload)
            t, h = data["temperature_c"], data["humidity_percent"]
            if isinstance(t, bool) or isinstance(h, bool):
                return
            if not isinstance(t, (int, float)) or not isinstance(h, (int, float)):
                return
            if not (math.isfinite(t) and math.isfinite(h) and -40 <= t <= 80 and 0 <= h <= 100):
                return
            sample = {"temperature_c": float(t), "humidity_percent": float(h),
                      "observed_at": datetime.now(timezone.utc).isoformat()}
        except (ValueError, TypeError, KeyError):
            return
        try:
            self.samples.put_nowait(sample)
        except queue.Full:
            try:
                self.samples.get_nowait()
            except queue.Empty:
                pass
            try:
                self.samples.put_nowait(sample)
            except queue.Full:
                pass

    def _run(self):
        while not self.stop.is_set():
            try:
                sample = self.samples.get(timeout=0.5)
            except queue.Empty:
                continue
            if self.stop.is_set():
                break
            try:
                request = Request(self.endpoint, data=json.dumps(sample).encode(),
                    headers={"Content-Type":"application/json", "Authorization":"Bearer " + self.token},
                    method="POST")
                with self.opener.open(request, timeout=2) as response:
                    pass
            except Exception:
                LOG.warning("Sensor dashboard upload failed; next sample will retry")

    def close(self):
        self.stop.set()
        try:
            self.client.disconnect()
            self.client.loop_stop()
        except Exception:
            LOG.warning("Sensor MQTT relay shutdown failed")
