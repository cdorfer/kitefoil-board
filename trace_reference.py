"""One-off: trace the reference shapes into editable CSV files.

- reference/outline_pumpboard.csv : normalized half-width outline traced from the pumpboard photo
                                  columns: s_norm (0 = tail, 1 = nose), hw_norm (half-width / max half-width)
- reference/outline_pdf98.csv   : exact outline of the 98 cm board from the 1:1 PDF (mm, s from tail, y)
"""
import csv
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image
from scipy.signal import savgol_filter

HERE = Path(__file__).parent
REF = HERE / "reference"
REF.mkdir(exist_ok=True)


def trace_pumpboard():
    im = np.asarray(Image.open(HERE / "input" / "pumpboard-sls-cutout-zoom-1024x1024-1511211497.jpg").convert("L")).astype(float)
    deck = im[:, :512]  # left board = deck view, nose at top
    dark = deck < 200
    rows = np.where(dark.any(1))[0]
    r0, r1 = rows.min(), rows.max()
    hw, s = [], []
    for r in range(r0, r1 + 1):
        xs = np.where(dark[r])[0]
        hw.append((xs.max() - xs.min() + 1) / 2.0)
        s.append(r1 - r + 0.5)  # distance from tail (bottom of image)
    s = np.array(s)[::-1]
    hw = np.array(hw)[::-1]
    length = s.max() + 0.5
    # smooth hw^2 (keeps the round nose tip a proper sqrt-shape)
    hw2 = savgol_filter(hw**2, 21, 3)
    hw = np.sqrt(np.clip(hw2, 0, None))
    s_norm = np.concatenate([[0.0], s / length, [1.0]])
    hw = np.concatenate([[hw[0]], hw, [0.0]])
    hw_norm = hw / hw.max()
    print(f"Pumpboard trace: {length:.0f}px long, {2*hw.max():.0f}px wide, ratio W/L = {2*hw.max()/length:.3f}")
    with open(REF / "outline_pumpboard.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["s_norm", "hw_norm"])
        for a, b in zip(s_norm, hw_norm):
            w.writerow([f"{a:.5f}", f"{b:.5f}"])


def extract_pdf98():
    k = 72 / 25.4  # drawing is 1:1 on A0, PDF points -> mm
    page = pymupdf.open(HERE / "input" / "98cm_40mm_dick.pdf")[0]
    outline = max(page.get_drawings(), key=lambda d: len(d["items"]))
    pts = []
    for it in outline["items"]:
        for q in it[1:]:
            if isinstance(q, pymupdf.Point):
                pts.append(q)
    xs = np.array([p.x for p in pts]); ys = np.array([p.y for p in pts])
    tail, cx = ys.max(), (xs.min() + xs.max()) / 2
    with open(REF / "outline_pdf98.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["s_mm", "y_mm"])
        for x, y in zip(xs, ys):
            w.writerow([f"{(tail - y) / k:.2f}", f"{(x - cx) / k:.2f}"])
    print(f"PDF board: {(ys.max()-ys.min())/k:.1f} x {(xs.max()-xs.min())/k:.1f} mm")


def trace_pumpboard_side():
    """side silhouette from the pumpboard product shot (reference/pumpboard_side.png, tail left).
    Normalized: s = x / length (0 tail .. 1 nose), z = height / flat-area thickness."""
    im = np.asarray(Image.open(REF / "pumpboard_side.png").convert("RGB")).astype(int)
    fg = np.abs(im - im[2, 2]).sum(2) > 40
    cols = np.where(fg.any(0))[0]
    c0, c1 = cols.min(), cols.max()
    top = np.array([np.where(fg[:, c])[0].min() for c in range(c0, c1 + 1)], float)
    bot = np.array([np.where(fg[:, c])[0].max() for c in range(c0, c1 + 1)], float)
    mid = slice(int(0.15 * len(top)), int(0.55 * len(top)))     # flat standing area
    base, deck = np.median(bot[mid]), np.median(top[mid])
    T = base - deck
    s = (np.arange(c0, c1 + 1) - c0) / (c1 - c0)
    with open(REF / "pumpboard_side.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["s_norm", "bottom_norm", "top_norm"])
        for a, b_, t_ in zip(s, (base - bot) / T, (base - top) / T):
            w.writerow([f"{a:.4f}", f"{b_:.4f}", f"{t_:.4f}"])
    print(f"Pumpboard side: {c1 - c0} px long, thickness {T:.1f} px  (T/L = {T / (c1 - c0):.4f})")


if __name__ == "__main__":
    trace_pumpboard_side()
    trace_pumpboard()
    extract_pdf98()
