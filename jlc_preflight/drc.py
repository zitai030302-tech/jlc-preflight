"""Conservative copper geometry checks for the preflight report.

The parser deliberately keeps a small, shared geometry model.  This module
uses that model for a quick spacing/annular-ring/drill-to-copper check.  It is
an advisory screen and is not a replacement for the EDA or JLC engineering
DRC.  Regions (normally copper pours) are skipped because a Gerber region
does not carry net/connectivity information and treating its boundary as a
trace produces many false positives.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from . import gerber as G


@dataclass
class _Shape:
    kind: str
    # segment x1,y1,x2,y2,width; flash x,y,w,h
    values: tuple[float, ...]


def _segment_point_distance(a: Sequence[float], b: Sequence[float],
                            p: Sequence[float]) -> float:
    x1, y1, x2, y2 = a[0], a[1], a[2], a[3]
    dx, dy = x2 - x1, y2 - y1
    if dx * dx + dy * dy <= 1e-18:
        return math.hypot(p[0] - x1, p[1] - y1)
    t = max(0.0, min(1.0, ((p[0] - x1) * dx + (p[1] - y1) * dy) /
                         (dx * dx + dy * dy)))
    return math.hypot(p[0] - (x1 + t * dx), p[1] - (y1 + t * dy))


def _orient(ax, ay, bx, by, cx, cy):
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(ax, ay, bx, by, cx, cy, eps=1e-9):
    return (min(ax, bx) - eps <= cx <= max(ax, bx) + eps and
            min(ay, by) - eps <= cy <= max(ay, by) + eps)


def _segments_intersect(a, b) -> bool:
    a1, a2, b1, b2 = a[:2], a[2:4], b[:2], b[2:4]
    o1 = _orient(*a1, *a2, *b1)
    o2 = _orient(*a1, *a2, *b2)
    o3 = _orient(*b1, *b2, *a1)
    o4 = _orient(*b1, *b2, *a2)
    eps = 1e-9
    if (o1 * o2 < -eps * eps and o3 * o4 < -eps * eps):
        return True
    return ((abs(o1) <= eps and _on_segment(*a1, *a2, *b1)) or
            (abs(o2) <= eps and _on_segment(*a1, *a2, *b2)) or
            (abs(o3) <= eps and _on_segment(*b1, *b2, *a1)) or
            (abs(o4) <= eps and _on_segment(*b1, *b2, *a2)))


def _segment_segment_distance(a: Sequence[float], b: Sequence[float]) -> float:
    if _segments_intersect(a, b):
        return 0.0
    return min(_segment_point_distance(b, a, a[:2]),
               _segment_point_distance(b, a, a[2:4]),
               _segment_point_distance(a, b, b[:2]),
               _segment_point_distance(a, b, b[2:4]))


def _point_rect_distance(x, y, rect):
    xmin, ymin, xmax, ymax = rect
    dx = max(xmin - x, 0.0, x - xmax)
    dy = max(ymin - y, 0.0, y - ymax)
    return math.hypot(dx, dy)


def _segment_rect_distance(segment: Sequence[float], rect) -> float:
    """Distance between a segment centreline and an axis-aligned rectangle."""
    xmin, ymin, xmax, ymax = rect
    edges = (
        (xmin, ymin, xmax, ymin),
        (xmax, ymin, xmax, ymax),
        (xmax, ymax, xmin, ymax),
        (xmin, ymax, xmin, ymin),
    )
    if any(_segments_intersect(segment, edge) for edge in edges):
        return 0.0
    endpoints = ((segment[0], segment[1]), (segment[2], segment[3]))
    corners = ((xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax))
    return min(
        *(_point_rect_distance(x, y, rect) for x, y in endpoints),
        *(_segment_point_distance(segment, segment, p) for p in corners),
    )


def _shape_distance(a: _Shape, b: _Shape) -> tuple[float, float, float]:
    """Return (edge distance, x, y) for two conservative shapes."""
    if a.kind == "seg" and b.kind == "seg":
        raw = _segment_segment_distance(a.values, b.values)
        x = (a.values[0] + a.values[2]) / 2
        y = (a.values[1] + a.values[3]) / 2
        return max(0.0, raw - a.values[4] / 2 - b.values[4] / 2), x, y
    if a.kind == "seg" and b.kind == "flash":
        x, y, w, h = b.values
        raw = _segment_rect_distance(
            a.values, (x - w / 2, y - h / 2, x + w / 2, y + h / 2))
        edge = max(0.0, raw - a.values[4] / 2)
        return edge, x, y
    if a.kind == "flash" and b.kind == "seg":
        d, x, y = _shape_distance(b, a)
        return d, x, y
    x1, y1, w1, h1 = a.values
    x2, y2, w2, h2 = b.values
    r1 = (x1 - w1 / 2, y1 - h1 / 2, x1 + w1 / 2, y1 + h1 / 2)
    r2 = (x2 - w2 / 2, y2 - h2 / 2, x2 + w2 / 2, y2 + h2 / 2)
    dx = max(r1[0] - r2[2], r2[0] - r1[2], 0.0)
    dy = max(r1[1] - r2[3], r2[1] - r1[3], 0.0)
    return math.hypot(dx, dy), (x1 + x2) / 2, (y1 + y2) / 2


def _shape_from_geometry(item) -> _Shape | None:
    if not item:
        return None
    if item[0] == "seg" and len(item) >= 6:
        return _Shape("seg", tuple(float(v) for v in item[1:6]))
    if item[0] == "flash" and len(item) >= 5:
        return _Shape("flash", tuple(float(v) for v in item[1:5]))
    return None


def _opening_shape_from_geometry(item) -> _Shape | None:
    """Return a conservative envelope for mask/paste openings.

    Filled Gerber regions are retained as polygons by the parser, while the
    lightweight distance model only understands rectangles and segments. For
    opening-only checks, use the region bounding box and disclose that this is
    an approximation. Copper spacing continues to skip regions because their
    net/connectivity is unknown.
    """
    shape = _shape_from_geometry(item)
    if shape is not None:
        return shape
    if item and item[0] == "region" and len(item) >= 2:
        try:
            points = [(float(p[0]), float(p[1])) for p in item[1] if len(p) >= 2]
        except (TypeError, ValueError, IndexError):
            return None
        if len(points) < 3:
            return None
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        if x1 <= x0 or y1 <= y0:
            return None
        return _Shape("flash", ((x0 + x1) / 2, (y0 + y1) / 2,
                                x1 - x0, y1 - y0))
    return None


def _shape_bbox(shape: _Shape, margin: float):
    if shape.kind == "seg":
        x1, y1, x2, y2, w = shape.values
        r = w / 2 + margin
        return min(x1, x2) - r, min(y1, y2) - r, max(x1, x2) + r, max(y1, y2) + r
    x, y, w, h = shape.values
    return x - w / 2 - margin, y - h / 2 - margin, x + w / 2 + margin, y + h / 2 + margin


_SPACING_RADIUS = 0.5
_GRID_CELL = 1.0
_MAX_CANDIDATE_PAIRS = 2_000_000
# Point-to-opening/pad checks have a separate budget.  These checks are
# advisory and a crowded layer can otherwise multiply drills by every
# aperture.  A fixed budget keeps CLI and browser runs responsive.
_MAX_POINT_CANDIDATES = 250_000
_MAX_ACUTE_PAIRS = 200_000
_MAX_CUTOUT_PAIRS = 200_000
_MAX_DFM_PAIRS = 200_000


def _point_grid(shapes: list[_Shape], margin: float = 0.0,
                max_entries: int = _MAX_POINT_CANDIDATES):
    """Index shape envelopes for point queries.

    The cell containing a point is sufficient because every shape is put in
    each cell touched by its expanded bounding box.  ``sampled`` is set when
    an unusually large envelope or index would exceed the explicit budget.
    """
    buckets: dict[tuple[int, int], list[int]] = {}
    entries = 0
    sampled = False
    for idx, shape in enumerate(shapes):
        xmin, ymin, xmax, ymax = _shape_bbox(shape, margin)
        ix0, iy0 = math.floor(xmin / _GRID_CELL), math.floor(ymin / _GRID_CELL)
        ix1, iy1 = math.floor(xmax / _GRID_CELL), math.floor(ymax / _GRID_CELL)
        span = (ix1 - ix0 + 1) * (iy1 - iy0 + 1)
        if entries + span > max_entries:
            sampled = True
            # Keep indexing the already built prefix.  Callers disclose the
            # cap and continue with a bounded subset of geometry.
            break
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                buckets.setdefault((ix, iy), []).append(idx)
        entries += span
    return buckets, sampled


def _point_grid_candidates(buckets, x: float, y: float):
    return buckets.get((math.floor(x / _GRID_CELL), math.floor(y / _GRID_CELL)), ())


def _grid_pairs(shapes: list[_Shape], margin: float,
                max_pairs: int | None = None):
    """Return candidate pairs from a uniform spatial grid.

    Every shape is put into each cell touched by its expanded bounding box.
    This makes the result complete for objects whose edge distance is at most
    ``margin`` while keeping dense layers on the same bounded grid path.  The
    returned flag means the pair limit was hit,
    rather than that the geometry merely happened to contain many objects.
    """
    if len(shapes) < 2:
        return [], False
    cell = _GRID_CELL
    buckets: dict[tuple[int, int], list[int]] = {}
    index_entries = 0
    for idx, shape in enumerate(shapes):
        xmin, ymin, xmax, ymax = _shape_bbox(shape, margin)
        ix0, iy0 = math.floor(xmin / cell), math.floor(ymin / cell)
        ix1, iy1 = math.floor(xmax / cell), math.floor(ymax / cell)
        # A very long trace can touch a prohibitive number of cells.  Keep
        # indexing bounded and let the explicit pair cap disclose sampling.
        span = (ix1 - ix0 + 1) * (iy1 - iy0 + 1)
        if max_pairs is not None and span > max_pairs:
            return [], True
        if max_pairs is not None and index_entries + span > max_pairs:
            return [], True
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                buckets.setdefault((ix, iy), []).append(idx)
        index_entries += span

    pairs: set[tuple[int, int]] = set()
    for values in buckets.values():
        for ai, i in enumerate(values):
            for j in values[ai + 1:]:
                pair = (i, j) if i < j else (j, i)
                if pair in pairs:
                    continue
                pairs.add(pair)
                if max_pairs is not None and len(pairs) >= max_pairs:
                    return list(pairs), True
    return list(pairs), False


def _grid_pair_stream(shapes: list[_Shape], margin: float,
                      max_pairs: int):
    """Yield deduplicated grid pairs while exposing whether the cap was hit."""
    state = {"sampled": False}
    if len(shapes) < 2:
        return iter(()), state
    cell = _GRID_CELL
    buckets: dict[tuple[int, int], list[int]] = {}
    index_entries = 0
    for idx, shape in enumerate(shapes):
        xmin, ymin, xmax, ymax = _shape_bbox(shape, margin)
        ix0, iy0 = math.floor(xmin / cell), math.floor(ymin / cell)
        ix1, iy1 = math.floor(xmax / cell), math.floor(ymax / cell)
        span = (ix1 - ix0 + 1) * (iy1 - iy0 + 1)
        if span > max_pairs or index_entries + span > max_pairs:
            state["sampled"] = True
            return iter(()), state
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                buckets.setdefault((ix, iy), []).append(idx)
        index_entries += span

    # A single crowded cell already contains this many unique pairs.  Bail
    # out before evaluating millions of exact distances.  This preserves the
    # same explicit candidate-cap disclosure while keeping dense synthetic
    # artwork responsive.
    if any(len(values) * (len(values) - 1) // 2 >= max_pairs
           for values in buckets.values()):
        state["sampled"] = True
        return iter(()), state

    def pairs():
        seen: set[tuple[int, int]] = set()
        for values in buckets.values():
            for ai, i in enumerate(values):
                for j in values[ai + 1:]:
                    pair = (i, j) if i < j else (j, i)
                    if pair in seen:
                        continue
                    seen.add(pair)
                    if len(seen) >= max_pairs:
                        state["sampled"] = True
                    yield pair
                    if state["sampled"]:
                        return
    return pairs(), state


def _candidate_pairs(shapes: list[_Shape], margin: float):
    """Compatibility wrapper for callers of the former grid helper."""
    pairs, _state = _grid_pair_stream(shapes, margin, _MAX_CANDIDATE_PAIRS)
    return pairs


def _copper_shapes(gerbers: Iterable[G.GerberInfo], layer: str) -> list[_Shape]:
    out: list[_Shape] = []
    for g in gerbers:
        if g.layer != layer:
            continue
        for item in g.geometry:
            shape = _shape_from_geometry(item)
            if shape:
                out.append(shape)
    return out


def _location(x, y):
    return {"x": round(float(x), 4), "y": round(float(y), 4)}


def _spacing_for_layer_details(shapes: list[_Shape], limit: float):
    """Measure independent copper spacing with a grid and connectivity pass.

    The grid searches a 0.5 mm radius because that is the largest distance
    reported by this advisory check.  First, touching or overlapping shapes
    are joined with union-find.  Pair measurements then ignore every pair in
    the same component, which removes pad-to-escape and connected-trace false
    positives.  The third return value discloses that the candidate cap was
    reached, so callers never label an ordinary dense board as sampled.
    """
    pair_stream, pair_state = _grid_pair_stream(
        shapes, _SPACING_RADIUS, _MAX_CANDIDATE_PAIRS)
    parent = list(range(len(shapes)))
    rank = [0] * len(shapes)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        i, j = find(i), find(j)
        if i == j:
            return
        if rank[i] < rank[j]:
            i, j = j, i
        parent[j] = i
        if rank[i] == rank[j]:
            rank[i] += 1

    measured: list[tuple[int, int, float, float, float]] = []
    components = len(shapes)
    for i, j in pair_stream:
        d, x, y = _shape_distance(shapes[i], shapes[j])
        if d <= 0.001:
            before = find(i) != find(j)
            union(i, j)
            if before:
                components -= 1
        elif d < _SPACING_RADIUS:
            measured.append((i, j, d, x, y))
        # Once every shape is connected, no independent pair can remain.
        # This also avoids walking millions of redundant overlap pairs.
        if components == 1:
            break

    best: tuple[float, float, float] | None = None
    violations: list[dict] = []
    for i, j, d, x, y in measured:
        if find(i) == find(j):
            continue
        if best is None or d < best[0]:
            best = (d, x, y)
        if d + 1e-7 < limit:
            violations.append({"distance_mm": round(d, 4),
                               "limit_mm": limit, **_location(x, y)})
    return best, violations, bool(pair_state["sampled"])


def _spacing_for_layer(shapes: list[_Shape], limit: float):
    """Backward-compatible two-value spacing helper."""
    best, violations, _sampled = _spacing_for_layer_details(shapes, limit)
    return best, violations

def _annular_and_drill_clearance(gerbers, holes):
    pads: list[tuple[float, float, float, float]] = []
    for g in gerbers:
        if g.layer not in (G.TOP_CU, G.BOT_CU, G.INNER_CU):
            continue
        for item in g.geometry:
            if item and item[0] == "flash" and len(item) >= 5:
                pads.append((float(item[1]), float(item[2]),
                             float(item[3]), float(item[4])))
    # Match drilled points to pad envelopes through a spatial index.  The
    # previous nested hole-by-pad loop was quadratic on real boards.
    # The matching rule uses ``max(width, height) / 2`` as a radial envelope.
    # Index a square of that diameter so rectangular pads are not omitted by
    # the narrower physical side before the exact distance test runs.
    pad_shapes = [_Shape("flash", (p[0], p[1], max(p[2], p[3]), max(p[2], p[3])))
                  for p in pads]
    pad_grid, pad_sampled = _point_grid(pad_shapes, margin=0.06)
    rings: list[dict] = []
    ring_min = None
    for hx, hy, hd in holes:
        if not hd:
            continue
        for pi in _point_grid_candidates(pad_grid, hx, hy):
            px, py, pw, ph = pads[pi]
            if math.hypot(hx - px, hy - py) <= max(pw, ph) / 2 + 0.06:
                ring = (min(pw, ph) - hd) / 2
                record = {"ring_mm": round(ring, 4), "drill_mm": round(hd, 4),
                          "x": round(px, 4), "y": round(py, 4)}
                rings.append(record)
                ring_min = ring if ring_min is None else min(ring_min, ring)
                break
    # Nearest copper edge for each hole.  Skip this metric for dense artwork,
    # where the parser cannot reliably tell a same-net escape from a nearby
    # copper feature.  Annular-ring matching above remains useful.
    total_shapes = sum(sum(1 for item in g.geometry
                           if _shape_from_geometry(item))
                       for g in gerbers
                       if g.layer in (G.TOP_CU, G.BOT_CU, G.INNER_CU))
    if total_shapes > 100:
        return rings, ring_min, None, None, pad_sampled
    # Nearest copper edge for each hole.  Skip the pad flash identified above
    # as its own annular ring, while retaining other copper geometry nearby.
    clearance_min = None
    clearance_loc = None
    for hx, hy, hd in holes:
        if not hd:
            continue
        for g in gerbers:
            if g.layer not in (G.TOP_CU, G.BOT_CU, G.INNER_CU):
                continue
            for item in g.geometry:
                shape = _shape_from_geometry(item)
                if shape is None:
                    continue
                if shape.kind == "flash":
                    px, py, pw, ph = shape.values
                    if math.hypot(hx - px, hy - py) <= max(pw, ph) / 2 + 0.06:
                        continue
                    raw = _point_rect_distance(hx, hy,
                                               (px - pw / 2, py - ph / 2,
                                                px + pw / 2, py + ph / 2))
                    edge = raw - hd / 2
                    lx, ly = px, py
                else:
                    raw = _segment_point_distance(shape.values, shape.values,
                                                  (hx, hy))
                    # A trace ending at a plated pad is usually the same net
                    # as the drilled feature.  Exclude this local connection
                    # before computing hole-to-other-copper clearance.
                    if raw <= hd / 2 + 0.12:
                        continue
                    edge = raw - shape.values[4] / 2 - hd / 2
                    lx, ly = hx, hy
                if clearance_min is None or edge < clearance_min:
                    clearance_min = edge
                    clearance_loc = (lx, ly)
    return rings, ring_min, clearance_min, clearance_loc, pad_sampled


def _all_shapes(gerbers: Iterable[G.GerberInfo], layers) -> list[_Shape]:
    """Return the simple flash/segment envelope for selected Gerber layers."""
    out: list[_Shape] = []
    for g in gerbers:
        if g.layer not in layers:
            continue
        for item in g.geometry:
            shape = _shape_from_geometry(item)
            if shape:
                out.append(shape)
    return out


def _opening_shapes(gerbers: Iterable[G.GerberInfo], layers) -> list[_Shape]:
    """Return flash/segment openings plus conservative region envelopes."""
    out: list[_Shape] = []
    for g in gerbers:
        if g.layer not in layers:
            continue
        for item in g.geometry:
            shape = _opening_shape_from_geometry(item)
            if shape:
                out.append(shape)
    return out


def _point_in_shape(x: float, y: float, shape: _Shape, margin: float = 0.0) -> bool:
    if shape.kind == "flash":
        sx, sy, w, h = shape.values
        return (abs(x - sx) <= w / 2 + margin and
                abs(y - sy) <= h / 2 + margin)
    return _segment_point_distance(shape.values, shape.values, (x, y)) <= shape.values[4] / 2 + margin


def _acute_junctions(shapes: list[_Shape], angle_limit_deg: float = 30.0,
                     *, return_sampled: bool = False):
    """Find connected segment endpoint junctions with a very acute angle.

    This deliberately reports an advisory approximation.  Gerber data carries
    no net information, so a legitimate same-net corner can look identical to
    an acid trap.  Endpoints are joined within 1 micron and each pair is
    reported once.
    """
    segs = [s for s in shapes if s.kind == "seg"]
    out: list[dict] = []
    tol = 0.001
    # Bucket endpoints before pairing so dense boards do not trigger an
    # O(n²) scan.  A neighbouring 1µm bucket is sufficient for the tolerance
    # used by this advisory detector.
    buckets: dict[tuple[int, int], list[tuple[int, float, float, float, float]]] = {}
    for i, s in enumerate(segs):
        for x, y, ox, oy in ((s.values[0], s.values[1], s.values[2], s.values[3]),
                              (s.values[2], s.values[3], s.values[0], s.values[1])):
            buckets.setdefault((round(x / tol), round(y / tol)), []).append((i, x, y, ox, oy))
    checked: set[tuple[int, int]] = set()
    sampled = False
    pair_count = 0
    for entries in buckets.values():
        for ai, first in enumerate(entries):
            i, ax, ay, au, av = first
            for second in entries[ai + 1:]:
                j, bx, by, bu, bv = second
                if i == j or (min(i, j), max(i, j)) in checked:
                    continue
                if math.hypot(ax - bx, ay - by) > tol:
                    continue
                checked.add((min(i, j), max(i, j)))
                pair_count += 1
                if pair_count > _MAX_ACUTE_PAIRS:
                    sampled = True
                    break
                a, b = segs[i], segs[j]
                # Keep the endpoint vectors in the same order as the paired
                # bucket entries, pointing away from the shared junction.
                found = (ax, ay, au - ax, av - ay, bu - bx, bv - by)
                x, y, ux, uy, vx, vy = found
                nu, nv = math.hypot(ux, uy), math.hypot(vx, vy)
                if nu <= 1e-9 or nv <= 1e-9:
                    continue
                c = max(-1.0, min(1.0, (ux * vx + uy * vy) / (nu * nv)))
                angle = math.degrees(math.acos(c))
                if angle < angle_limit_deg:
                    out.append({"angle_deg": round(angle, 2), **_location(x, y)})
            if sampled:
                break
        if sampled:
            break
    return (out, sampled) if return_sampled else out


def _outline_bbox(gerbers):
    boxes = [g.bbox for g in gerbers if g.layer == G.OUTLINE and g.bbox]
    # Unit tests and API callers often construct GerberInfo directly without
    # populating ``bbox``.  Derive a conservative envelope from retained
    # outline geometry in that case.
    for g in gerbers:
        if g.layer != G.OUTLINE or g.bbox:
            continue
        xs, ys = [], []
        for item in g.geometry:
            if not item:
                continue
            if item[0] == "seg" and len(item) >= 5:
                xs.extend((float(item[1]), float(item[3])))
                ys.extend((float(item[2]), float(item[4])))
            elif item[0] == "flash" and len(item) >= 5:
                x, y, w, h = map(float, item[1:5])
                xs.extend((x - w / 2, x + w / 2))
                ys.extend((y - h / 2, y + h / 2))
            elif item[0] == "region" and len(item) >= 2:
                for x, y in item[1]:
                    xs.append(float(x)); ys.append(float(y))
        if xs and ys:
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _internal_cutouts(gerbers, board_bbox, *, return_sampled: bool = False):
    """Count clearly enclosed Gerber regions as an outline cutout hint."""
    if not board_bbox:
        return ([], False) if return_sampled else []
    bx0, by0, bx1, by1 = board_bbox
    out = []
    outline_segments = []
    for g in gerbers:
        if g.layer != G.OUTLINE:
            continue
        for item in g.geometry:
            if not item or item[0] != "region" or len(item) < 2:
                if item and item[0] == "seg" and len(item) >= 5:
                    outline_segments.append(tuple(float(v) for v in item[1:5]))
                continue
            pts = item[1]
            if len(pts) < 3:
                continue
            x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
            y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
            # Region bbox entirely inside board bbox indicates a cutout.  A
            # 0.01mm inset avoids classifying the outer profile itself.
            if x0 > bx0 + 0.01 and y0 > by0 + 0.01 and x1 < bx1 - 0.01 and y1 < by1 - 0.01:
                out.append({"width_mm": round(x1 - x0, 4),
                            "height_mm": round(y1 - y0, 4),
                            "x": round((x0 + x1) / 2, 4),
                            "y": round((y0 + y1) / 2, 4)})
    # Some exporters encode inner cutouts as independent closed line loops
    # instead of G36 regions.  Group endpoint-connected segments and retain
    # components fully inside the outer profile.
    sampled = False
    if outline_segments:
        parent = list(range(len(outline_segments)))
        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        def union(i, j):
            a, b = find(i), find(j)
            if a != b:
                parent[b] = a
        # Endpoint buckets replace the former all-segment pair scan. Check
        # neighbouring cells because quantization can put points on a
        # bucket boundary.
        tol = 0.001
        endpoint_buckets: dict[tuple[int, int], list[tuple[int, float, float]]] = {}
        candidate_pairs = 0
        for i, seg in enumerate(outline_segments):
            if sampled:
                break
            for x, y in ((seg[0], seg[1]), (seg[2], seg[3])):
                endpoint_buckets.setdefault((math.floor(x / tol), math.floor(y / tol)), []).append((i, x, y))
        for i, seg in enumerate(outline_segments):
            for x, y in ((seg[0], seg[1]), (seg[2], seg[3])):
                ix, iy = math.floor(x / tol), math.floor(y / tol)
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for j, bx, by in endpoint_buckets.get((ix + dx, iy + dy), ()):
                            if i != j and math.hypot(x - bx, y - by) <= tol:
                                candidate_pairs += 1
                                if candidate_pairs > _MAX_CUTOUT_PAIRS:
                                    sampled = True
                                    break
                                union(i, j)
                        if sampled:
                            break
                    if sampled:
                        break
                if sampled:
                    break
        groups: dict[int, list[tuple[float, float, float, float]]] = {}
        for i, seg in enumerate(outline_segments):
            groups.setdefault(find(i), []).append(seg)
        for segs in groups.values():
            if len(segs) < 3:
                continue
            xs = [v for s in segs for v in (s[0], s[2])]
            ys = [v for s in segs for v in (s[1], s[3])]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            if x0 <= bx0 + 0.01 or y0 <= by0 + 0.01 or x1 >= bx1 - 0.01 or y1 >= by1 - 0.01:
                continue
            rec = {"width_mm": round(x1 - x0, 4), "height_mm": round(y1 - y0, 4),
                   "x": round((x0 + x1) / 2, 4), "y": round((y0 + y1) / 2, 4)}
            if not any(abs(rec["x"] - old["x"]) < 0.001 and abs(rec["y"] - old["y"]) < 0.001 for old in out):
                out.append(rec)
    return (out, sampled) if return_sampled else out


def run_drc(gerbers: Iterable[G.GerberInfo], drills=None,
            layer_count: int | None = None, profile: dict | None = None,
            *_unused) -> dict:
    """Return advisory DRC metrics and findings data.

    ``drills`` accepts one :class:`~jlc_preflight.drill.DrillInfo` or an
    iterable of ``(x, y, diameter)`` tuples.  The return shape is stable for
    report JSON and is intentionally independent of the checker module.
    """
    gerbers = list(gerbers)
    drill_obj = drills if hasattr(drills, "holes") else None
    layers = layer_count or (2 if any(g.layer == G.BOT_CU for g in gerbers) else 1)
    profile = profile or {}
    # 嘉立创's multilayer 0.09 mm public reference is retained for the
    # default profile. Other profiles and custom files supply one limit.
    limit = (0.10 if layers <= 2 else 0.09) if profile.get("name", "嘉立创") == "嘉立创" \
        else float(profile.get("spacing_mm", 0.10))
    ring_limit = float(profile.get("annular_mm", 0.05))
    geometry_truncated = any(bool(getattr(g, "geometry_truncated", False))
                             for g in gerbers)
    metrics = {"spacing_limit_mm": limit, "spacing_min_mm": None,
               "spacing_status": "advisory",
               "spacing_location": None, "spacing_layers": [],
               "spacing_violations": [], "annular_ring_min_mm": None,
               "annular_ring": [], "drill_to_copper_min_mm": None,
               "drill_to_copper_location": None,
               "sampled": geometry_truncated,
               "geometry_truncated": geometry_truncated,
               "candidate_sampled": False,
               "candidate_pair_cap": _MAX_CANDIDATE_PAIRS,
               "dfm_pair_cap": _MAX_DFM_PAIRS,
               "point_candidate_cap": _MAX_POINT_CANDIDATES,
               "acute_pair_cap": _MAX_ACUTE_PAIRS,
               "sample_cap": G.MAX_GEOMETRY,
               "notes": ["近似几何与保守采样，区域填充未纳入间距统计；请以 EDA DRC 和嘉立创工程审核为准。"]}
    for layer in (G.TOP_CU, G.BOT_CU, G.INNER_CU):
        shapes = _copper_shapes(gerbers, layer)
        if not shapes:
            continue
        best, bad, layer_sampled = _spacing_for_layer_details(shapes, limit)
        if layer_sampled:
            metrics["sampled"] = True
            metrics["candidate_sampled"] = True
        if best:
            if metrics["spacing_min_mm"] is None or best[0] < metrics["spacing_min_mm"]:
                metrics["spacing_min_mm"] = round(best[0], 4)
                metrics["spacing_location"] = _location(best[1], best[2])
        metrics["spacing_layers"].append({"layer": layer,
                                           "min_mm": (round(best[0], 4)
                                                      if best else None)})
        for v in bad:
            v["layer"] = layer
        metrics["spacing_violations"].extend(bad)
    holes: list[tuple[float, float, float]] = []
    if drills is not None:
        if hasattr(drills, "holes"):
            holes = list(drills.holes)
        else:
            for d in drills:
                if len(d) >= 3:
                    holes.append((float(d[0]), float(d[1]), float(d[2])))
    rings, ring_min, drill_min, drill_loc, annular_sampled = _annular_and_drill_clearance(gerbers, holes)
    if annular_sampled:
        metrics["sampled"] = True
        metrics["geometry_candidate_sampled"] = True
    metrics["annular_ring"] = rings
    metrics["annular_ring_min_mm"] = (round(ring_min, 4)
                                       if ring_min is not None else None)
    metrics["drill_to_copper_min_mm"] = (round(drill_min, 4)
                                          if drill_min is not None else None)
    if drill_loc:
        metrics["drill_to_copper_location"] = _location(*drill_loc)
    metrics["annular_ring_violations"] = [x for x in rings if x["ring_mm"] < ring_limit]
    metrics["annular_ring_limit_mm"] = ring_limit
    if metrics["spacing_violations"]:
        metrics["spacing_status"] = "warn"
    elif metrics["spacing_min_mm"] is not None:
        metrics["spacing_status"] = "pass"

    # DFM geometry extensions.  These are intentionally conservative and are
    # exposed as advisory metrics so a missing mask/paste layer never lowers a
    # board's score by itself.
    mask_metrics = {}
    for side, layer in (("top", G.TOP_MASK), ("bottom", G.BOT_MASK)):
        shapes = _opening_shapes(gerbers, {layer})
        if shapes:
            # Mask openings are independent apertures.  Unlike copper, an
            # overlap is itself a zero-width dam and must remain reportable,
            # so do not union touching shapes into connectivity components.
            pairs, sampled = _grid_pairs(shapes, _SPACING_RADIUS,
                                         _MAX_DFM_PAIRS)
            best = None
            bad = []
            for i, j in pairs:
                d, x, y = _shape_distance(shapes[i], shapes[j])
                if d < _SPACING_RADIUS:
                    if best is None or d < best[0]:
                        best = (d, x, y)
                    # Overlapping apertures are one merged mask opening and
                    # do not form a mask dam. Only a measurable positive gap
                    # is a sliver candidate.
                    if d > 1e-7 and d + 1e-7 < 0.10:
                        bad.append({"distance_mm": round(d, 4),
                                    "limit_mm": 0.10, **_location(x, y)})
            mask_metrics[side] = {"min_mm": round(best[0], 4) if best else None,
                                  "violations": [{**v, "side": side} for v in bad],
                                  "sampled": sampled}
            if sampled:
                metrics["sampled"] = True
                metrics["geometry_candidate_sampled"] = True
        else:
            mask_metrics[side] = {"min_mm": None, "violations": [], "sampled": False}
    metrics["mask_sliver"] = mask_metrics
    metrics["mask_sliver_violations"] = [v for x in mask_metrics.values()
                                          for v in x["violations"]]
    mask_mins = [x["min_mm"] for x in mask_metrics.values() if x.get("min_mm") is not None]
    metrics["mask_sliver_min_mm"] = round(min(mask_mins), 4) if mask_mins else None

    metrics["copper_acute_junctions"] = []
    for layer in (G.TOP_CU, G.BOT_CU, G.INNER_CU):
        acute, acute_sampled = _acute_junctions(
            _copper_shapes(gerbers, layer), return_sampled=True)
        metrics["copper_acute_junctions"].extend(
            [{**v, "layer": layer} for v in acute])
        if acute_sampled:
            metrics["sampled"] = True
            metrics["geometry_candidate_sampled"] = True
    # Existing spacing check is the reliable subset of copper sliver/acid trap
    # detection.  Keep an explicit field for consumers and disclose the drop.
    metrics["copper_sliver"] = {
        "acute_junctions": metrics["copper_acute_junctions"],
        "spacing_subset": metrics.get("spacing_violations", []),
        "approximate": True,
    }

    # Build each opening list and grid once.  Rebuilding and scanning every
    # aperture for every drill made this check quadratic on dense boards.
    opening_cache: dict[str, tuple[list[_Shape], dict, bool]] = {}
    for layer in (G.TOP_PASTE, G.TOP_MASK, G.BOT_PASTE, G.BOT_MASK):
        opening_shapes = _opening_shapes(gerbers, {layer})
        opening_cache[layer] = (opening_shapes, *_point_grid(opening_shapes))
    via_in_pad = []
    via_sampled = any(entry[2] for entry in opening_cache.values())
    for hx, hy, hd in holes:
        # Require a same-side paste + mask opening at the drill centre.  This
        # suppresses ordinary through vias that happen to sit in a broad mask
        # opening elsewhere on the board.
        same_side = False
        for paste_layer, mask_layer in ((G.TOP_PASTE, G.TOP_MASK),
                                         (G.BOT_PASTE, G.BOT_MASK)):
            p_shapes, p_grid, _ = opening_cache[paste_layer]
            m_shapes, m_grid, _ = opening_cache[mask_layer]
            p_candidates = _point_grid_candidates(p_grid, hx, hy)
            m_candidates = _point_grid_candidates(m_grid, hx, hy)
            if any(_point_in_shape(hx, hy, p_shapes[i]) for i in p_candidates) and \
                    any(_point_in_shape(hx, hy, m_shapes[i]) for i in m_candidates):
                same_side = True
                break
        if same_side:
            via_in_pad.append({"x": round(hx, 4), "y": round(hy, 4),
                               "drill_mm": round(hd, 4)})
    metrics["via_in_pad"] = via_in_pad
    metrics["via_in_pad_count"] = len(via_in_pad)
    if via_sampled:
        metrics["sampled"] = True
        metrics["geometry_candidate_sampled"] = True

    board_bbox = _outline_bbox(gerbers)
    cutouts, cutout_sampled = _internal_cutouts(
        gerbers, board_bbox, return_sampled=True)
    if cutout_sampled:
        metrics["sampled"] = True
        metrics["geometry_candidate_sampled"] = True
    slots = []
    if drill_obj is not None:
        for s in getattr(drill_obj, "slots", []) or []:
            x1, y1, x2, y2, dia = [float(v) for v in s]
            slots.append({"length_mm": round(math.hypot(x2 - x1, y2 - y1), 4),
                          "diameter_mm": round(dia, 4),
                          "x": round((x1 + x2) / 2, 4),
                          "y": round((y1 + y2) / 2, 4)})
        # Older DrillInfo objects retain the count even without endpoint data.
        if not slots and getattr(drill_obj, "slot_count", 0):
            slots = [{"length_mm": None, "diameter_mm": None}]
    metrics["slots_routs"] = {"count": len(slots) if slots else int(getattr(drill_obj, "slot_count", 0) or 0),
                               "slots": slots, "internal_cutouts": cutouts,
                               "cutout_count": len(cutouts),
                               "approximate": True}
    metrics["slot_count"] = metrics["slots_routs"]["count"]
    metrics["internal_cutout_count"] = len(cutouts)
    castellated = []
    if board_bbox:
        bx0, by0, bx1, by1 = board_bbox
        for hx, hy, hd in holes:
            if drill_obj is not None and getattr(drill_obj, "plated", None) is False:
                continue
            edge = min(abs(hx - bx0), abs(hx - bx1), abs(hy - by0), abs(hy - by1))
            if edge <= max(hd, 0.0) / 2 + 0.03:
                castellated.append({"x": round(hx, 4), "y": round(hy, 4),
                                    "drill_mm": round(hd, 4)})
    metrics["castellated"] = {"flagged": bool(castellated),
                              "holes": castellated,
                              "count": len(castellated),
                              "approximate": True}
    metrics["castellated_count"] = len(castellated)
    # Renderer-friendly alias used by the board preview marker layer.
    metrics["markers"] = [{"kind": "spacing", **v}
                          for v in metrics["spacing_violations"]]
    if metrics["candidate_sampled"] and metrics["geometry_truncated"]:
        metrics["sampling_disclosure"] = ("解析几何已截断，且候选几何对超过 200 万上限，"
                                           "间距结果为已采样的近似值。")
    elif metrics["candidate_sampled"]:
        metrics["sampling_disclosure"] = "候选几何对超过 200 万上限，间距结果为已采样的近似值。"
    elif metrics["geometry_truncated"]:
        metrics["sampling_disclosure"] = "解析几何已截断，间距结果为已采样的近似值。"
    else:
        metrics["sampling_disclosure"] = ("采用 0.5mm 空间网格搜索并排除连通分量；"
                                           "区域填充未纳入间距统计。")
    if metrics.get("geometry_candidate_sampled"):
        metrics["sampled"] = True
        metrics["sampling_disclosure"] += (
            " 几何采样上限 250000 个网格索引条目或 200000 个 DFM 候选对，已抽样。")
    # Structured rows consumed by the text/HTML report.  Keep the detailed
    # scalar fields above for API callers and expose this compact table for
    # renderers that need measured value, reference and advisory status.
    metrics["metrics"] = {
        "同层铜间距": {"measured_mm": metrics["spacing_min_mm"],
                    "limit_mm": limit,
                    "status": ("warn" if metrics["spacing_violations"] else
                                "advisory" if metrics["spacing_min_mm"] is None else "pass"),
                    "position": metrics["spacing_location"]},
        "环宽": {"measured_mm": metrics["annular_ring_min_mm"],
                "limit_mm": ring_limit,
                "status": ("warn" if metrics["annular_ring_violations"] else
                            "advisory" if metrics["annular_ring_min_mm"] is None else "pass")},
        "孔边到铜": {"measured_mm": metrics["drill_to_copper_min_mm"],
                    "limit_mm": 0.10,
                    "status": ("warn" if metrics["drill_to_copper_min_mm"] is not None and
                                metrics["drill_to_copper_min_mm"] < 0.10 else
                                "advisory" if metrics["drill_to_copper_min_mm"] is None else "pass"),
                    "position": metrics["drill_to_copper_location"]},
        "阻焊桥": {"measured_mm": min((v["distance_mm"] for v in metrics["mask_sliver_violations"]), default=None),
                  "limit_mm": 0.10,
                  "status": "warn" if metrics["mask_sliver_violations"] else "advisory"},
    }
    return metrics


def analyze_drc(gerbers: Iterable[G.GerberInfo], drills=None,
                board_bbox=None, layer_count: int | None = None,
                profile: dict | None = None) -> dict:
    """Compatibility wrapper used by the checker and third-party scripts.

    ``board_bbox`` is accepted for callers that also perform edge checks.  It
    is intentionally unused here because spacing and hole clearance are
    independent of the outline bounding box.
    """
    # Keep the compatibility wrapper profile-aware so integrations that call
    # ``analyze_drc`` directly get the same active rule limits as
    # ``checker.run_check``.  ``board_bbox`` remains accepted for callers
    # that also perform edge checks.
    metrics = run_drc(gerbers, drills, layer_count, profile)
    metrics["findings"] = findings_for_drc(metrics)
    return metrics


def findings_for_drc(metrics: dict) -> list[dict]:
    """Translate :func:`run_drc` metrics to checker finding dictionaries."""
    out: list[dict] = []
    minimum = metrics.get("spacing_min_mm")
    limit = metrics.get("spacing_limit_mm", 0.1)
    if minimum is not None:
        level = "warn" if metrics.get("spacing_violations") else "pass"
        out.append({"level": level, "title":
                    (f"同层铜最小间距约 {minimum:g}mm"
                     f"（限值 {limit:g}mm）"),
                    "detail": ("发现 " + str(len(metrics["spacing_violations"])) +
                               " 处低于限值。相接几何按连通处理，区域填充未统计。"
                               if metrics.get("spacing_violations") else
                               "未发现低于限值的独立几何对。"),
                    "fix": "在 EDA 中增大线距并重新导出；请用 EDA DRC 复核。" if metrics.get("spacing_violations") else ""})
    else:
        disclosure = metrics.get("sampling_disclosure", "")
        out.append({"level": "advisory",
                    "title": "同层铜间距未在 0.5mm 搜索半径内测得",
                    "detail": ("未找到可测的独立铜几何对，最小间距记为 null（可理解为 ≥0.5mm）；"
                               "区域填充未统计。" +
                               (" " + disclosure if metrics.get("sampled") and disclosure else ""))})
    if metrics.get("annular_ring_min_mm") is not None:
        ring = metrics["annular_ring_min_mm"]
        ring_limit = metrics.get("annular_ring_limit_mm", 0.05)
        out.append({"level": "warn" if metrics.get("annular_ring_violations") else "pass",
                    "title": f"最小焊盘环宽约 {ring:g}mm（建议 ≥{ring_limit:g}mm）",
                    "detail": "过孔/焊盘与钻孔同心匹配的近似结果，经验值仅供检查。"})
    if metrics.get("drill_to_copper_min_mm") is not None:
        d = metrics["drill_to_copper_min_mm"]
        # Negative overlap can be a connected via/pad or a parser envelope
        # artefact.  Keep the measured value in JSON but avoid asserting a
        # production violation without net and pad-stack information.
        out.append({"level": "warn" if 0 <= d < 0.10 else "pass",
                    "title": f"孔边到最近铜约 {d:g}mm",
                    "detail": "已排除匹配的自身焊盘，其他铜几何采用圆形/线段包络近似。"})
    mask_bad = metrics.get("mask_sliver_violations", [])
    if mask_bad:
        out.append({"level": "warn", "title": f"阻焊桥近似小于 0.1mm（{len(mask_bad)} 处）",
                    "detail": "同面阻焊开窗按矩形/线段包络估算，结果为保守近似。请在 EDA 中复核。"})
    elif metrics.get("mask_sliver"):
        out.append({"level": "advisory", "title": "阻焊桥检查为近似值",
                    "detail": "仅统计可解析的阻焊开窗几何，区域与真实膨胀未建模。"})
    via_bad = metrics.get("via_in_pad", [])
    if via_bad:
        out.append({"level": "warn", "title": f"疑似 Via-in-pad（{len(via_bad)} 处）",
                    "detail": "钻孔中心落在钢网/阻焊开窗内，需确认是否为有意设计。"})
    acute = metrics.get("copper_acute_junctions", [])
    if acute:
        out.append({"level": "advisory", "title": f"疑似铜箔锐角/酸陷阱（{len(acute)} 处）",
                    "detail": "按线段端点小于 30° 的近似筛选，未使用网络信息，可能包含合法转角；铜箔窄颈只复用间距子集。"})
    slots = metrics.get("slots_routs", {})
    if slots.get("count") or slots.get("cutout_count"):
        out.append({"level": "advisory", "title": f"槽孔/内部切口 {slots.get('count', 0) + slots.get('cutout_count', 0)} 处",
                    "detail": "包含 Excellon G85 槽孔和板框内部区域，尺寸来自解析包络。"})
    cast = metrics.get("castellated", {})
    if cast.get("flagged"):
        out.append({"level": "warn", "title": f"检测到板边相交金属化孔（{cast.get('count', 0)} 处）",
                    "detail": "依据板框包围盒与钻孔直径近似判断，可能是拼板或异形边。"})
    return out

