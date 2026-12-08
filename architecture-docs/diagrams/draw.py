"""Draw the root README's three pictures, each in a light and a dark version, into this folder.

    python -I architecture-docs/diagrams/draw.py                the six .svg files
    python -I architecture-docs/diagrams/draw.py --fraud-only   the same, with no next-action row in before-after

One source for both themes, so the twins cannot drift. Change a picture here, not in the .svg files. GitHub shows
them about 830 px wide on a desktop and about 358 px on a phone, so no text is under 20 px in the 720-wide viewBox.
"""
import math
import pathlib
import sys

OUT = pathlib.Path(__file__).resolve().parent
FRAUD_ONLY = "--fraud-only" in sys.argv
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
LIGHT = dict(bg="#FFFFFF", frame="#E3E8EE", ink="#08223B", muted="#4E5D70", hair="#B8C2CE", dot="#C9D1DA",
             soft="#F7F9FB", panel="#E3E8EE", paper="#FFFFFF", gold="#E8A317", goldtext="#8A5F11")
DARK = dict(bg="#0D1117", frame="#30363D", ink="#E6EDF3", muted="#9DA7B3", hair="#4A5563", dot="#5B6675",
            soft="#161B22", panel="#30363D", paper="#161B22", gold="#E8A317", goldtext="#F0C35A")
W = 720
COLS = [108, 276, 444, 612]


def svg(p, h, title, desc, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" '
            f'font-family="{SANS}">\n<title>{title}</title>\n<desc>{desc}</desc>\n<defs>\n'
            f'<marker id="arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerUnits="userSpaceOnUse" markerWidth="13" '
            f'markerHeight="13" orient="auto-start-reverse"><path d="M0 1 L9 5 L0 9 Z" fill="{p["muted"]}"/></marker>\n'
            f'</defs>\n<rect x="0.5" y="0.5" width="{W - 1}" height="{h - 1}" rx="12" fill="{p["bg"]}" stroke="{p["frame"]}"/>\n'
            f'{body}</svg>\n')


def text(x, y, s, fill, size=20, weight=400, anchor="middle", family=None):
    fam = f' font-family="{family}"' if family else ""
    return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{fam}>{s}</text>\n'


def head(p, cx, title, lines):
    out = text(cx, 52, title, p["ink"], 24, 700)
    for i, ln in enumerate(lines):
        out += text(cx, 80 + 24 * i, ln, p["muted"])
    return out


def flow(p, d, dashed=False):
    dash = ' stroke-dasharray="7 7"' if dashed else ' marker-end="url(#arrow)"'
    return f'<path d="{d}" fill="none" stroke="{p["muted"]}" stroke-width="2.25" stroke-linecap="round"{dash}/>\n'


def at(x, y, inner):
    return f'<g transform="translate({x} {y})">\n{inner}</g>\n'


# The four symbols from the website's drawing, each in a 120 by 100 box.
def g_graph(p):
    e = [(16, 22, 44, 10), (44, 10, 84, 12), (84, 12, 108, 36), (108, 36, 104, 74), (104, 74, 70, 90), (70, 90, 30, 84),
         (30, 84, 8, 54), (8, 54, 16, 22), (16, 22, 46, 40), (44, 10, 46, 40), (84, 12, 76, 44), (108, 36, 76, 44),
         (104, 74, 76, 44), (70, 90, 60, 66), (30, 84, 60, 66), (8, 54, 46, 40)]
    out = f'<g stroke="{p["hair"]}" stroke-width="1.75">' + "".join(
        f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}"/>' for a, b, c, d in e) + "</g>\n"
    out += f'<circle cx="61" cy="50" r="28" fill="none" stroke="{p["ink"]}" stroke-width="1.5" stroke-dasharray="4 4"/>\n'
    out += (f'<g stroke="{p["ink"]}" stroke-width="2.25"><line x1="46" y1="40" x2="76" y2="44"/>'
            f'<line x1="76" y1="44" x2="60" y2="66"/><line x1="60" y1="66" x2="46" y2="40"/></g>\n')
    outer = [(16, 22), (44, 10), (84, 12), (108, 36), (104, 74), (70, 90), (30, 84), (8, 54)]
    out += f'<g fill="{p["dot"]}">' + "".join(f'<circle cx="{x}" cy="{y}" r="5.5"/>' for x, y in outer) + "</g>\n"
    out += f'<g fill="{p["ink"]}">' + "".join(f'<circle cx="{x}" cy="{y}" r="6.5"/>' for x, y in [(46, 40), (76, 44), (60, 66)]) + "</g>\n"
    return out


