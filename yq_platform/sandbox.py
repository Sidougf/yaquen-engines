"""Runs one engine job in its own process with a memory and a time limit.

A hostile file (ZIP or PDF that unpacks to gigabytes, endless parsing) can then only kill its own process: the service
stays up and the caller gets a clean error. One job at a time, because the free server has 512 MB.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import pickle
import resource
import threading
from collections.abc import Callable
from multiprocessing.connection import Connection
from typing import Any

MAX_RESULT = 80 * 1024 * 1024
_PRELOAD = ["api.jobs"]
_slot = threading.BoundedSemaphore(int(os.environ.get("ENGINE_JOBS", "1")))


class JobError(Exception):
    """``code`` is one of our own words, never text from the file."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Busy(Exception):
    pass


def _limits() -> tuple[int, float]:
    return int(os.environ.get("ENGINE_MEM_MB", "256")), float(os.environ.get("ENGINE_TIMEOUT_S", "80"))


def _child(conn: Connection, func: Callable[..., Any], args: tuple[Any, ...], mem_mb: int) -> None:
    try:
        with open("/proc/self/statm") as f:
            now = int(f.read().split()[0]) * os.sysconf("SC_PAGE_SIZE")
        cap = now + mem_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        out = ("ok", func(*args))
    except JobError as e:
        out = ("err", e.code)
    except MemoryError:
        out = ("err", "too_complex")
    except Exception:
        out = ("err", "unreadable_file")  # never the exception text: it can quote the document
    try:
        conn.send(out)
    except Exception:
        conn.send(("err", "too_complex"))
    conn.close()


def warm() -> None:
    """Start loading the engines in the background, so that the first file does not wait for them."""
    from multiprocessing import forkserver

    mp.get_context("forkserver").set_forkserver_preload(_PRELOAD)
    forkserver.ensure_running()


def run(func: Callable[..., Any], *args: Any) -> Any:
    """``func`` must be a top-level function. Raises JobError or Busy."""
    mem_mb, timeout = _limits()
    if not _slot.acquire(timeout=60):
        raise Busy
    try:
        ctx = mp.get_context("forkserver")
        ctx.set_forkserver_preload(_PRELOAD)
        mine, theirs = ctx.Pipe(duplex=False)
        p = ctx.Process(target=_child, args=(theirs, func, args, mem_mb), daemon=True)
        p.start()
        theirs.close()
        try:
            if not mine.poll(timeout):
                raise JobError("too_complex")
            status, value = pickle.loads(mine.recv_bytes(MAX_RESULT))  # noqa: S301 (our own child process)
        except (EOFError, OSError):  # killed by the kernel, crashed, or result over the cap
            raise JobError("too_complex") from None
        finally:
            mine.close()
            if p.is_alive():
                p.join(2)
            if p.is_alive():
                p.kill()
            p.join()
        if status == "err":
            raise JobError(value)
        return value
    finally:
        _slot.release()
