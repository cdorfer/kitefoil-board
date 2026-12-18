"""Parametric kitefoil board core generator.

    .venv/bin/python board.py

Reads params.py and writes to out/:
    review.png    plan view, side view, cross sections, key numbers
    relief.png    shaded relief of deck and bottom
    core.stl      watertight core surface in block coordinates (for 3D roughing/finishing, both sides)
    features.dxf  2D layers: outline, inserts, tracks, Airex plate & puck pockets (for 2D pocketing ops)
    summary.txt   the key numbers
"""
import csv
import importlib
import sys
from pathlib import Path

import ezdxf
import matplotlib
import numpy as np
import shapely
import shapely.affinity
from scipy.interpolate import make_smoothing_spline, CubicHermiteSpline, PchipInterpolator, RegularGridInterpolator
from shapely.geometry import LineString, MultiPoint, Point, Polygon

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource

HERE = Path(__file__).parent
OUT = HERE / "out"
P = importlib.import_module(sys.argv[1] if len(sys.argv) > 1 else "params")


# ----------------------------------------------------------------------------- shape functions
class Board:
    def __init__(self, p):
        self.p = p
        sk = p.SKIN_ALLOWANCE
        self.L = p.LENGTH - 2 * sk           # core length
        self.x0 = sk                         # core starts this far from the block end
        self.rmin = p.MIN_RADIUS
        rows = np.array(list(csv.reader(open(HERE / p.OUTLINE_CSV)))[1:], float)
        self._ox, hn = self._fair_outline(rows[:, 0], rows[:, 1])
        self._ohw2 = (np.clip(hn * p.WIDTH / 2 - sk, 0, None)) ** 2
        self._ohw2[-1] = 0.0
        self._round_outline()
        # Pumpboard side profile, nose zone stretched and lifted (see params.py)
        xd = np.linspace(0, p.LENGTH, 4401)
        zr, deck = self.side_lines(xd)
        self._rocker = PchipInterpolator(xd / p.LENGTH * self.L, zr + sk)
        self._thick = PchipInterpolator(xd / p.LENGTH * self.L, deck - zr - 2 * sk)
        self._build_rail_tables()

    def _fair_outline(self, xn, hn):
        """The traced outline has pixel steps (flat spots, small wobbles). They show up as bumps in the
        bevel line and as creases inside the bevel band. Fair it: smoothing splines on x(s), y(s) of
        the closed outline (s = arc length), weighted to hold the tail and nose shape.
        Moves the outline by < 0.7 mm. Returns (x mm, normalized half width)."""
        lam, L = self.p.OUTLINE_SMOOTH, self.L
        x, i = np.unique(xn * L, return_index=True)
        y = hn[i]
        if not lam:
            return x, y
        ys = y * self.p.WIDTH / 2
        P = np.vstack([np.c_[x, ys], np.c_[x[::-1][1:-1], -ys[::-1][1:-1]]])
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        per = s[-1] + np.linalg.norm(P[0] - P[-1])
        w = np.where((P[:, 0] < 0.11 * L) | (P[:, 0] > 0.91 * L), 200.0, 1.0)
        S3, P3, w3 = np.r_[s - per, s, s + per], np.vstack([P, P, P]), np.r_[w, w, w]
        fx = make_smoothing_spline(S3, P3[:, 0], w=w3, lam=lam)
        fy = make_smoothing_spline(S3, P3[:, 1], w=w3, lam=lam)
        ss = np.linspace(0, per, 8000, endpoint=False)
        Q = np.c_[fx(ss), fy(ss)]
        up = Q[Q[:, 1] >= 0]
        up = up[np.argsort(up[:, 0])]
        up[:, 0] = (up[:, 0] - up[:, 0].min()) / np.ptp(up[:, 0]) * L
        xx = np.linspace(0, L, 2201)
        hh = np.interp(xx, up[:, 0], up[:, 1])
        hh[0], hh[-1] = ys[0], 0.0
        return xx, hh / hh.max()

    def side_lines(self, x):
        """bottom line and deck line (heights above the flat bottom) along the board."""
        p, L = self.p, self.p.LENGTH
        sb = PchipInterpolator(*np.array(p.PUMPBOARD_BOTTOM, float).T)
        sd = PchipInterpolator(*np.array(p.PUMPBOARD_DECK, float).T)
        x_start = min(x for x, z in p.PUMPBOARD_BOTTOM if x > 0 and z == 0)
        k = (L - x_start + p.ROCKER_EXTRA_LENGTH) / (L - x_start)
        xs = np.clip(L - (L - x) / k, 0, L)              # stretch the nose zone
        b0, d0 = sb(xs), sd(xs)
        w = b0 / float(sb(L))                             # 0 on the flat .. 1 at the tip
        t_tip = p.THICKNESS + float(sd(L)) - float(sb(L))
        extra = max(p.TIP_MIN_THICKNESS - t_tip, 0.0)
        bottom = b0 + p.ROCKER_EXTRA_HEIGHT * w
        deck = p.THICKNESS + d0 + (p.ROCKER_EXTRA_HEIGHT + extra) * w
        return bottom, deck

    def fade(self, x):
        """0 where the bevel is full, 1 where it has faded out (BEVEL_FADE_TABLE, monotone spline)."""
        if not hasattr(self, "_fade"):
            self._fade = PchipInterpolator(*np.array(self.p.BEVEL_FADE_TABLE, float).T)
        xx = np.clip(np.asarray(x, float) / self.L * self.p.LENGTH, 0, self.p.LENGTH)
        return np.clip(self._fade(xx), 0, 1)

    def _round_outline(self):
        """morphological opening of the plan shape: every convex corner gets radius >= MIN_RADIUS."""
        poly = self.polygon(np.linspace(0, self.L, 3000))
        r = max(self.p.PLAN_MIN_RADIUS, self.rmin)
        opened = poly.buffer(-r, quad_segs=64).buffer(r, quad_segs=64)
        c = np.asarray(opened.exterior.coords)
        c = c[c[:, 1] >= 0]
        order = np.lexsort((-c[:, 1], c[:, 0]))
        c = c[order]
        xs, first = np.unique(np.round(c[:, 0], 6), return_index=True)
        hw = c[first, 1]
        xs[0], xs[-1] = 0.0, self.L
        hw[-1] = 0.0
        self._ox, self._ohw2 = xs, hw ** 2

    # half width of the core at x (x from the core's tail)
    def hw(self, x):
        return np.sqrt(np.clip(np.interp(x, self._ox, self._ohw2), 0, None))

    def thick(self, x):
        return self._thick(np.clip(x, 0, self.L))

    def rocker(self, x):
        return self._rocker(np.clip(x, 0, self.L))

    def polygon(self, extra_x=()):
        xs = np.unique(np.concatenate([self._ox, np.asarray(extra_x, float)]))
        hw = self.hw(xs)
        right = np.column_stack([xs, hw])
        left = np.column_stack([xs[::-1], -hw[::-1]])
        return Polygon(np.vstack([right, left[1:]]))

    # ------------------------------------------------------------------------- rail profile
    RAIL_U = 90.0   # profile tables reach this far in from the edge (beyond: flat deck, flat bottom)
    N_STATIONS = 520

    def apex(self, T):
        p = self.p
        return np.maximum(T - p.DECK_EDGE_R - p.SIDE_WALL, p.APEX_MIN_FRAC * T)

    def deck_line(self, x):
        return self.rocker(x) + self.thick(x)

    def tuck_w(self, x):
        """bevel width: TUCK_W_TAIL at the tail end -> TUCK_W along the rails -> fades out at the nose."""
        p = self.p
        t = np.clip(np.asarray(x, float) / p.TAIL_BLEND, 0, 1)
        w = p.TUCK_W_TAIL + (p.TUCK_W - p.TUCK_W_TAIL) * t * t * (3 - 2 * t)
        return w * (1 - self.fade(x))

    def edge_r(self, x):
        return self.rmin + (self.p.NOSE_EDGE_R - self.rmin) * self.fade(x)

    def section_profile(self, xn, nx=0.0, W=None, r=None):
        """Rail section at the outline point with x = xn, in the real plane normal to the outline
        (nx = x-component of the inward normal: 0 along the rails, -1 at the nose tip, +1 at the tail).

        Sketch (flat frame, thickness T(xn)): flat deck -> deck edge radius -> short vertical side ->
        FLAT bevel (width W) -> flat bottom. It is then bent onto the real deck and bottom lines along
        the normal (so at the nose it is the actual side view, wedge and all) and every convex corner is
        rounded to at least r. Returns the closed polygon (u, z), u = distance in from the edge,
        z relative to the bottom at the edge."""
        p = self.p
        W = self.tuck_w(xn) if W is None else W
        r = self.edge_r(xn) if r is None else r
        T = float(self.thick(xn))
        a = float(self.apex(T))
        R = max(min(p.DECK_EDGE_R, T - a), 0.5)
        Uf = self.RAIL_U + 60
        ang = np.linspace(np.pi, np.pi / 2, 64)
        arc = np.column_stack([R + R * np.cos(ang), T - R + R * np.sin(ang)])
        far = np.linspace(R, Uf, 120)
        bot = np.linspace(Uf, max(W, 0.0), 120)
        pts = np.vstack([np.column_stack([bot, np.zeros_like(bot)]), [(0, a)], arc,
                         np.column_stack([far[1:], np.full(len(far) - 1, T)])])
        # bend onto the real deck/bottom lines along the normal
        u = pts[:, 0]
        xs = np.clip(xn + nx * u, 0, self.L)
        zb0 = float(self.rocker(xn))
        zb = self.rocker(xs) - zb0
        Tu = self.thick(xs)
        pts = np.column_stack([u, zb + pts[:, 1] * Tu / T])
        sec = Polygon(pts).buffer(0)
        rr = min(r, 0.47 * T)
        while rr > 0.5 * self.rmin:
            opened = sec.buffer(-rr, quad_segs=64).buffer(rr, quad_segs=64)
            if not opened.is_empty and opened.geom_type == "Polygon":
                sec = opened
                break
            rr *= 0.97
        c = np.asarray(sec.exterior.coords)[:-1]
        c[:, 0] -= c[:, 0].min()
        return c

    @staticmethod
    def _chains(c, umax):
        """split a section polygon at its outermost point into deck chain and bottom chain."""
        i0 = int(np.argmin(c[:, 0] + 1e-9 * c[:, 1]))
        c = np.roll(c, -i0, axis=0)
        fwd = np.vstack([c, c[:1]])
        bwd = np.vstack([c[:1], c[::-1]])
        out = []
        for ch in (fwd, bwd):
            k = np.argmax(ch[:, 0] > umax) if (ch[:, 0] > umax).any() else len(ch)
            out.append(ch[:k + 1])
        a, b = out
        top, bot = (a, b) if a[1:6, 1].mean() > b[1:6, 1].mean() else (b, a)
        z0 = 0.5 * (top[0, 1] + bot[0, 1])
        top[0, 1] = bot[0, 1] = z0
        return top, bot

    def _build_rail_tables(self):
        """stations along the half outline (tail centre -> rail -> nose tip); at each, the rail section in
        the plane normal to the outline. Stored as how far the deck drops below the deck line and how far
        the bottom rises above the bottom line, vs distance in from the edge."""
        xs = self._ox
        up = np.column_stack([xs, self.hw(xs)])
        self.upper = LineString(np.vstack([[(0.0, 0.0)], up, [(self.L, 0.0)]]))
        S = self.upper.length
        self._sigma = np.linspace(0, S, self.N_STATIONS)
        self._sv = np.linspace(0, 1, 1200)
        ug = self.RAIL_U * self._sv ** 2
        drop = np.zeros((len(self._sigma), len(ug)))
        rise = np.zeros_like(drop)
        for k, sg in enumerate(self._sigma):
            p0 = np.array(self.upper.interpolate(sg).coords[0])
            pa = np.array(self.upper.interpolate(max(sg - 0.5, 0)).coords[0])
            pb = np.array(self.upper.interpolate(min(sg + 0.5, S)).coords[0])
            t = pb - pa
            t /= np.linalg.norm(t)
            nx = t[1]                     # inward normal = (t_y, -t_x)
            xn = float(np.clip(p0[0], 0, self.L))
            c = self.section_profile(xn, nx)
            top, bot = self._chains(c, self.RAIL_U + 20)
            top = top[np.argsort(top[:, 0], kind="stable")]
            bot = bot[np.argsort(bot[:, 0], kind="stable")]
            zt = np.interp(ug, top[:, 0], top[:, 1])
            zbb = np.interp(ug, bot[:, 0], bot[:, 1])
            xu = np.clip(xn + nx * ug, 0, self.L)
            base = float(self.rocker(xn))
            drop[k] = np.clip(self.deck_line(xu) - base - zt, 0, None)
            rise[k] = np.clip(zbb - (self.rocker(xu) - base), 0, None)
            drop[k, -1] = rise[k, -1] = 0.0
        self._drop = RegularGridInterpolator((self._sigma, self._sv), drop)
        self._rise = RegularGridInterpolator((self._sigma, self._sv), rise)

    def surfaces(self, x, y, d):
        """deck and bottom height at plan position (x, y) with distance d from the outline."""
        p = self.p
        x, y, d = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float), np.asarray(d, float))
        sg = shapely.line_locate_point(self.upper, shapely.points(x.ravel(), np.abs(y).ravel())).reshape(x.shape)
        s = np.sqrt(np.clip(d / self.RAIL_U, 0, 1))
        q = np.stack([np.clip(sg, 0, self._sigma[-1]), s], -1)
        hw = np.maximum(self.hw(x), 1e-9)
        crown = p.DECK_CROWN * np.clip(1 - (y / hw) ** 2, 0, 1) * np.clip(d / 40, 0, 1)
        return self.deck_line(x) - self._drop(q) + crown, self.rocker(x) + self._rise(q)

    # ------------------------------------------------------------------------- mesh
    def build_mesh(self):
        p = self.p
        R, C = p.N_ROWS, p.N_COLS
        u = np.linspace(0, 1, R)
        xs = self.L * (1 - np.cos(np.pi * u)) / 2
        v = np.sin(np.linspace(-np.pi / 2, np.pi / 2, C))
        X = np.repeat(xs[:, None], C, 1)
        Y = self.hw(xs)[:, None] * v[None, :]
        poly = self.polygon(xs)
        D = shapely.distance(poly.exterior, shapely.points(X.ravel(), Y.ravel())).reshape(X.shape)
        D[[0, -1], :] = 0
        D[:, [0, -1]] = 0
        Zt, Zb = self.surfaces(X, Y, D)
        self.grid = (X, Y, Zt, Zb)
        self.poly = poly

        # vertices: all top points + interior bottom points; boundary shared; nose row collapsed
        idx_t = np.arange(R * C).reshape(R, C)
        idx_t[-1, :] = idx_t[-1, 0]
        verts = [np.column_stack([X.ravel(), Y.ravel(), Zt.ravel()])]
        idx_b = idx_t.copy()
        inner = np.zeros((R, C), bool)
        inner[1:-1, 1:-1] = True
        n_in = inner.sum()
        idx_b[inner] = R * C + np.arange(n_in)
        verts.append(np.column_stack([X[inner], Y[inner], Zb[inner]]))
        V = np.vstack(verts)

        def quads(idx, flip):
            a, b = idx[:-1, :-1].ravel(), idx[1:, :-1].ravel()
            c, d = idx[1:, 1:].ravel(), idx[:-1, 1:].ravel()
            t = np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
            return t[:, ::-1] if flip else t

        F = np.vstack([quads(idx_t, False), quads(idx_b, True)])
        ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
        F = F[ok]
        # where deck and bottom share all three vertices (tail corner) they create the same
        # zero-volume triangle twice: drop both copies
        _, inv, cnt = np.unique(np.sort(F, 1), axis=0, return_inverse=True, return_counts=True)
        F = F[cnt[inv.ravel()] == 1]
        vol = self._volume(V, F)
        if vol < 0:
            F = F[:, ::-1]
            vol = -vol
        self.V, self.F, self.volume = V, F, vol
        return V, F

    @staticmethod
    def _volume(V, F):
        a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
        return np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0

    def check_watertight(self):
        e = np.sort(np.vstack([self.F[:, [0, 1]], self.F[:, [1, 2]], self.F[:, [2, 0]]]), 1)
        _, counts = np.unique(e, axis=0, return_counts=True)
        return int((counts != 2).sum())

    # ------------------------------------------------------------------------- hardware
    def features(self):
        p = self.p
        holes = []
        for x0, y, n, pitch in p.INSERT_GROUPS:
            holes.append([(x0 + i * pitch, y) for i in range(n)])
        ap = p.AIREX_PLATE
        r, hwp = ap["rear_corner_r"], ap["half_width"]
        tip_r = ap["tip_half_width"]
        circ = lambda cx, cy, rr: Point(cx, cy).buffer(rr, 64)
        plate = shapely.unary_union([
            circ(ap["x_rear"] + r, hwp - r, r), circ(ap["x_rear"] + r, -(hwp - r), r),
            Point(ap["x_taper_start"], hwp).buffer(0.01), Point(ap["x_taper_start"], -hwp).buffer(0.01),
            circ(ap["x_tip"] - tip_r, 0, tip_r),
        ]).convex_hull
        inner = plate.buffer(-p.PLATE_EDGE_CLEARANCE)
        pk = p.AIREX_PUCK
        pucks = []
        for grp in holes:
            covered = ap["depth"] == "through" and all(inner.contains(Point(h)) for h in grp)
            if covered:
                continue
            ext = max(pk["margin"] - pk["width"] / 2, 0)
            (xa, ya), (xb, yb) = grp[0], grp[-1]
            line = LineString([(xa - ext, ya), (xb + ext, yb)]) if len(grp) > 1 else Point(xa, ya)
            pucks.append(line.buffer(pk["width"] / 2, 32))
        t = p.TRACKS
        tracks = []
        for sgn in (1, -1):
            cy = sgn * t["y"]
            box = shapely.box(t["x0"], cy - t["width"] / 2, t["x1"], cy + t["width"] / 2)
            tracks.append(box.buffer(-t["corner_r"]).buffer(t["corner_r"], 16))
        return dict(holes=holes, plate=plate, pucks=pucks, tracks=tracks)


