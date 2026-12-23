"""Glyph outline rasterizer: fontTools-style pen -> polygons -> 1-bit bitmap (non-zero winding), numpy only."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

Bitmap = npt.NDArray[np.uint8]  # 0 = white, 1 = black; shape (height, width)


class PolygonPen:
    """Collects contours as point lists in pixel space. ``transform`` maps font units to pixels."""

    def __init__(self, scale: float, ox: float, oy: float, steps: int = 6) -> None:
        self.scale = scale
        self.ox = ox
        self.oy = oy
        self.steps = steps
        self.contours: list[list[tuple[float, float]]] = []
        self._cur: list[tuple[float, float]] = []
        self._last = (0.0, 0.0)

    def _p(self, x: float, y: float) -> tuple[float, float]:
        return (self.ox + x * self.scale, self.oy - y * self.scale)

    def moveTo(self, pt: tuple[float, float]) -> None:  # noqa: N802 (pen protocol)
        if self._cur:
            self.contours.append(self._cur)
        self._last = pt
        self._cur = [self._p(*pt)]

    def lineTo(self, pt: tuple[float, float]) -> None:  # noqa: N802
        self._last = pt
        self._cur.append(self._p(*pt))

    def qCurveTo(self, *pts: tuple[float, float]) -> None:  # noqa: N802
        # TrueType quadratic spline with implied on-curve points
        p0 = self._last
        offs = list(pts[:-1])
        end = pts[-1]
        for k, c in enumerate(offs):
            nxt = end if k == len(offs) - 1 else ((c[0] + offs[k + 1][0]) / 2, (c[1] + offs[k + 1][1]) / 2)
            for s in range(1, self.steps + 1):
                t = s / self.steps
                x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * nxt[0]
                y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * nxt[1]
                self._cur.append(self._p(x, y))
            p0 = nxt
        self._last = end

    def curveTo(self, *pts: tuple[float, float]) -> None:  # noqa: N802
        p0 = self._last
        c1, c2, end = pts[-3], pts[-2], pts[-1]
        for s in range(1, self.steps + 1):
            t = s / self.steps
            mt = 1 - t
            x = mt**3 * p0[0] + 3 * mt * mt * t * c1[0] + 3 * mt * t * t * c2[0] + t**3 * end[0]
            y = mt**3 * p0[1] + 3 * mt * mt * t * c1[1] + 3 * mt * t * t * c2[1] + t**3 * end[1]
            self._cur.append(self._p(x, y))
        self._last = end

    def closePath(self) -> None:  # noqa: N802
        if self._cur:
            self.contours.append(self._cur)
        self._cur = []

    endPath = closePath  # noqa: N815


def fill(bitmap: Bitmap, contours: list[list[tuple[float, float]]]) -> None:
    """Fill contours into ``bitmap`` with the non-zero winding rule, sampling pixel centres."""
    h, w = bitmap.shape
    edges: list[tuple[float, float, float, float, int]] = []
    for c in contours:
        n = len(c)
        if n < 3:
            continue
        for k in range(n):
            x0, y0 = c[k]
            x1, y1 = c[(k + 1) % n]
            if y0 == y1:
                continue
            d = 1 if y1 > y0 else -1
            if y0 > y1:
                x0, y0, x1, y1 = x1, y1, x0, y0
            edges.append((x0, y0, x1, y1, d))
    if not edges:
        return
    e = np.array(edges, dtype=np.float64)
    ymin = max(0, int(np.floor(e[:, 1].min())))
    ymax = min(h - 1, int(np.ceil(e[:, 3].max())))
    for row in range(ymin, ymax + 1):
        yc = row + 0.5
        act = e[(e[:, 1] <= yc) & (e[:, 3] > yc)]
        if act.shape[0] == 0:
            continue
        xs = act[:, 0] + (yc - act[:, 1]) * (act[:, 2] - act[:, 0]) / (act[:, 3] - act[:, 1])
        order = np.argsort(xs)
        xs = xs[order]
        ds = act[order, 4]
        wind = 0
        for k in range(len(xs) - 1):
            wind += int(ds[k])
            if wind != 0:
                a = max(0, int(np.ceil(xs[k] - 0.5)))
                b = min(w, int(np.floor(xs[k + 1] - 0.5)) + 1)
                if b > a:
                    bitmap[row, a:b] = 1


def blank(width: int, height: int) -> Bitmap:
    return np.zeros((height, width), dtype=np.uint8)


def to_png(bitmap: Bitmap) -> bytes:
    import io

    from PIL import Image

    img = Image.fromarray(((1 - bitmap) * 255).astype(np.uint8), mode="L")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