def g_file(p):
    return (f'<path d="M32 5 H76 L92 21 V95 H32 Z" fill="{p["paper"]}" stroke="{p["muted"]}" stroke-width="1.75" stroke-linejoin="round"/>\n'
            f'<path d="M76 5 V21 H92" fill="none" stroke="{p["muted"]}" stroke-width="1.75" stroke-linejoin="round"/>\n'
            f'<g stroke="{p["ink"]}" stroke-width="2.25"><line x1="49" y1="34" x2="74" y2="40"/><line x1="74" y1="40" x2="60" y2="58"/>'
            f'<line x1="60" y1="58" x2="49" y2="34"/></g>\n'
            f'<g fill="{p["ink"]}"><circle cx="49" cy="34" r="6"/><circle cx="74" cy="40" r="6"/><circle cx="60" cy="58" r="6"/></g>\n'
            f'<g stroke="{p["dot"]}" stroke-width="3.5" stroke-linecap="round"><line x1="44" y1="76" x2="80" y2="76"/>'
            f'<line x1="44" y1="86" x2="68" y2="86"/></g>\n')


def g_models(p):
    a, b, c = [(24, 26), (24, 50), (24, 74)], [(60, 16), (60, 39), (60, 62), (60, 84)], [(96, 38), (96, 64)]
    lines = [(x1, y1, x2, y2) for x1, y1 in a for x2, y2 in b] + [(x1, y1, x2, y2) for x1, y1 in b for x2, y2 in c]
    out = f'<g stroke="{p["hair"]}" stroke-width="1.4">' + "".join(
        f'<line x1="{w}" y1="{x}" x2="{y}" y2="{z}"/>' for w, x, y, z in lines) + "</g>\n"
    out += f'<g fill="{p["dot"]}">' + "".join(f'<circle cx="{x}" cy="{y}" r="6"/>' for x, y in a + b) + "</g>\n"
    out += f'<g fill="{p["ink"]}">' + "".join(f'<circle cx="{x}" cy="{y}" r="7"/>' for x, y in c) + "</g>\n"
    return out


def card(p, x, mark):
    """A card with three rows: a square with a mark in it, then a line. x is the card's left edge."""
    out = f'<rect x="{x}" y="6" width="80" height="88" rx="8" fill="{p["paper"]}" stroke="{p["muted"]}" stroke-width="1.75"/>\n'
    for y, w in [(21, 36), (44, 30), (67, 24)]:
        out += f'<rect x="{x + 10}" y="{y}" width="14" height="14" rx="3" fill="{p["ink"]}"/>\n'
        cx, cy = x + 17, y + 7
        d = (f"M{cx - 4} {cy} L{cx - 1.2} {cy + 2.8} L{cx + 3.5} {cy - 3}" if mark == "check"
             else f"M{cx - 3.5} {cy} H{cx + 3.5} M{cx} {cy - 3.5} V{cy + 3.5}")
        out += f'<path d="{d}" fill="none" stroke="{p["paper"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>\n'
        out += f'<line x1="{x + 32}" y1="{y + 7}" x2="{x + 32 + w}" y2="{y + 7}" stroke="{p["dot"]}" stroke-width="3.5" stroke-linecap="round"/>\n'
    return out