# ----------------------------------------------------------------------------- outputs
def min_radius(pts, closed=True, step=0.25, chord=2.0):
    """smallest radius of curvature of a 2D polyline (resampled by arc length; 3-point circles)."""
    pts = np.asarray(pts, float)
    if closed:
        pts = np.vstack([pts, pts[:1]])
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    keep = np.r_[True, seg > 1e-9]
    pts = pts[keep]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    t = np.arange(0, s[-1], step)
    q = np.column_stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])])
    k = max(int(chord / step), 1)
    if closed:
        a, b, c = np.roll(q, k, 0), q, np.roll(q, -k, 0)
    else:
        a, b, c = q[:-2 * k], q[k:-k], q[2 * k:]
    A = np.linalg.norm(b - c, axis=1); B = np.linalg.norm(a - c, axis=1); C = np.linalg.norm(a - b, axis=1)
    u, v = b - a, c - a
    area = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) / 2
    r = A * B * C / np.maximum(4 * area, 1e-12)
    i = np.argmin(r)
    return r[i], b[i]


def radius_report(b, stations):
    X, Y, Zt, Zb = b.grid
    out = {}
    out["plan outline"] = min_radius(np.asarray(b.poly.exterior.coords)[:-1])
    # centre line, sampled from the exact surface (not the mesh facets)
    xs = b.L * (1 - np.cos(np.pi * np.linspace(0, 1, 6001))) / 2
    ys = np.zeros_like(xs)
    d = shapely.distance(b.poly.exterior, shapely.points(xs, ys))
    d[[0, -1]] = 0
    zt, zb = b.surfaces(xs, ys, d)
    side = np.vstack([np.column_stack([xs, zt]), np.column_stack([xs[::-1], zb[::-1]])[1:-1]])
    out["side profile (centre line)"] = min_radius(side)
    # sections normal to the outline, all around the board (includes rocker / thickness change)
    ring = b.poly.exterior
    worst = (np.inf, None, None)
    tt = 70.0 * np.linspace(0, 1, 500) ** 2
    for s in np.arange(0, ring.length, 5.0):
        p0 = np.array(ring.interpolate(s).coords[0])
        p1 = np.array(ring.interpolate(s + 0.5).coords[0])
        tvec = (p1 - p0) / np.linalg.norm(p1 - p0)
        n = np.array([-tvec[1], tvec[0]])
        if not b.poly.contains(Point(p0 + 2 * n)):
            n = -n
        P_ = p0[None, :] + tt[:, None] * n[None, :]
        ok = shapely.contains_xy(b.poly, P_[:, 0], P_[:, 1]) | (tt == 0)
        P_, t_ = P_[ok], tt[ok]
        d = shapely.distance(ring, shapely.points(P_[:, 0], P_[:, 1]))
        d[0] = 0
        zt, zb = b.surfaces(P_[:, 0], P_[:, 1], d)
        prof = np.vstack([np.column_stack([t_[::-1], zt[::-1]]), np.column_stack([t_, zb])[1:]])
        r, at = min_radius(prof, closed=False)
        if r < worst[0]:
            worst = (r, at, p0)
    out[f"rail sections (worst at x={worst[2][0]:.0f}, y={worst[2][1]:.0f})"] = worst[:2]
    return out


