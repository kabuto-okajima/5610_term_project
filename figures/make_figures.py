"""Draw the paper figures as standalone SVG files in this folder.

  layouts.svg                 the three layouts with one highlighted peer (Figure 1)
  link-recovery-by-wait.svg   four-observer recall at five fixed waits (Figure 2)
  missing-link-example.svg    one outage judged on the map and on the recorded wiring (Figure 3)

Usage (from the repository root): python3 figures/make_figures.py
Needs only the Python standard library. Figures 1 and 3 read the raw traces in observe/results/
(see figures/examples.py); export PDFs with figures/export_pdf.py.
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent

INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e3e3e3", "#ffffff"
FONT = "font-family='Helvetica, Arial, sans-serif'"


def svg(width, height, body):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' "
            f"viewBox='0 0 {width} {height}' {FONT}>\n"
            f"<rect width='{width}' height='{height}' fill='{SURFACE}'/>\n{body}\n</svg>\n")


def text(x, y, s, size=11, fill=INK, anchor="start", weight="normal"):
    return (f"<text x='{x:.1f}' y='{y:.1f}' font-size='{size}' fill='{fill}' "
            f"text-anchor='{anchor}' font-weight='{weight}'>{s}</text>")


# Figure 2: four-observer recall by fixed per-hop wait, one panel per layout

WAITS = [("H-delay1", 1), ("G-delay2", 2), ("F-delay5", 5), ("C-aligned-delay10", 10), ("E-aligned-delay30", 30)]


def link_recovery_by_wait():
    sweep = json.loads((ROOT / "observe/results/sweep-nominal.json").read_text())

    def series(layout, level):
        return [sweep[c]["edges"][layout]["4"][level]["recall"] * 100 for c, _ in WAITS]

    width, height = 336, 196
    pw, top, ph, lo, hi = 136, 20, 124, 30, 100
    lefts = [36, 36 + pw + 22]
    titles = {"ring-4": "(a) Four-neighbor ring", "rewired-4": "(b) Rewired"}
    parts = [f"<text x='9' y='{top + ph / 2:.1f}' font-size='9.5' fill='{INK}' text-anchor='middle' "
             f"transform='rotate(-90 9 {top + ph / 2:.1f})'>Links recovered (recall, %)</text>"]
    for layout, left in zip(("ring-4", "rewired-4"), lefts):
        def x(i):
            return left + 8 + i * (pw - 16) / (len(WAITS) - 1)

        def y(v):
            return top + ph - (v - lo) / (hi - lo) * ph

        parts.append(text(left + pw / 2, top - 8, titles[layout], 9.5, INK, "middle"))
        for tick in range(40, hi + 1, 20):
            parts.append(f"<line x1='{left}' x2='{left + pw}' y1='{y(tick):.1f}' y2='{y(tick):.1f}' "
                         f"stroke='{GRID}' stroke-width='0.8'/>")
            if left == lefts[0]:
                parts.append(text(left - 4, y(tick) + 3, tick, 8.5, INK2, "end"))
        parts.append(f"<line x1='{left}' x2='{left + pw}' y1='{top + ph}' y2='{top + ph}' stroke='{INK2}' "
                     f"stroke-width='0.8'/>")
        for i, (_, wait) in enumerate(WAITS):
            parts.append(text(x(i), top + ph + 11, wait, 8.5, INK2, "middle"))

        # reference levels: links the rule can reach (dotted) and the observers' own links (O0, dashed)
        cap = sweep["E-aligned-delay30"]["edges"][layout]["4"]["ideal"]["recall"] * 100
        own = sweep["E-aligned-delay30"]["edges"][layout]["4"]["O0"]["recall"] * 100
        for v, dash in ((cap, "1.5 2"), (own, "4 2.5")):
            parts.append(f"<line x1='{left}' x2='{left + pw}' y1='{y(v):.1f}' y2='{y(v):.1f}' stroke='{INK2}' "
                         f"stroke-width='0.9' stroke-dasharray='{dash}'/>")
        parts.append(text(left + 3, y(cap) - 3, f"reachable {cap:.1f}", 8, INK2))
        parts.append(text(left + pw - 3, y(own) + 10, f"O0 {own:.1f}", 8, INK2, "end"))

        for level, color, filled in (("O1", "#8a8a8a", False), ("O2", INK, True)):
            pts = [(x(i), y(v)) for i, v in enumerate(series(layout, level))]
            path = " ".join(f"{'M' if i == 0 else 'L'}{px:.1f},{py:.1f}" for i, (px, py) in enumerate(pts))
            parts.append(f"<path d='{path}' fill='none' stroke='{color}' stroke-width='1.4' "
                         f"stroke-linejoin='round'/>")
            for px, py in pts:
                parts.append(f"<circle cx='{px:.1f}' cy='{py:.1f}' r='2.6' fill='{color if filled else SURFACE}' "
                             f"stroke='{color}' stroke-width='1.1'/>")
    parts.append(text(lefts[0] + pw + 11, top + ph + 25, "Per-hop wait (ms)", 9.5, INK, "middle"))

    # legend
    ly, lx = height - 8, 40
    for label, color, filled in (("O2: all copies", INK, True), ("O1: first copies", "#8a8a8a", False)):
        parts.append(f"<line x1='{lx}' x2='{lx + 16}' y1='{ly - 3}' y2='{ly - 3}' stroke='{color}' stroke-width='1.4'/>")
        parts.append(f"<circle cx='{lx + 8}' cy='{ly - 3}' r='2.6' fill='{color if filled else SURFACE}' "
                     f"stroke='{color}' stroke-width='1.1'/>")
        parts.append(text(lx + 21, ly, label, 8.5, INK))
        lx += 98
    parts.append(f"<line x1='{lx}' x2='{lx + 16}' y1='{ly - 3}' y2='{ly - 3}' stroke='{INK2}' stroke-width='0.9' "
                 f"stroke-dasharray='1.5 2'/>")
    parts.append(text(lx + 21, ly, "reachable links", 8.5, INK))
    (OUT / "link-recovery-by-wait.svg").write_text(svg(width, height, "\n".join(parts)))


# Figure 3: one outage that halts the map but not the recorded wiring

def missing_link_example():
    """The same outage judged on the observers' map (a) and on the recorded wiring (b)."""
    ex = json.loads((OUT / "examples.json").read_text())["attack"]
    order, removed, observers = ex["order"], set(ex["removed"]), set(ex["observers"])
    edges = [tuple(sorted(e)) for e in ex["true_edges"]]
    missed = {tuple(sorted(e)) for e in ex["missed"]}
    group_of = {n: i for i, g in enumerate(ex["map_groups"]) for n in g}
    idx = {n: i for i, n in enumerate(order)}
    (ma, mb), = missed
    labelled = removed | observers | {ma, mb}
    gray, faint = "#9a9a9a", "#dddddd"

    width, height, r, nr, cy = 336, 214, 62, 6.5, 96
    sizes = sorted((len(g) for g in ex["map_groups"]), reverse=True)
    panels = [("(a) On the observers' map", f"groups of {sizes[0]} and {sizes[1]}: no quorum", True),
              ("(b) On the recorded wiring", f"one group of {sum(sizes)}: quorum possible", False)]
    parts = []
    for k, (title, note, on_map) in enumerate(panels):
        cx = 84 + 168 * k
        pos = {n: (cx + r * math.sin(2 * math.pi * i / len(order)),
                   cy - r * math.cos(2 * math.pi * i / len(order))) for i, n in enumerate(order)}

        def link(a, b, stroke, w, dash=None, pull=None):
            (x1, y1), (x2, y2) = pos[a], pos[b]
            gap = min((idx[a] - idx[b]) % len(order), (idx[b] - idx[a]) % len(order))
            if pull is None:
                pull = 1 if gap == 1 else 0.76    # skip links bow inward so they clear the peer between
            qx, qy = cx + ((x1 + x2) / 2 - cx) * pull, cy + ((y1 + y2) / 2 - cy) * pull
            d = f" stroke-dasharray='{dash}'" if dash else ""
            return (f"<path d='M{x1:.1f},{y1:.1f} Q{qx:.1f},{qy:.1f} {x2:.1f},{y2:.1f}' fill='none' "
                    f"stroke='{stroke}' stroke-width='{w}'{d}/>")

        for e in edges:
            if e not in missed:
                gone = bool(set(e) & removed)
                parts.append(link(*e, faint if gone else gray, 0.7 if gone else 1.0))
        if not on_map:                               # the link the map lacks, drawn outside the ring
            parts.append(link(ma, mb, INK, 2.4, pull=1.5))
        for n, (x, y) in pos.items():
            if n in observers:
                parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{nr + 2.6:.1f}' fill='{SURFACE}' "
                             f"stroke='{INK}' stroke-width='0.8'/>")
            if n in removed:
                parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{nr}' fill='{SURFACE}' stroke='{gray}' "
                             f"stroke-width='0.9' stroke-dasharray='1.6 1.2'/>")
                ink = gray
            else:
                black = not on_map or group_of[n] == 0
                parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{nr}' fill='{INK if black else SURFACE}' "
                             f"stroke='{INK}' stroke-width='0.9'/>")
                ink = SURFACE if black else INK
            if n in labelled:
                parts.append(text(x, y + 2.7, n, 7.5, ink, "middle", "bold"))
        parts.append(text(cx, 12, title, 9, INK, "middle", "bold"))
        parts.append(text(cx, 182, note, 8.5, INK, "middle"))

    # legend
    y, parts_x = 202, [14, 104, 196]
    parts += [f"<circle cx='{parts_x[0]}' cy='{y - 3}' r='4.5' fill='{SURFACE}' stroke='{gray}' "
              f"stroke-dasharray='1.6 1.2'/>", text(parts_x[0] + 8, y, "absent peer", 8, INK),
              f"<circle cx='{parts_x[1]}' cy='{y - 3}' r='4.5' fill='{SURFACE}' stroke='{INK}'/>"
              f"<circle cx='{parts_x[1]}' cy='{y - 3}' r='7' fill='none' stroke='{INK}' stroke-width='0.8'/>",
              text(parts_x[1] + 10, y, "observer", 8, INK),
              f"<line x1='{parts_x[2] - 6}' x2='{parts_x[2] + 8}' y1='{y - 3}' y2='{y - 3}' stroke='{INK}' "
              f"stroke-width='2.4'/>", text(parts_x[2] + 12, y, f"{ma}\u2013{mb}, missing from the map", 8, INK)]
    (OUT / "missing-link-example.svg").write_text(svg(width, height, "\n".join(parts)))