def g_review(p):
    """The review: the card, and the person who confirms, in gold."""
    return card(p, 8, "check") + (
        f'<g fill="{p["gold"]}" stroke="{p["bg"]}" stroke-width="3" paint-order="stroke">'
        f'<path d="M80 96 Q80 74 99 74 Q118 74 118 96 Z"/><circle cx="99" cy="61" r="10"/></g>\n')


def g_agent(p):
    return (f'<rect x="14" y="14" width="92" height="72" rx="10" fill="{p["paper"]}" stroke="{p["muted"]}" stroke-width="1.75"/>\n'
            f'<path d="M32 38 L46 50 L32 62" fill="none" stroke="{p["ink"]}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>\n'
            f'<line x1="56" y1="62" x2="84" y2="62" stroke="{p["ink"]}" stroke-width="3" stroke-linecap="round"/>\n')


def g_person(p):
    return (f'<g fill="{p["gold"]}"><circle cx="60" cy="30" r="17"/><path d="M24 96 Q24 54 60 54 Q96 54 96 96 Z"/></g>\n'
            f'<circle cx="92" cy="74" r="15" fill="{p["ink"]}" stroke="{p["bg"]}" stroke-width="3"/>\n'
            f'<path d="M85 74 L90.5 79.5 L99.5 68.5" fill="none" stroke="{p["bg"]}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>\n')


def round_trip(p):
    b = "".join(head(p, cx, t, ln) for cx, (t, ln) in zip(COLS, [
        ("Neo4j", ["the master", "graph"]), ("Relate store", ["a copy of", "the subgraph"]),
        ("Models", ["maps and GNNs", "on the copy"]), ("Review", ["a person", "confirms"])], strict=True))
    for cx, g in zip(COLS, [g_graph, g_file, g_models, g_review], strict=True):
        b += at(cx - 60, 126, g(p))
    b += flow(p, "M166 176 H238") + flow(p, "M318 176 H392") + flow(p, "M496 176 H550")
    b += text(202, 162, "pull", p["muted"], 20, 400, family=MONO)
    b += flow(p, "M600 236 V274 Q600 288 586 288 H122 Q108 288 108 274 V238")
    b += f'<rect x="322" y="272" width="76" height="32" fill="{p["bg"]}"/>\n'
    b += text(360, 295, "push", p["muted"], 20, 400, family=MONO)
    return svg(p, 326, "The round trip",
               "A subgraph is pulled from Neo4j into a Relate store. Graph models, the maps and the graph neural "
               "networks, run on the copy. A person reviews the dry run and confirms. The results are pushed back to Neo4j.", b)


def who_can_push(p):
    b = "".join(head(p, cx, t, ln) for cx, (t, ln) in zip(COLS, [
        ("Agent", ["runs the loop,", "asks to push"]), ("Dry run", ["every change,", "listed first"]),
        ("A person", ["reads it,", "confirms"]), ("Neo4j", ["written only", "after that"])], strict=True))
    b += at(COLS[0] - 60, 126, g_agent(p)) + at(COLS[1] - 60, 126, card(p, 20, "plus"))
    b += at(COLS[2] - 60, 126, g_person(p)) + at(COLS[3] - 60, 126, g_graph(p))
    b += flow(p, "M170 176 H232") + flow(p, "M320 176 H400") + flow(p, "M500 176 H552")
    b += text(201, 162, "asks", p["muted"], 20, 400, family=MONO) + text(526, 162, "push", p["muted"], 20, 400, family=MONO)
    b += flow(p, "M108 222 V274 Q108 288 122 288 H286", dashed=True)
    b += f'<line x1="296" y1="274" x2="296" y2="302" stroke="{p["ink"]}" stroke-width="3.5" stroke-linecap="round"/>\n'
    b += text(314, 295, "no push without a confirm", p["muted"], 20, 400, anchor="start")
    return svg(p, 326, "Who can push",
               "An agent runs the loop and asks for the push. The dry run lists every change first. A person reads it "
               "and confirms. Only after that is anything written to Neo4j: by default there is no push without a confirm.", b)