def write_stl(path, V, F):
    tri = V[F].astype(np.float32)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tri
    with open(path, "wb") as f:
        f.write(b"kitefoil core".ljust(80, b" "))
        f.write(np.uint32(len(F)).tobytes())
        f.write(rec.tobytes())


def write_dxf(path, b, feat, off):
    ox, oy = off
    doc = ezdxf.new("R2010", setup=True)
    msp = doc.modelspace()
    p = b.p
    plate_layer = "AIREX_PLATE_THROUGH" if p.AIREX_PLATE["depth"] == "through" else f"AIREX_PLATE_BOTTOM_{p.AIREX_PLATE['depth']:g}mm"
    layers = {"BLOCK": 8, "OUTLINE": 7, "INSERTS_M6": 1, "TRACKS": 5, plate_layer: 30,
              f"AIREX_PUCK_DECK_{p.AIREX_PUCK['depth']:g}mm": 40}
    for name, col in layers.items():
        doc.layers.add(name, color=col)
    sh = lambda g: [(x + ox, y + oy) for x, y in np.asarray(g.exterior.coords)]
    msp.add_lwpolyline([(0, 0), (p.BLOCK[0], 0), (p.BLOCK[0], p.BLOCK[1]), (0, p.BLOCK[1])], close=True, dxfattribs={"layer": "BLOCK"})
    msp.add_lwpolyline(sh(b.poly), close=True, dxfattribs={"layer": "OUTLINE"})
    msp.add_lwpolyline(sh(feat["plate"]), close=True, dxfattribs={"layer": plate_layer})
    for g in feat["pucks"]:
        msp.add_lwpolyline(sh(g), close=True, dxfattribs={"layer": f"AIREX_PUCK_DECK_{p.AIREX_PUCK['depth']:g}mm"})
    for g in feat["tracks"]:
        msp.add_lwpolyline(sh(g), close=True, dxfattribs={"layer": "TRACKS"})
    for grp in feat["holes"]:
        for x, y in grp:
            msp.add_circle((x + ox, y + oy), p.INSERT_DIA / 2, dxfattribs={"layer": "INSERTS_M6"})
    doc.saveas(path)