# Figure 1: the three layouts, drawn with the placement and rewiring of one recorded seed

LAYOUT_SEED = 561000


def layouts():
    import random
    nodes = "ABCDEFGHIJKLMNOPQRS"
    order = list(nodes)
    random.Random(f"{LAYOUT_SEED}/position").shuffle(order)   # as in observe/collect.py
    config = ROOT / f"observe/results/E-aligned-delay30/{LAYOUT_SEED}-rewired-4/config.json"
    rewired = {tuple(sorted(e)) for e in json.loads(config.read_text())["edges"]}

    def ring(k):
        n = len(order)
        return {tuple(sorted((order[i], order[(i + j) % n]))) for i in range(n) for j in range(1, k // 2 + 1)}

    # highlight the peer whose rewired neighbors sit farthest from it around the circle
    idx = {p: i for i, p in enumerate(order)}

    def spread(p):
        return sum(min((idx[q] - idx[p]) % 19, (idx[p] - idx[q]) % 19)
                   for e in rewired if p in e for q in e if q != p)
    focus = max(order, key=lambda p: (spread(p), p))
    start = idx[focus]
    order = order[start:] + order[:start]                       # focus peer at the top
    idx = {p: i for i, p in enumerate(order)}

    panels = [("(a)", ring(2)), ("(b)", ring(4)), ("(c)", rewired)]
    width, height, pw, r, cy = 336, 132, 112, 44, 56
    parts = []
    for k, (label, edges) in enumerate(panels):
        cx = pw * k + pw / 2
        pos = {p: (cx + r * math.sin(2 * math.pi * i / 19), cy - r * math.cos(2 * math.pi * i / 19))
               for i, p in enumerate(order)}
        near = {q for e in edges if focus in e for q in e if q != focus}
        for a, b in sorted(edges, key=lambda e: (focus in e, e)):
            (x1, y1), (x2, y2) = pos[a], pos[b]
            hot = focus in (a, b)
            # chords between non-adjacent peers bow toward the center so they stay apart from the rim
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            d = math.hypot(mx - cx, my - cy)
            gap = min((idx[a] - idx[b]) % 19, (idx[b] - idx[a]) % 19)
            pull = 1 if gap == 1 or d <= 0.62 * r else 0.62 * r / d
            qx, qy = cx + (mx - cx) * pull, cy + (my - cy) * pull
            parts.append(f"<path d='M{x1:.1f},{y1:.1f} Q{qx:.1f},{qy:.1f} {x2:.1f},{y2:.1f}' fill='none' "
                         f"stroke='{INK if hot else '#b4b4b4'}' stroke-width='{1.3 if hot else 0.8}'/>")
        for p, (x, y) in pos.items():
            fill = INK if p == focus else ("#7a7a7a" if p in near else SURFACE)
            stroke = INK if p == focus or p in near else "#7a7a7a"
            parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='3.3' fill='{fill}' stroke='{stroke}' "
                         f"stroke-width='0.9'/>")
        parts.append(text(cx, 124, label, 10, INK, "middle"))
    (OUT / "layouts.svg").write_text(svg(width, height, "\n".join(parts)))


if __name__ == "__main__":
    layouts()
    link_recovery_by_wait()
    missing_link_example()
