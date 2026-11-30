#!/usr/bin/env python3
"""
preview_layout.py - offline dry run of (plugin title string) + (vertex shader maths).

It does NOT run Minecraft. It re-implements, in Python, the same formulas the generated
rendertype_text.vsh uses and the same glyph/negative-space string the plugin builds, then
draws the result on a fake GUI. Use it to check the layout table (ELEMENTS) and the
"total advance = 0" contract. Real client behaviour still has to be tested in game.

Usage: python3 tools/preview_layout.py [--out preview.png]
"""
import argparse, csv, math, sys
from pathlib import Path
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_pack as G  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "src/main/resources/pack/assets/elpehud/textures/font"


def load_glyphs():
    t = {}
    for row in csv.reader(l for l in (ROOT / "src/main/resources/glyphs.csv").read_text().splitlines()
                          if l and not l.startswith("#")):
        key, frame, cp, adv = row
        if key == "meta":
            continue
        t[(key, int(frame))] = (int(cp, 16), int(adv))
    return t


def frame_of(value, mx, n):
    if value <= 0 or mx <= 0:
        return 0
    r = min(1.0, value / mx)
    return min(n, max(1, round(r * n)))


def build_string(state, gl):
    """Same order/logic as HudRenderer.java: list of (key, frame, advance); width contributions."""
    seq = []
    def add(key, frame=0):
        seq.append((key, frame, gl[(key, frame)][1]))
    for k in ("outline_left", "outline_right", "outline", "exp_empty"):
        add(k)
    f = frame_of(state["exp"], 1.0, 60)
    if f: add("exp_fill", f)
    if state["level"] > 0:
        seq.append(("level", state["level"], 0))
    if state["air"] is not None:
        f = frame_of(state["air"], 300, 20)
        if f: add("air", f)
    f = frame_of(state["armor"], 20, 20)
    if f: add("armor", f)
    add("up_outline")
    if state["mana"] is not None:
        f = frame_of(state["mana"][0], state["mana"][1], 20)
        if f: add("mana", f)
    f = frame_of(state["food"], 20, 20)
    if f: add("food", f)
    f = frame_of(state["health"][0], state["health"][1], 20)
    if f: add("health", f)
    return seq


def glyph_image(key, frame):
    e = next(e for e in G.ELEMENTS if e["key"] == key)
    if e.get("frames"):
        return Image.open(PACK / "elpe" / key / f"{frame}.png").convert("RGBA")
    return Image.open(PACK / "elpe" / f"{key}.png").convert("RGBA")


def simulate(screen_w, screen_h, scale, state, slot=0):
    gl = load_glyphs()
    gw = math.ceil(screen_w / scale - 0.01)
    gh = math.ceil(screen_h / scale - 0.01)
    cx = gw // 2
    text_y = 12 + 19 * slot - 9
    y0 = text_y + 7
    seq = build_string(state, gl)

    # client side: glyphs + neg spaces -> total advance
    cursor = 0
    quads = []  # (key, frame, x_cursor, w, h, id, ascent)
    for key, frame, adv in seq:
        e = next(e for e in G.ELEMENTS if e["id"] and e["key"] == key)
        if key == "level":
            digits = str(frame)
            wtot = sum(gl[("level", int(d))][1] for d in digits)
            cursor -= wtot // 2
            for d in digits:
                quads.append(("level", int(d), cursor, 8, 8, e["id"]))
                cursor += gl[("level", int(d))][1]
            cursor -= wtot - wtot // 2
            continue
        img = glyph_image(key, frame)
        quads.append((key, frame, cursor, img.width, img.height, e["id"]))
        cursor += adv
        cursor -= adv                      # negative space of the same width
    total_w = cursor
    x0 = gw // 2 - int(total_w / 2)        # Java int division (truncates toward zero)

    canvas = Image.new("RGBA", (gw, gh), (70, 90, 70, 255))
    hb = Image.open(ROOT / "dist/ItemsAdder/contents/elpehud/resourcepack/assets/minecraft/textures/gui/sprites/hud/hotbar.png").convert("RGBA")
    canvas.alpha_composite(hb, (cx - 91, gh - 22))     # vanilla hotbar position

    draws = []
    for key, frame, c, w, h, id_ in quads:
        ascent = -(id_ * 1000 + 500)
        top_y = text_y + 7 - ascent                    # glyph top vertex Y as the client would send it
        px, py = x0 + c, top_y
        # --- vertex shader maths (identical to the GLSL) ---
        e = next(e for e in G.ELEMENTS if e["id"] == id_)
        g = e["grp"]
        mode = 1 if g["anchor"] == "C" else 2
        ox = g["base_x"] + e["x"]
        oy = g["top_up"] - e["y"]
        anchor = cx if mode == 1 else gw
        fx = px - cx + anchor + ox
        fy = py - (id_ * 1000 + 500) - y0 + gh - oy
        draws.append((e["layer"], key, frame, fx, fy))
    if True:
        for layer, key, frame, fx, fy in sorted(draws, key=lambda d: d[0]):
            if key == "level":
                a = Image.open(ROOT / "src/main/resources/pack/assets/elpehud/textures/font/level/ascii.png").convert("RGBA")
                o = 0x30 + frame
                img = a.crop(((o % 16) * 8, (o // 16) * 8, (o % 16) * 8 + 8, (o // 16) * 8 + 8))
            else:
                img = glyph_image(key, frame)
            canvas.alpha_composite(img, (int(round(fx)), int(round(fy))))
    return canvas, total_w, (gw, gh)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "preview.png"))
    a = ap.parse_args()
    state = dict(exp=0.62, level=37, air=150, armor=12, mana=(13, 20), food=17, health=(14, 20))
    shots = []
    for (w, h, s) in ((1920, 1080, 3), (1366, 768, 2), (1280, 720, 4)):
        img, tw, (gw, gh) = simulate(w, h, s, state)
        print(f"{w}x{h} scale {s}: gui {gw}x{gh}, total string advance = {tw}")
        crop = img.crop((0, max(0, gh - 110), gw, gh))
        shots.append(crop.resize((crop.width * 2, crop.height * 2), Image.NEAREST))
    W = max(s.width for s in shots)
    H = sum(s.height for s in shots) + 10 * len(shots)
    sheet = Image.new("RGBA", (W, H), (20, 20, 20, 255))
    y = 0
    for s in shots:
        sheet.alpha_composite(s, (0, y))
        y += s.height + 10
    sheet.save(a.out)
    print("saved", a.out)


if __name__ == "__main__":
    main()