def plot_review(b, feat, stats, path):
    p = b.p
    X, Y, Zt, Zb = b.grid
    fig = plt.figure(figsize=(17, 17))
    gs = fig.add_gridspec(4, 2, height_ratios=[2.3, 0.55, 1.5, 1.4], hspace=0.3, wspace=0.12)

    # plan view
    ax = fig.add_subplot(gs[0, :])
    ax.add_patch(plt.Rectangle((-b.x0, -p.BLOCK[1] / 2), p.BLOCK[0], p.BLOCK[1], fc="#f1ede4", ec="#b5ad9a", lw=1, label="foam block"))
    ref = HERE / "reference" / "outline_pdf98.csv"
    if ref.exists():
        r = np.array(list(csv.reader(open(ref)))[1:], float)
        ax.plot(r[:, 0] - b.x0, r[:, 1], "--", c="#8a8a8a", lw=1, label="98 cm board (PDF), aligned at tail")
    ox, oy = b.poly.exterior.xy
    ax.fill(ox, oy, fc="#dfe8f1", ec="#1d3557", lw=2, label="new core outline (pumpboard shape)")
    ax.fill(*feat["plate"].exterior.xy, fc="#f4a261", ec="#c4621d", alpha=0.6, label="Airex plate")
    for i, g in enumerate(feat["pucks"]):
        ax.fill(*g.exterior.xy, fc="#e9c46a", ec="#b38a17", alpha=0.8, label="Airex puck" if i == 0 else None)
    for i, g in enumerate(feat["tracks"]):
        ax.fill(*g.exterior.xy, fc="#457b9d", ec="#1d3557", alpha=0.8, label="tracks (bottom)" if i == 0 else None)
    for grp in feat["holes"]:
        for x, y in grp:
            ax.add_patch(plt.Circle((x, y), p.INSERT_DIA / 2 + 1, fc="k"))
    for xs in stats["stations"]:
        ax.axvline(xs, c="#999", lw=0.6, ls=":")
        w = 2 * b.hw(xs)
        ax.text(xs, -p.BLOCK[1] / 2 + 8, f"{xs:.0f}\nW {w:.0f}", ha="center", va="bottom", fontsize=8, color="#555")
    ax.set_aspect("equal")
    ax.set_xlim(-30, p.BLOCK[0] + 30)
    ax.set_ylim(-p.BLOCK[1] / 2 - 15, p.BLOCK[1] / 2 + 15)
    ax.set_title("Plan view (deck up)  ·  tail ← x [mm] → nose", loc="left")
    ax.legend(loc="upper right", fontsize=8, ncol=3)

    # side view, true scale, with the pumpboard's side profile (scaled to our length x thickness)
    c = p.N_COLS // 2
    zs = stats["z_shift"]
    xr = X[:, 0]
    apex = b.rocker(xr) + b.apex(b.thick(xr)) + zs
    ref = HERE / "reference" / "pumpboard_side.csv"
    pumpboard = np.array(list(csv.reader(open(ref)))[1:], float) if ref.exists() else None
    for row, (x_lo, x_hi), title in [
        (1, (-30, p.BLOCK[0] + 30), f"Side view (true scale)  ·  block height {p.BLOCK[2]:.0f}, board uses {stats['height']:.1f}"),
        (2, (640, p.BLOCK[0] + 10), "Nose detail (true scale)"),
    ]:
        ax = fig.add_subplot(gs[row, :] if row == 1 else gs[row, 0])
        ax.add_patch(plt.Rectangle((-b.x0, 0), p.BLOCK[0], p.BLOCK[2], fc="#f1ede4", ec="#b5ad9a"))
        ax.fill_between(X[:, c], Zb[:, c] + zs, Zt[:, c] + zs, fc="#dfe8f1", ec="#1d3557", lw=1.5, label="centre line")
        ax.plot(xr, apex, c="#e76f51", lw=0.8, label="rail apex (widest point)")
        if pumpboard is not None:
            sx = pumpboard[:, 0] * b.L
            ax.plot(sx, pumpboard[:, 1] * p.THICKNESS + zs, c="#2a9d8f", lw=1, ls="--", label="Pumpboard, scaled to 1100 × 52")
            ax.plot(sx, pumpboard[:, 2] * p.THICKNESS + zs, c="#2a9d8f", lw=1, ls="--")
        if row == 2:
            ax.grid(alpha=0.3)
        ax.set_aspect("equal")
        ax.set_xlim(x_lo, x_hi)
        ax.set_ylim(-3, p.BLOCK[2] + 3)
        ax.set_title(title, loc="left")
        ax.legend(loc="upper left", fontsize=8, ncol=2 if row == 1 else 1)

    # thickness & rocker graph
    ax = fig.add_subplot(gs[3, 0])
    xx = np.linspace(0, b.L, 400)
    ax.plot(xx, b.thick(xx), label="thickness")
    ax.plot(xx, b.rocker(xx), label="bottom rocker")
    ax.plot(xx, b.hw(xx) * 2 / 10, label="width / 10")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    ax.set_xlabel("x from tail [mm]")
    ax.set_title("Distributions [mm]", loc="left")

    # half sections, overlaid, measured from the local flat bottom
    ax = fig.add_subplot(gs[2, 1])
    cmap = plt.cm.viridis
    for k, xs in enumerate(stats["stations"]):
        hw = b.hw(xs)
        yy = hw * np.sin(np.linspace(0, np.pi / 2, 300))
        d = shapely.distance(b.poly.exterior, shapely.points(np.full_like(yy, xs), yy))
        zt, zb = b.surfaces(np.full_like(yy, xs), yy, d)
        z0 = b.rocker(xs)
        col = cmap(k / (len(stats["stations"]) - 1))
        ax.plot(np.concatenate([yy, yy[::-1]]), np.concatenate([zt, zb[::-1]]) - z0, c=col, lw=1.4, label=f"x={xs:.0f}")
    ax.set_aspect("equal")
    ax.set_xlim(0, p.WIDTH / 2 + 5)
    ax.set_ylim(-3, p.THICKNESS + 5)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2, loc="upper left")
    ax.set_title("Half sections (centre line at 0)", loc="left")

    # stats
    ax = fig.add_subplot(gs[3, 1])
    ax.axis("off")
    ax.text(0.02, 1, stats["text"], va="top", family="monospace", fontsize=9.5)
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)


