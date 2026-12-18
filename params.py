"""Design parameters for the kitefoil board core. All lengths in mm.

Coordinate system (also used in the STL / DXF exports):
    x = along the board, 0 = tail, LENGTH = nose
    y = across the board, block centre line = BLOCK[1] / 2
    z = height, 0 = underside of the foam block
"""

# --- Foam block --------------------------------------------------------------
BLOCK = (1100.0, 530.0, 100.0)      # length, width, height

# --- Plan shape (outline) ----------------------------------------------------
LENGTH = 1100.0                     # board length (= block length)
WIDTH = 442.0                       # max width; 442 keeps the pumpboard's W/L ratio (0.402)
OUTLINE_CSV = "reference/outline_pumpboard.csv"   # normalized outline traced from the pumpboard photo
OUTLINE_SMOOTH = 1e5     # fairing of the traced outline (0 = raw trace); removes tracing wobbles

# --- Thickness & rocker ------------------------------------------------------
THICKNESS = 52.0                    # max core thickness (constant over the flat standing area); pumpboard SLS = 43

# Side profile = the pumpboard's (traced from its product side shot, scaled to 1100 x 52 mm,
# smoothed), with a bit more rocker: the nose curve is stretched ROCKER_EXTRA_LENGTH further back and
# lifted ROCKER_EXTRA_HEIGHT more at the tip. The deck follows the same curve, so the thickness taper
# stays the pumpboard's and the deck stays flat until the nose.
PUMPBOARD_BOTTOM = [   # (x mm, bottom lift mm)
    (0, 0.0), (600, 0.0), (700, 1.2), (800, 2.9), (850, 4.8), (900, 7.8), (950, 13.2),
    (1000, 21.0), (1040, 30.8), (1060, 37.5), (1080, 46.0), (1100, 58.0),
]
PUMPBOARD_DECK = [     # (x mm, deck rise above THICKNESS)
    (0, 0.0), (750, 0.0), (850, 1.8), (900, 3.6), (950, 5.6), (1000, 9.4), (1040, 14.2),
    (1060, 16.6), (1080, 18.2), (1100, 19.0),
]
ROCKER_EXTRA_HEIGHT = 20.0   # mm more lift at the nose than the pumpboard
ROCKER_EXTRA_LENGTH = 100.0  # the rocker curve starts this much further back
TIP_MIN_THICKNESS = 18.0     # keep at least this much at the tip (room for the 7 mm radius)

# --- Rails / cross section ---------------------------------------------------
# Pumpboard-style rail: flat deck -> deck edge radius -> FLAT tuck (bevel) running down and in to the
# flat bottom. Every convex corner (deck edge, rail apex, tuck/bottom edge, plan outline) is rounded
# to at least MIN_RADIUS.
# (From the pumpboard SLS product shots: ~30-35 mm of rail band is visible from below.)
MIN_RADIUS = 7.0        # no radius anywhere smaller than this (plan outline and cross sections)
PLAN_MIN_RADIUS = 20.0  # plan-view corners (tail corners) at least this round, so the bevel fits around them
DECK_EDGE_R = 15.0      # radius from the flat deck into the rail
SIDE_WALL = 0.0         # vertical side between deck radius and tuck -> widest point = T - 15 - SIDE_WALL
APEX_MIN_FRAC = 0.45    # ...but the widest point never sits lower than this fraction of the thickness
TUCK_W = 34.0           # how far in from the edge the flat tuck meets the bottom (along the rails)
TUCK_W_TAIL = 22.0      # shorter, steeper bevel across the tail end (pumpboard side shot)
TAIL_BLEND = 150.0      # ...blending to TUCK_W over the first 150 mm
# bevel fade towards the nose: (x mm, fraction faded). Starts early and narrows gradually, so the
# line where the bevel meets the flat bottom runs as one smooth curve into the nose (user sketch
# reference/bevel_sketch_on_relief.png), instead of running parallel and then dropping off.
BEVEL_FADE_TABLE = [(0, 0.0), (640, 0.0), (700, 0.04), (750, 0.12), (800, 0.24), (850, 0.40), (900, 0.575),
                    (950, 0.755), (1000, 0.92), (1050, 1.0), (1100, 1.0)]
NOSE_EDGE_R = 12.0      # where the bevel has faded (nose), the bottom edge gets this radius instead
DECK_CROWN = 0.0        # extra deck dome at the centre line (0 = flat deck)

# --- Hardware (copied 1:1 from 98cm_40mm_dick.pdf, measured from the TAIL) ----
INSERT_DIA = 6.0
# insert groups: (x of first hole, y offset from centre line, number of holes, pitch along x)
INSERT_GROUPS = [
    (50.0, 0.0, 3, 30.0),       # centre line, rear
    (215.0, 0.0, 3, 30.0),      # centre line
    (550.0, 0.0, 3, 30.0),      # centre line
    (715.0, 0.0, 3, 30.0),      # centre line, front
    (666.7, 116.7, 3, 30.0),    # front strap, left
    (666.7, -116.7, 3, 30.0),   # front strap, right
]
# US twin tracks: slot from x0 to x1, centred at +/- y, slot width
TRACKS = dict(x0=50.0, x1=318.0, y=45.0, width=23.5, corner_r=5.0)

# --- Airex reinforcement ------------------------------------------------------
# Plate under the tracks (shape from the PDF): rounded rectangle at the tail, tapering to a tip
AIREX_PLATE = dict(x_rear=30.0, half_width=75.0, rear_corner_r=30.0,
                   x_taper_start=330.0, x_tip=645.0, tip_half_width=15.0,
                   depth="through")     # "through" = full core thickness, or a number = pocket depth from the bottom
# Pucks around insert groups that are not already inside the plate (stadium shape)
AIREX_PUCK = dict(margin=20.0, width=40.0, depth=25.0)   # depth = pocket depth from the deck
PLATE_EDGE_CLEARANCE = 12.0   # an insert closer than this to the plate edge gets its own puck

# --- Lamination --------------------------------------------------------------
SKIN_ALLOWANCE = 0.0    # mm to shrink the core everywhere for the laminate (e.g. 1.5); 0 = core = final shape

# --- Mesh resolution ---------------------------------------------------------
N_ROWS = 520            # stations along the board (cosine-spaced, dense at nose & tail)
N_COLS = 221            # points across (cosine-spaced, dense at the rails)