def legend(p, x, y, rows, gold):
    """Rows of a glyph and a label. gold rows are what the push adds."""
    out = ""
    col = p["gold"] if gold else p["ink"]
    for i, (glyph, label) in enumerate(rows):
        cy = y + 34 * i
        if glyph == "dot":
            out += f'<circle cx="{x}" cy="{cy - 7}" r="7" fill="{col}"/>\n'
        elif glyph == "smalldot":
            out += f'<circle cx="{x}" cy="{cy - 7}" r="4.5" fill="{p["dot"] if not gold else col}"/>\n'
        elif glyph == "square":
            out += f'<rect x="{x - 7}" y="{cy - 14}" width="14" height="14" rx="3" fill="{p["dot"]}"/>\n'
        elif glyph == "line":
            out += f'<line x1="{x - 8}" y1="{cy - 7}" x2="{x + 8}" y2="{cy - 7}" stroke="{col}" stroke-width="2.5" stroke-linecap="round"/>\n'
        elif glyph == "ring":
            out += f'<circle cx="{x}" cy="{cy - 7}" r="7.5" fill="none" stroke="{col}" stroke-width="2.25" stroke-dasharray="4 3"/>\n'
        elif glyph == "flag":
            out += f'<path d="M{x} {cy - 16} L{x + 9} {cy} H{x - 9} Z" fill="{col}"/>\n'
        elif glyph == "tree":
            out += (f'<path d="M{x} {cy - 15} V{cy - 8} M{x - 8} {cy - 1} V{cy - 8} H{x + 8} V{cy - 1}" fill="none" stroke="{col}" '
                    f'stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round"/>\n')
        elif glyph == "path":
            out += (f'<path d="M{x - 9} {cy - 2} L{x - 3} {cy - 12} L{x + 3} {cy - 4} L{x + 9} {cy - 13}" fill="none" stroke="{col}" '
                    f'stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round"/>\n')
        elif glyph == "next":
            out += (f'<path d="M{x - 9} {cy - 7} H{x + 7} M{x + 2} {cy - 13} L{x + 8} {cy - 7} L{x + 2} {cy - 1}" fill="none" stroke="{col}" '
                    f'stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round"/>\n')
        out += text(x + 18, cy, label, p["goldtext"] if gold else p["muted"], 20, 600 if gold else 400, anchor="start")
    return out


def panel(p, x, y, title):
    return (f'<rect x="{x}" y="{y}" width="324" height="190" rx="10" fill="{p["soft"]}" stroke="{p["panel"]}"/>\n'
            + text(x + 16, y + 32, title, p["muted"], 20, 600, anchor="start"))


def ring_graph(p, cx, cy, after):
    pts = [(cx + 46 * math.cos(math.radians(-90 + 72 * k)), cy + 46 * math.sin(math.radians(-90 + 72 * k))) for k in range(5)]
    pts = [(round(x, 1), round(y, 1)) for x, y in pts]
    out = ""
    if after:
        out += f'<circle cx="{cx}" cy="{cy}" r="64" fill="none" stroke="{p["gold"]}" stroke-width="2.5" stroke-dasharray="7 6"/>\n'
    out += f'<g stroke="{p["hair"]}" stroke-width="1.75">' + "".join(f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}"/>' for x, y in pts) + "</g>\n"
    out += f'<polygon points="{" ".join(f"{x},{y}" for x, y in pts)}" fill="none" stroke="{p["ink"]}" stroke-width="2.25" stroke-linejoin="round"/>\n'
    out += f'<rect x="{cx - 8}" y="{cy - 8}" width="16" height="16" rx="3.5" fill="{p["dot"]}"/>\n'
    out += f'<g fill="{p["ink"]}">' + "".join(f'<circle cx="{x}" cy="{y}" r="10"/>' for x, y in pts) + "</g>\n"
    if after:
        out += (f'<g fill="{p["gold"]}" stroke="{p["soft"]}" stroke-width="2">'
                + "".join(f'<circle cx="{round(x + 8, 1)}" cy="{round(y - 8, 1)}" r="6"/>' for x, y in pts) + "</g>\n")
    return out


