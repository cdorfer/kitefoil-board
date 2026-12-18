# Parametric Kitefoil Board & Pumpfoil Board Generator for CNC and Carbon Builds

Design your own **kitefoil board** or **pumpfoil board** in Python and export files for **CNC milling** the foam core: a watertight **STL** of the 3D shape and a **DXF** with the pockets, foil tracks and insert positions. The core is meant to be laminated in **carbon fibre and epoxy** as a DIY sandwich board.

All dimensions live in one file, [`params.py`](params.py). Change a number, run one command, and you get new CNC files and drawings.

![Kitefoil board plan view, side view, rocker and rail cross sections](out/review.png)

## Features

- **Parametric board shape:** length, width, thickness, rocker, rails, bevel and deck crown
- **CNC-ready exports:** STL for 3D roughing and finishing, layered DXF for 2D pocketing, both in millimetres and in the same block coordinates
- **Foil mount:** US twin tracks, 90 mm apart
- **Footstrap and centre-line inserts:** 18 positions in 6 groups
- **Airex reinforcement:** a plate under the foil tracks and pucks around the other inserts
- **Laminate allowance:** shrink the core to make room for the carbon skin
- **Built-in checks:** volume, fit inside the foam block, open mesh edges and minimum radius

## Default board

| Specification | Value |
|---|---|
| Length × width | 1100 × 442 mm |
| Maximum thickness | 52 mm |
| Volume | 19.4 L |
| Nose rocker | 78 mm at the tip |
| Deck | Flat standing area, no crown |
| Rails | Rounded deck edge with a flat bevel underneath, fading out towards the nose |
| Foil mount | US twin tracks, 90 mm apart |
| Foam block | 1100 × 530 × 100 mm |

## Quick start

Developed with Python 3.12.

```bash
python3 -m venv .venv
.venv/bin/pip install numpy scipy matplotlib shapely ezdxf
.venv/bin/python board.py
```

The results are written to `out/`:

| File | Contents |
|---|---|
| `core.stl` | Watertight 3D surface of the foam core, without pockets or holes |
| `features.dxf` | 2D outline, tracks, inserts and Airex pockets on separate layers |
| `review.png` | Plan view, side view, cross sections and key numbers |
| `relief.png` | Shaded relief of the deck and bottom |
| `summary.txt` | Dimensions, volume and check results |

To keep several board designs, copy `params.py` and pass the module name without `.py`:

```bash
cp params.py params_light.py
.venv/bin/python board.py params_light
```

Each run overwrites the files in `out/`.

## Customize your foil board

These are the most useful settings in [`params.py`](params.py). All lengths are in millimetres.

| Parameter | What it controls |
|---|---|
| `BLOCK` | Size of the foam block |
| `LENGTH`, `WIDTH`, `THICKNESS` | Main board dimensions |
| `OUTLINE_CSV` | Plan shape, as a normalized outline |
| `PUMPBOARD_BOTTOM`, `PUMPBOARD_DECK` | Base side profile |
| `ROCKER_EXTRA_HEIGHT`, `ROCKER_EXTRA_LENGTH` | Extra nose rocker |
| `DECK_EDGE_R`, `TUCK_W`, `BEVEL_FADE_TABLE` | Rail and bevel shape |
| `MIN_RADIUS` | Target minimum radius for rounded edges |
| `TRACKS`, `INSERT_GROUPS` | Foil tracks and insert positions |
| `AIREX_PLATE`, `AIREX_PUCK` | Reinforcement size and pocket depth |
| `SKIN_ALLOWANCE` | Amount to shrink the core for the laminate |

The side profile tables, bevel fade and hardware positions are in absolute millimetres. If you change `LENGTH`, update them too.

## CNC milling the foam core

Both exports use the same coordinates: **x** runs from tail to nose, **y** across the board, and **z = 0** is the underside of the foam block. The board is centred in the block's width and height.

| DXF layer | Use |
|---|---|
| `BLOCK` | Foam block, for alignment |
| `OUTLINE` | Board outline |
| `TRACKS` | Slots for the US tracks, from the bottom |
| `INSERTS_M6` | Insert positions, drawn as 6 mm circles |
| `AIREX_PLATE_THROUGH` | Cut-out for the Airex plate, through the full core |
| `AIREX_PUCK_DECK_25mm` | Pockets for the Airex pucks, 25 mm deep from the deck |

The Airex layer names change with the depths set in `params.py`.

Before you cut:

- Create the toolpaths in your own CAM software. This project does not generate G-code.
- Plan how to hold the part and how to register it when you flip it. The default board is exactly as long as the block, so there is **no spare foam at the nose and tail** for holding tabs.
- Set the track slot depth to suit your hardware. The DXF does not define it.
- Measure your own tracks, inserts and foil mast plate, and compare them with the drawing.

## Carbon fibre lamination

By default `SKIN_ALLOWANCE` is `0`, so the core has the final board dimensions and the carbon laminate adds to them. To keep the finished size, set it to your expected skin thickness, for example `1.5` for 1.5 mm.

The design includes Airex reinforcement around the foil tracks and inserts. It does **not** include a carbon layup schedule or a strength calculation. Choose the laminate for your rider weight, foil and riding style.

![Shaded relief of the foil board deck and bottom with Airex reinforcement outlines](out/relief.png)

## FAQ

### Can I use it for both kitefoiling and pumpfoiling?

Yes, the shape is parametric. The default outline and side profile are based on a pumpboard, with more nose rocker added. Adjust the size, volume and rocker to suit your use.

### Can I build the board without a CNC machine?

The generator is made for CNC milling, but you can print the DXF outline at 1:1 as a template and use the cross sections as a guide for hand shaping.

### Which foils fit?

The tracks are laid out for foils that mount to US twin tracks with 90 mm spacing. Check your mast plate before cutting.

## Project structure

```text
board.py             builds the shape, runs the checks and writes the exports
params.py            all design parameters
trace_reference.py   one-off tool that traced the reference shapes
reference/           traced outlines and side profile (CSV)
out/                 generated CNC files and drawings
```

You don't need `trace_reference.py` to generate a board. Its source images and PDF are not included; it also requires `pymupdf` and `pillow`.

## Disclaimer

This is a DIY design, provided without any guarantee of fit or strength. Check all dimensions before milling, and test your board carefully before you rely on it on the water.

## License

Released under the [MIT License](LICENSE).
