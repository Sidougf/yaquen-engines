"""Trial and billing state. The service keeps no state (Render free disk is wiped): production uses Google Apps Script
with a Google Sheet (gas/Code.gs), reached with an HMAC-signed POST. Only keyed hashes are ever sent or stored."""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

# Trial limits per engine (ops/PLAN.md). "per" is the counting window in seconds.
TRIAL_LIMITS: dict[str, dict[str, int]] = {
    "office": {"max": 3, "per": 10 * 365 * 86400},
    "pdf": {"max": 3, "per": 10 * 365 * 86400},
    "pii": {"max": 50, "per": 86400},
    "receipt": {"max": 30, "per": 86400},
}


@dataclass
class TakeResult:
    counted: bool
    used: int
    max: int

    @property
    def left(self) -> int:
        return max(0, self.max - self.used)


class TrialOver(Exception):
    def __init__(self, used: int, max_: int) -> None:
        super().__init__("trial_over")
        self.used = used
        self.max = max_


class Store(Protocol):
    def take(self, engine: str, subject: str, device: str, doc: str) -> TakeResult: ...
    def give_back(self, engine: str, subject: str, ticket_id: str) -> bool: ...
    def seen_event(self, event_id: str) -> bool: ...
    def revoked(self, lid: str) -> bool: ...


class MemoryStore:
    """Single-process store for tests and local runs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.counts: dict[tuple[str, str], list[float]] = {}
        self.devices: dict[tuple[str, str], list[float]] = {}
        self.docs: dict[tuple[str, str, str], float] = {}
        self.given: set[str] = set()
        self.gives: dict[tuple[str, str], int] = {}
        self.events: set[str] = set()
        self.revocations: set[str] = set()

    def take(self, engine: str, subject: str, device: str, doc: str) -> TakeResult:
        lim = TRIAL_LIMITS[engine]
        now = time.time()
        with self._lock:
            used_s = [t for t in self.counts.get((engine, subject), []) if now - t < lim["per"]]
            used_d = [t for t in self.devices.get((engine, device), []) if now - t < lim["per"]]
            used = max(len(used_s), len(used_d))
            if doc and now - self.docs.get((engine, subject, doc), 0) < 86400:
                return TakeResult(False, used, lim["max"])
            if used >= lim["max"]:
                raise TrialOver(used, lim["max"])
            used_s.append(now)
            used_d.append(now)
            self.counts[(engine, subject)] = used_s
            self.devices[(engine, device)] = used_d
            if doc:
                self.docs[(engine, subject, doc)] = now
            return TakeResult(True, used + 1, lim["max"])

    def give_back(self, engine: str, subject: str, ticket_id: str) -> bool:
        with self._lock:
            if ticket_id in self.given or self.gives.get((engine, subject), 0) >= 2:
                return False
            lst = self.counts.get((engine, subject), [])
            if not lst:
                return False
            lst.pop()
            self.given.add(ticket_id)
            self.gives[(engine, subject)] = self.gives.get((engine, subject), 0) + 1
            return True

    def seen_event(self, event_id: str) -> bool:
        with self._lock:
            if event_id in self.events:
                return True
            self.events.add(event_id)
            return False

    def revoked(self, lid: str) -> bool:
        return lid in self.revocations


class GasStore:
    """Google Apps Script web app (gas/Code.gs). Body is JSON; header X-Yq-Sig = HMAC-SHA256(secret, ts + "." + body)."""

    def __init__(self, url: str, secret: str, timeout: float = 15.0) -> None:
        self.url = url
        self.secret = secret.encode()
        self.timeout = timeout

    def _call(self, action: str, **kw: Any) -> dict[str, Any]:
        ts = str(int(time.time()))
        body = json.dumps({"action": action, "ts": ts, **kw}, separators=(",", ":")).encode()
        sig = hmac.new(self.secret, ts.encode() + b"." + body, hashlib.sha256).hexdigest()
        # Apps Script cannot read request headers, so the signature travels as a query parameter (no user data in it).
        req = urllib.request.Request(
            f"{self.url}?sig={sig}", data=body, headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 (fixed https URL from config)
            out: dict[str, Any] = json.loads(r.read())
        if out.get("error") == "trial_over":
            raise TrialOver(int(out["used"]), int(out["max"]))
        if "error" in out:
            raise RuntimeError("store_error")
        return out

    def take(self, engine: str, subject: str, device: str, doc: str) -> TakeResult:
        lim = TRIAL_LIMITS[engine]
        o = self._call("take", engine=engine, subject=subject, device=device, doc=doc, max=lim["max"], per=lim["per"])
        return TakeResult(bool(o["counted"]), int(o["used"]), int(o["max"]))

    def give_back(self, engine: str, subject: str, ticket_id: str) -> bool:
        return bool(self._call("give", engine=engine, subject=subject, ticket=ticket_id)["ok"])

    def seen_event(self, event_id: str) -> bool:
        return bool(self._call("event", id=event_id)["seen"])

    def revoked(self, lid: str) -> bool:
        return bool(self._call("revoked", lid=lid)["revoked"])