def cloud(p, x, y, after):
    """Conversations as dots. Before: a loose scatter. After a push: grouped, a ring around each group and a tree above."""
    if not after:
        pts = [(24, 70), (48, 62), (78, 74), (108, 66), (124, 92), (96, 100), (62, 96), (30, 104), (44, 128), (74, 122),
               (104, 132), (122, 154), (88, 156), (56, 158), (26, 150)]
        return f'<g fill="{p["ink"]}">' + "".join(f'<circle cx="{x + a}" cy="{y + b}" r="4.5"/>' for a, b in pts) + "</g>\n"
    centres = [(x + 32, y + 136), (x + 74, y + 136), (x + 116, y + 136)]
    offs = [(-8, -7), (7, -9), (9, 6), (-5, 9), (0, 0)]
    root = (x + 74, y + 66)
    out = f'<g stroke="{p["gold"]}" stroke-width="2.25" stroke-linecap="round">' + "".join(
        f'<line x1="{root[0]}" y1="{root[1]}" x2="{cx}" y2="{cy - 20}"/>' for cx, cy in centres) + "</g>\n"
    out += "".join(f'<circle cx="{cx}" cy="{cy}" r="19" fill="none" stroke="{p["gold"]}" stroke-width="2.25" stroke-dasharray="5 4"/>\n'
                   for cx, cy in centres)
    out += f'<circle cx="{root[0]}" cy="{root[1]}" r="7.5" fill="{p["gold"]}"/>\n'
    out += f'<g fill="{p["ink"]}">' + "".join(f'<circle cx="{cx + dx}" cy="{cy + dy}" r="4.5"/>' for cx, cy in centres for dx, dy in offs) + "</g>\n"
    return out


def before_after(p):
    b = text(24, 50, "Fraud", p["ink"], 24, 700, anchor="start")
    b += panel(p, 24, 66, "Before") + panel(p, 372, 66, "After a push")
    b += ring_graph(p, 24 + 84, 66 + 114, False) + legend(p, 24 + 174, 66 + 92, [("dot", "accounts"), ("square", "one device"), ("line", "payments")], False)
    b += ring_graph(p, 372 + 84, 66 + 114, True) + legend(p, 372 + 174, 66 + 92, [("dot", "scores"), ("flag", "alerts"), ("ring", "community")], True)
    na = text(24, 310, "Next action", p["ink"], 24, 700, anchor="start")
    na += panel(p, 24, 326, "Before") + panel(p, 372, 326, "After a push")
    na += cloud(p, 24, 326, False) + legend(p, 24 + 156, 326 + 109, [("dot", "conversations"), ("smalldot", "their turns")], False)
    na += cloud(p, 372, 326, True) + legend(p, 372 + 158, 326 + 92, [("tree", "cluster tree"), ("path", "replays"), ("next", "next actions")], True)
    fraud = ("Fraud: before, accounts that share one device and pay each other; after a push, the same graph with a "
             "score on each account, alerts, and the community they form.")
    if FRAUD_ONLY:
        return svg(p, 280, "Before and after a push", fraud, b)
    b += f'<g id="next-action">\n{na}</g>\n'
    return svg(p, 540, "Before and after a push",
               f"Two examples. {fraud} Next action: before, conversations and their turns; after a push, the same "
               "conversations under a cluster tree, with replays and next actions.", b)


for name, fn in [("round-trip", round_trip), ("before-after", before_after), ("who-can-push", who_can_push)]:
    for suffix, pal in [("", LIGHT), ("-dark", DARK)]:
        (OUT / f"{name}{suffix}.svg").write_text(fn(pal), encoding="utf-8", newline="\n")
        print("wrote", f"{name}{suffix}.svg")