def plot_relief(b, feat, path):
    """Shaded relief of deck and bottom, seen from above / below (rails exaggerated 3x)."""
    p = b.p
    xs = np.arange(-10, b.L + 10, 1.0)
    ys = np.arange(-p.WIDTH / 2 - 10, p.WIDTH / 2 + 10, 1.0)
    X, Y = np.meshgrid(xs, ys)
    inside = shapely.contains_xy(b.poly, X, Y)
    D = np.zeros_like(X)
    D[inside] = shapely.distance(b.poly.exterior, shapely.points(X[inside], Y[inside]))
    Zt, Zb = b.surfaces(X, Y, D)
    ls = LightSource(azdeg=315, altdeg=40)
    fig, axs = plt.subplots(2, 1, figsize=(14, 12))
    for ax, Z, title, flip in [(axs[0], Zt, "Deck (from above)", False), (axs[1], -Zb, "Bottom (from below, mirrored)", True)]:
        Zm = np.where(inside, Z, np.nan)
        fill = np.nanmin(Zm)
        sh = ls.hillshade(np.where(inside, Z, fill), vert_exag=3, dx=1, dy=1)
        img = np.dstack([sh * 0.75 + 0.2, sh * 0.8 + 0.18, sh * 0.85 + 0.15, inside.astype(float)])
        extent = [xs[0], xs[-1], ys[0], ys[-1]]
        ax.imshow(img, origin="lower", extent=extent)
        lv = np.arange(np.floor(np.nanmin(Zm)) + 2.5, np.nanmax(Zm), 5.0)
        ax.contour(X, Y, Zm, levels=lv, colors="k", linewidths=0.3, alpha=0.4)
        geoms = ([feat["plate"]] + feat["pucks"]) if not flip else ([feat["plate"]] + feat["tracks"])
        for g in geoms:
            gx, gy = g.exterior.xy
            ax.plot(gx, gy, c="#c4621d", lw=1)
        for grp in feat["holes"]:
            for hx, hy in grp:
                ax.plot(hx, hy, "k.", ms=3)
        if flip:
            ax.invert_yaxis()
        ax.set_aspect("equal")
        ax.set_title(title + "  ·  contour lines every 5 mm", loc="left")
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    p = P
    b = Board(p)
    V, F = b.build_mesh()
    open_edges = b.check_watertight()
    feat = b.features()

    zmin, zmax = V[:, 2].min(), V[:, 2].max()
    height = zmax - zmin
    z_shift = (p.BLOCK[2] - height) / 2 - zmin
    xs = np.linspace(0, b.L, 4000)
    i_max = np.argmax(b.hw(xs))
    stations = [100, 300, 500, 700, 900, 1000, 1060]
    plate_area = feat["plate"].area / 1e6
    text = "\n".join([
        f"Core length      {b.L:7.1f} mm",
        f"Max width        {2 * b.hw(xs[i_max]):7.1f} mm  at {xs[i_max]:.0f} mm from tail",
        f"Tail @ 305 mm    {2 * b.hw(305):7.1f} mm",
        f"Nose @ 305 mm    {2 * b.hw(b.L - 305):7.1f} mm",
        f"Max thickness    {b.thick(0):7.1f} mm",
        f"Nose rocker      {b.rocker(b.L):7.1f} mm  at the tip ({b.rocker(b.L - 100):.1f} at 100 mm, {b.rocker(b.L - 200):.1f} at 200 mm back)",
        f"Rocker vs pumpboard +{b.p.ROCKER_EXTRA_HEIGHT:.0f} mm higher, starts {b.p.ROCKER_EXTRA_LENGTH:.0f} mm further back",
        f"Nose thickness   {b.thick(b.L - 50):7.1f} mm  50 mm from tip, {b.thick(b.L):.1f} at the tip",
        f"Volume           {b.volume / 1e6:7.2f} L",
        f"Height used      {height:7.1f} / {p.BLOCK[2]:.0f} mm  (z_shift {z_shift:.1f})",
        f"Fits block       {'YES' if height <= p.BLOCK[2] and p.WIDTH <= p.BLOCK[1] and b.L <= p.BLOCK[0] else 'NO'}",
        f"Airex plate      {plate_area * 1e4:7.0f} cm²  ({p.AIREX_PLATE['depth']})",
        f"Airex pucks      {len(feat['pucks']):7d}     (depth {p.AIREX_PUCK['depth']:g} mm from deck)",
        f"Mesh             {len(F):7d} tris, open edges: {open_edges}",
        "",
        f"Min radius (limit {p.MIN_RADIUS:g} mm):",
    ] + [f"  {k:34s} {r:6.1f} mm" for k, (r, at) in radius_report(b, stations).items()])
    stats = dict(stations=stations, z_shift=z_shift, height=height, text=text)

    off = np.array([b.x0, p.BLOCK[1] / 2, z_shift])
    write_stl(OUT / "core.stl", V + off, F)
    write_dxf(OUT / "features.dxf", b, feat, off[:2])
    plot_review(b, feat, stats, OUT / "review.png")
    plot_relief(b, feat, OUT / "relief.png")
    (OUT / "summary.txt").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
