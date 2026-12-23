"""Trial, limit and billing state. The service keeps no state (Render free disk is wiped): production uses Google Apps
Script with a Google Sheet (gas/Code.gs), reached with an HMAC-signed POST. Only keyed hashes are ever sent or stored.

MemoryStore and gas/Code.gs follow the same rules; tests/test_store_rules.py and gas/test/harness.js check both."""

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
MAX_GIVES = 2
DOC_WINDOW_S = 86400
Rule = tuple[str, int, int]  # (key, max, window in seconds)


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


class PlanOver(Exception):
    def __init__(self, used: int, max_: int) -> None:
        super().__init__("plan_used_up")
        self.used = used
        self.max = max_


class Revoked(Exception):
    pass


class StoreError(RuntimeError):
    """The store did not answer. Callers refuse the request: never let it through uncounted."""


class Store(Protocol):
    def take(self, engine: str, subject: str, device: str, doc: str, use: str) -> TakeResult: ...
    def void(self, engine: str, subject: str, use: str) -> None: ...
    def give_back(self, engine: str, subject: str, ticket_id: str) -> bool: ...
    def hit(self, rules: list[Rule]) -> int: ...
    def charge(self, lid: str, keys: list[str], n: int, max_: int) -> int: ...
    def activate(self, lid: str, keys: list[str], device: str, max_: int) -> bool: ...
    def event_done(self, event_id: str) -> bool: ...
    def record_event(self, event_id: str) -> None: ...
    def revoke(self, key: str, note: str) -> None: ...


class MemoryStore:
    """Single-process store for tests, local runs and on-premise copies."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.uses: list[dict[str, Any]] = []  # state: 0 counted, 1 given back by the user, 2 voided (our failure)
        self.counters: dict[str, tuple[float, int]] = {}
        self.plans: dict[str, int] = {}
        self.devices: dict[str, set[str]] = {}
        self.events: set[str] = set()
        self.revocations: set[str] = set()

    def used(self, engine: str) -> int:
        return sum(1 for u in self.uses if u["engine"] == engine and u["state"] == 0)

    def take(self, engine: str, subject: str, device: str, doc: str, use: str) -> TakeResult:
        lim = TRIAL_LIMITS[engine]
        now = time.time()
        with self._lock:
            live = [u for u in self.uses if u["engine"] == engine and u["state"] == 0 and now - u["ts"] < lim["per"]]
            used = max(sum(u["subject"] == subject for u in live), sum(u["device"] == device for u in live))
            if doc and any(u["subject"] == subject and u["doc"] == doc and now - u["ts"] < DOC_WINDOW_S for u in live):
                return TakeResult(False, used, lim["max"])
            if used >= lim["max"]:
                raise TrialOver(used, lim["max"])
            self.uses.append({"engine": engine, "subject": subject, "device": device, "doc": doc, "ts": now, "ref": use, "state": 0})
            return TakeResult(True, used + 1, lim["max"])

    def void(self, engine: str, subject: str, use: str) -> None:
        with self._lock:
            for u in self.uses:
                if u["engine"] == engine and u["subject"] == subject and u["ref"] == use and u["state"] == 0:
                    u["state"] = 2

    def give_back(self, engine: str, subject: str, ticket_id: str) -> bool:
        with self._lock:
            mine = [u for u in self.uses if u["engine"] == engine and u["subject"] == subject]
            live = [u for u in mine if u["state"] == 0]
            if not live or sum(u["state"] == 1 for u in mine) >= MAX_GIVES or any(u["state"] == 1 and u["ref"] == ticket_id for u in mine):
                return False
            live[-1].update(ref=ticket_id, state=1)
            return True

    def hit(self, rules: list[Rule]) -> int:
        now = time.time()
        with self._lock:
            rows = []
            for key, max_, per in rules:
                end, n = self.counters.get(key, (0.0, 0))
                if end <= now:
                    end, n = now + per, 0
                if n >= max_:
                    return max(1, int(end - now))
                rows.append((key, end, n + 1))
            for key, end, n in rows:
                self.counters[key] = (end, n)
            return 0

    def charge(self, lid: str, keys: list[str], n: int, max_: int) -> int:
        with self._lock:
            used = self.plans.get(lid, 0)
            if n >= 0:  # a negative n gives units back
                self._not_revoked(keys)
            if max_ and n >= 0 and used + max(n, 1) > max_:  # n = 0 asks: is anything left?
                raise PlanOver(used, max_)
            self.plans[lid] = max(0, used + n)
            return self.plans[lid]

    def _not_revoked(self, keys: list[str]) -> None:
        if self.revocations.intersection(keys):
            raise Revoked

    def activate(self, lid: str, keys: list[str], device: str, max_: int) -> bool:
        with self._lock:
            self._not_revoked(keys)
            devs = self.devices.setdefault(lid, set())
            if device not in devs and len(devs) >= max_:
                return False
            devs.add(device)
            return True

    def event_done(self, event_id: str) -> bool:
        return event_id in self.events

    def record_event(self, event_id: str) -> None:
        self.events.add(event_id)

    def revoke(self, key: str, note: str) -> None:
        self.revocations.add(key)


class GasStore:
    """Google Apps Script web app (gas/Code.gs). Body is JSON; query ``sig`` = HMAC-SHA256(secret, ts + "." + body).
    The secret itself never travels."""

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
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 (fixed https URL from config)
                out: dict[str, Any] = json.loads(r.read())
        except (OSError, ValueError):
            raise StoreError("store_unavailable") from None
        err = out.get("error")
        if err == "trial_over":
            raise TrialOver(int(out["used"]), int(out["max"]))
        if err == "plan_used_up":
            raise PlanOver(int(out["used"]), int(out["max"]))
        if err == "revoked":
            raise Revoked
        if err:
            raise StoreError("store_error")
        return out

    def take(self, engine: str, subject: str, device: str, doc: str, use: str) -> TakeResult:
        lim = TRIAL_LIMITS[engine]
        o = self._call("take", engine=engine, subject=subject, device=device, doc=doc, use=use, max=lim["max"], per=lim["per"])
        return TakeResult(bool(o["counted"]), int(o["used"]), int(o["max"]))

    def void(self, engine: str, subject: str, use: str) -> None:
        self._call("void", engine=engine, subject=subject, use=use)

    def give_back(self, engine: str, subject: str, ticket_id: str) -> bool:
        return bool(self._call("give", engine=engine, subject=subject, ticket=ticket_id)["ok"])

    def hit(self, rules: list[Rule]) -> int:
        return int(self._call("hit", rules=[list(r) for r in rules])["wait"])

    def charge(self, lid: str, keys: list[str], n: int, max_: int) -> int:
        return int(self._call("charge", lid=lid, keys=keys, n=n, max=max_)["used"])

    def activate(self, lid: str, keys: list[str], device: str, max_: int) -> bool:
        return bool(self._call("activate", lid=lid, keys=keys, device=device, max=max_)["ok"])

    def event_done(self, event_id: str) -> bool:
        return bool(self._call("event_done", id=event_id)["seen"])

    def record_event(self, event_id: str) -> None:
        self._call("event", id=event_id)

    def revoke(self, key: str, note: str) -> None:
        self._call("revoke", lid=key, note=note)
