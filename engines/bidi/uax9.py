"""Unicode Bidirectional Algorithm (UAX #9), written for this project.

Written from the specification (https://www.unicode.org/reports/tr9/), rules P2-P3, X1-X10, W1-W7, N0-N2, I1-I2, L1-L2.
Character classes come from Python's ``unicodedata`` (its Unicode version is checked by the tests against the official
BidiCharacterTest.txt of the same version). No third-party bidi library is used: the usual ones are LGPL.

Public API:
    resolve(text, direction) -> Paragraph (levels per character, paragraph level, removed characters)
    visual_order(paragraph, start, end) -> list of logical indices in visual order for one line (L1 + L2)
    reorder(text, direction) -> the line as displayed, left to right (mirrored brackets are NOT substituted: shaping
    engines such as HarfBuzz mirror glyphs themselves; use ``reorder_mirrored`` to get mirrored code points)
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from .brackets import BRACKETS

MAX_DEPTH = 125

LTR = 0
RTL = 1
AUTO = 2

_STRONG = {"L", "R", "AL"}
_EMBED = {"RLE", "LRE", "RLO", "LRO"}
_ISOLATE_INIT = {"RLI", "LRI", "FSI"}
_REMOVED = {"RLE", "LRE", "RLO", "LRO", "PDF", "BN"}
_NI = {"B", "S", "WS", "ON", "FSI", "LRI", "RLI", "PDI"}

# U+2329/U+232A are canonically equivalent to U+3008/U+3009 (BD16 note).
_CANON = {0x2329: 0x3008, 0x232A: 0x3009}


def bidi_class(ch: str) -> str:
    cls = unicodedata.bidirectional(ch)
    if cls:
        return cls
    # Unassigned code points: default values of DerivedBidiClass.txt for the main RTL blocks, else L.
    cp = ord(ch)
    if 0x0590 <= cp <= 0x05FF or 0x07C0 <= cp <= 0x085F or 0xFB1D <= cp <= 0xFB4F or 0x10800 <= cp <= 0x10FFF:
        return "R"
    if 0x0600 <= cp <= 0x07BF or 0x0860 <= cp <= 0x08FF or 0xFB50 <= cp <= 0xFDCF or 0xFDF0 <= cp <= 0xFDFF:
        return "AL"
    if 0xFE70 <= cp <= 0xFEFF:
        return "AL"
    return "L"


@dataclass
class Paragraph:
    text: str
    level: int
    levels: list[int]
    original: list[str]
    removed: list[bool] = field(default_factory=list)


def _first_strong(types: list[str], start: int, end: int, matching_pdi: list[int]) -> str | None:
    i = start
    while i < end:
        t = types[i]
        if t in ("L",):
            return "L"
        if t in ("R", "AL"):
            return "R"
        if t in _ISOLATE_INIT:
            j = matching_pdi[i]
            if j < 0:
                return None
            i = j
        elif t == "B":
            return None
        i += 1
    return None


def _matching_pdis(types: list[str]) -> list[int]:
    n = len(types)
    match = [-1] * n
    stack: list[int] = []
    for i, t in enumerate(types):
        if t in _ISOLATE_INIT:
            stack.append(i)
        elif t == "PDI":
            if stack:
                match[stack.pop()] = i
        elif t == "B":
            stack.clear()
    return match


def resolve(text: str, direction: int = AUTO) -> Paragraph:
    """Resolve embedding levels for one paragraph (``text`` must not contain a paragraph separator except at its end)."""
    original = [bidi_class(c) for c in text]
    types = list(original)
    n = len(types)
    matching_pdi = _matching_pdis(types)

    if direction == AUTO:
        fs = _first_strong(types, 0, n, matching_pdi)
        para = 1 if fs == "R" else 0
    else:
        para = 1 if direction == RTL else 0

    # X1-X8
    levels = [para] * n
    stack: list[tuple[int, str | None, bool]] = [(para, None, False)]
    overflow_isolate = 0
    overflow_embed = 0
    valid_isolate = 0
    for i in range(n):
        t = original[i]
        cur, override, _iso = stack[-1]
        if t in _EMBED:
            rtl = t in ("RLE", "RLO")
            new = (cur + 1) | 1 if rtl else (cur + 2) & ~1
            levels[i] = cur
            if new <= MAX_DEPTH and overflow_isolate == 0 and overflow_embed == 0:
                ov = "R" if t == "RLO" else "L" if t == "LRO" else None
                stack.append((new, ov, False))
            elif overflow_isolate == 0:
                overflow_embed += 1
        elif t in _ISOLATE_INIT:
            levels[i] = cur
            if override:
                types[i] = override
            if t == "FSI":
                end = matching_pdi[i] if matching_pdi[i] >= 0 else n
                rtl = _first_strong(original, i + 1, end, matching_pdi) == "R"
            else:
                rtl = t == "RLI"
            new = (cur + 1) | 1 if rtl else (cur + 2) & ~1
            if new <= MAX_DEPTH and overflow_isolate == 0 and overflow_embed == 0:
                valid_isolate += 1
                stack.append((new, None, True))
            else:
                overflow_isolate += 1
        elif t == "PDI":
            if overflow_isolate > 0:
                overflow_isolate -= 1
            elif valid_isolate == 0:
                pass
            else:
                overflow_embed = 0
                while not stack[-1][2]:
                    stack.pop()
                stack.pop()
                valid_isolate -= 1
            cur, override, _iso = stack[-1]
            levels[i] = cur
            if override:
                types[i] = override
        elif t == "PDF":
            if overflow_isolate > 0:
                pass
            elif overflow_embed > 0:
                overflow_embed -= 1
            elif not stack[-1][2] and len(stack) >= 2:
                stack.pop()
            levels[i] = cur
        elif t == "B":
            levels[i] = para
        elif t == "BN":
            levels[i] = cur
        else:
            levels[i] = cur
            if override:
                types[i] = override

    removed = [original[i] in _REMOVED for i in range(n)]
    kept = [i for i in range(n) if not removed[i]]

    # X10: level runs, then isolating run sequences
    runs: list[list[int]] = []
    for i in kept:
        if runs and levels[runs[-1][-1]] == levels[i]:
            runs[-1].append(i)
        else:
            runs.append([i])
    run_of_start = {r[0]: k for k, r in enumerate(runs)}
    sequences: list[list[int]] = []
    for r in runs:
        first = r[0]
        if original[first] == "PDI" and any(matching_pdi[j] == first for j in range(first)):
            continue  # continues an earlier sequence
        seq = list(r)
        while True:
            last = seq[-1]
            if original[last] in _ISOLATE_INIT and matching_pdi[last] >= 0:
                nxt = run_of_start.get(matching_pdi[last])
                if nxt is None:
                    # matching PDI was removed? (cannot be: PDI is never removed) -> stop
                    break
                seq.extend(runs[nxt])
            else:
                break
        sequences.append(seq)

    pos_in_kept = {idx: p for p, idx in enumerate(kept)}
    embedding = list(levels)  # X10 compares embedding levels, before I1/I2 change them
    for seq in sequences:
        _resolve_sequence(seq, text, types, original, levels, embedding, para, kept, pos_in_kept)

    # removed characters: give them the level of the preceding character (for display only; tests ignore them)
    for i in range(n):
        if removed[i]:
            levels[i] = levels[i - 1] if i > 0 else para
    return Paragraph(text=text, level=para, levels=levels, original=original, removed=removed)


def _resolve_sequence(
    seq: list[int],
    text: str,
    types: list[str],
    original: list[str],
    levels: list[int],
    embedding: list[int],
    para: int,
    kept: list[int],
    pos_in_kept: dict[int, int],
) -> None:
    lvl = embedding[seq[0]]
    first_p = pos_in_kept[seq[0]]
    prev_level = embedding[kept[first_p - 1]] if first_p > 0 else para
    last = seq[-1]
    last_p = pos_in_kept[last]
    if original[last] in _ISOLATE_INIT:
        next_level = para
    else:
        next_level = embedding[kept[last_p + 1]] if last_p + 1 < len(kept) else para
    sos = "R" if max(prev_level, lvl) % 2 else "L"
    eos = "R" if max(next_level, embedding[last]) % 2 else "L"
    t = [types[i] for i in seq]
    m = len(t)

    # W1
    for k in range(m):
        if t[k] == "NSM":
            if k == 0:
                t[k] = sos
            elif t[k - 1] in _ISOLATE_INIT or t[k - 1] == "PDI":
                t[k] = "ON"
            else:
                t[k] = t[k - 1]
    # W2
    last_strong = sos
    for k in range(m):
        if t[k] in _STRONG:
            last_strong = t[k]
        elif t[k] == "EN" and last_strong == "AL":
            t[k] = "AN"
    # W3
    for k in range(m):
        if t[k] == "AL":
            t[k] = "R"
    # W4
    for k in range(1, m - 1):
        if t[k] == "ES" and t[k - 1] == "EN" and t[k + 1] == "EN":
            t[k] = "EN"
        elif t[k] == "CS":
            if t[k - 1] == "EN" and t[k + 1] == "EN":
                t[k] = "EN"
            elif t[k - 1] == "AN" and t[k + 1] == "AN":
                t[k] = "AN"
    # W5
    k = 0
    while k < m:
        if t[k] == "ET":
            j = k
            while j < m and t[j] == "ET":
                j += 1
            if (k > 0 and t[k - 1] == "EN") or (j < m and t[j] == "EN"):
                for q in range(k, j):
                    t[q] = "EN"
            k = j
        else:
            k += 1
    # W6
    for k in range(m):
        if t[k] in ("ES", "ET", "CS"):
            t[k] = "ON"
    # W7
    last_strong = sos
    for k in range(m):
        if t[k] in ("L", "R"):
            last_strong = t[k]
        elif t[k] == "EN" and last_strong == "L":
            t[k] = "L"

    # N0: paired brackets
    e = "R" if lvl % 2 else "L"
    pairs: list[tuple[int, int]] = []
    bstack: list[tuple[int, int]] = []  # (closing code point expected, position)
    overflow = False
    for k in range(m):
        if t[k] != "ON":
            continue
        cp = ord(text[seq[k]])
        cp = _CANON.get(cp, cp)
        info = BRACKETS.get(cp)
        if info is None:
            continue
        pair, kind = info
        pair = _CANON.get(pair, pair)
        if kind == "o":
            if len(bstack) >= 63:
                overflow = True
                break
            bstack.append((pair, k))
        else:
            for s in range(len(bstack) - 1, -1, -1):
                if bstack[s][0] == cp:
                    pairs.append((bstack[s][1], k))
                    del bstack[s:]
                    break
    if overflow:
        pairs = []
    pairs.sort()

    def strong_dir(x: str) -> str | None:
        if x == "L":
            return "L"
        if x in ("R", "EN", "AN"):
            return "R"
        return None

    for o, c in pairs:
        found_e = False
        found_opp = False
        for k in range(o + 1, c):
            d = strong_dir(t[k])
            if d is None:
                continue
            if d == e:
                found_e = True
                break
            found_opp = True
        new: str | None = None
        if found_e:
            new = e
        elif found_opp:
            prev = sos
            for k in range(o - 1, -1, -1):
                d = strong_dir(t[k])
                if d is not None:
                    prev = d
                    break
            new = prev if prev != e else e
        if new is not None:
            t[o] = new
            t[c] = new
            for b in (o, c):
                k = b + 1
                while k < m and original[seq[k]] == "NSM":
                    t[k] = new
                    k += 1

    # N1, N2
    k = 0
    while k < m:
        if t[k] in _NI:
            j = k
            while j < m and t[j] in _NI:
                j += 1
            before = sos if k == 0 else ("R" if t[k - 1] in ("R", "EN", "AN") else t[k - 1])
            after = eos if j == m else ("R" if t[j] in ("R", "EN", "AN") else t[j])
            fill = before if before == after else e
            for q in range(k, j):
                t[q] = fill
            k = j
        else:
            k += 1

    # I1, I2
    for k in range(m):
        i = seq[k]
        if levels[i] % 2 == 0:
            if t[k] == "R":
                levels[i] += 1
            elif t[k] in ("AN", "EN"):
                levels[i] += 2
        elif t[k] in ("L", "EN", "AN"):
            levels[i] += 1
        types[i] = t[k]


def line_levels(p: Paragraph, start: int, end: int) -> list[int]:
    """L1 for the line [start, end): returns levels (removed characters keep a level but are skipped by callers)."""
    lv = p.levels[start:end]
    orig = p.original[start:end]
    n = len(lv)
    trailing = True
    for k in range(n - 1, -1, -1):
        o = orig[k]
        if o in ("S", "B"):
            lv[k] = p.level
            trailing = True
        elif o in ("WS", "FSI", "LRI", "RLI", "PDI") or o in _REMOVED:
            if trailing:
                lv[k] = p.level
        else:
            trailing = False
    return lv


def visual_order(p: Paragraph, start: int = 0, end: int | None = None) -> list[int]:
    """L2: logical indices of the line in visual (left to right) order, removed characters left out."""
    if end is None:
        end = len(p.text)
    lv = line_levels(p, start, end)
    idx = [start + k for k in range(len(lv)) if not p.removed[start + k]]
    lvls = [lv[i - start] for i in idx]
    if not idx:
        return []
    hi = max(lvls)
    low_odd = min((x for x in lvls if x % 2), default=hi + 1)
    for level in range(hi, low_odd - 1, -1):
        k = 0
        while k < len(idx):
            if lvls[k] >= level:
                j = k
                while j < len(idx) and lvls[j] >= level:
                    j += 1
                idx[k:j] = idx[k:j][::-1]
                lvls[k:j] = lvls[k:j][::-1]
                k = j
            else:
                k += 1
    return idx


def reorder(text: str, direction: int = AUTO) -> str:
    p = resolve(text, direction)
    return "".join(text[i] for i in visual_order(p))


def reorder_mirrored(text: str, direction: int = AUTO) -> str:
    p = resolve(text, direction)
    out = []
    for i in visual_order(p):
        ch = text[i]
        if p.levels[i] % 2 and unicodedata.mirrored(ch):
            info = BRACKETS.get(ord(ch))
            out.append(chr(info[0]) if info else ch)
        else:
            out.append(ch)
    return "".join(out)


def runs(p: Paragraph, start: int = 0, end: int | None = None) -> list[tuple[int, int, int]]:
    """Level runs of a line in visual order: (logical start, logical end, level). Removed characters are dropped."""
    if end is None:
        end = len(p.text)
    lv = line_levels(p, start, end)
    logical: list[tuple[int, int, int]] = []
    k = start
    while k < end:
        if p.removed[k]:
            k += 1
            continue
        j = k
        while j < end and (p.removed[j] or lv[j - start] == lv[k - start]):
            j += 1
        logical.append((k, j, lv[k - start]))
        k = j
    if not logical:
        return []
    lvls = [r[2] for r in logical]
    order = list(range(len(logical)))
    hi = max(lvls)
    low_odd = min((x for x in lvls if x % 2), default=hi + 1)
    for level in range(hi, low_odd - 1, -1):
        k = 0
        while k < len(order):
            if lvls[order[k]] >= level:
                j = k
                while j < len(order) and lvls[order[j]] >= level:
                    j += 1
                order[k:j] = order[k:j][::-1]
                k = j
            else:
                k += 1
    return [logical[o] for o in order]
