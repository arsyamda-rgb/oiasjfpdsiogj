#!/usr/bin/env python3
"""
generate_pack.py - builds the ElpeHud resource pack + glyph table from RPG_HOTBAR.zip

Outputs (relative to the project root):
  src/main/resources/pack/assets/minecraft/shaders/core/rendertype_text.{json,vsh,fsh}
  src/main/resources/pack/assets/minecraft/textures/gui/sprites/...   (transparent vanilla HUD, copied)
  src/main/resources/pack/assets/elpehud/font/{hud,spaces,level}.json
  src/main/resources/pack/assets/elpehud/textures/font/...            (reused PNGs, not redrawn)
  src/main/resources/pack/manifest.txt
  src/main/resources/glyphs.csv                                       (char + advance table read by the plugin)
  dist/ItemsAdder/contents/elpehud/resourcepack/assets/...            (same pack, ready to copy)

To move an element: edit ELEMENTS / LOWER / UPPER below, re-run this script, rebuild, /iazip.
Usage:  python3 tools/generate_pack.py --src /path/to/RPG_HOTBAR.zip
"""
import argparse, json, shutil, sys, tempfile, zipfile
from pathlib import Path
from PIL import Image

NS = "elpehud"

# ---------------------------------------------------------------- layout ----
# Anchors (GUI pixels).  Derived from the HappyHUD layout + texture geometry:
#  LOWER: element origin = screen_center_x - 97 (the hotbar frame posts sit at x=6 and x=187 in
#         outline_hotbar.png and the hotbar is 182px wide => hotbar_left - 6).
#         Element top = 58px above the bottom edge (layout offset y=58).
#  UPPER: align right, flush to the right edge, element width = 118 (hud_outline.png),
#         top = 92px above the bottom edge (layout position y=92).
LOWER = dict(anchor="C", base_x=-97, top_up=58)
UPPER = dict(anchor="R", base_x=-118, top_up=92)

# id      : ascent = -(id*1000+500)   (same scheme as HappyHUD; shader only reads ids > 99)
# x, y    : layer offset from the element origin; y is measured DOWN from the element top
# layer   : draw order (0.05 z per step; higher = in front)
# shadow  : shader also moves the text shadow pass (used for the level number)
ELEMENTS = [
    dict(id=128, key="outline_left",  grp=LOWER, src="outline_hotbar_left.png",  x=-44, y=26, layer=0),
    dict(id=129, key="outline_right", grp=LOWER, src="outline_hotbar_right.png", x=187, y=26, layer=0),
    dict(id=130, key="outline",       grp=LOWER, src="outline_hotbar.png",       x=0,   y=0,  layer=1),
    dict(id=131, key="exp_empty",     grp=LOWER, src="exp_bar_empty.png",        x=7,   y=34, layer=2),
    dict(id=132, key="exp_fill",      grp=LOWER, src="exp_bar_fill/horizontal/60", frames=60, x=6, y=34, layer=3),
    dict(id=133, key="level",         grp=LOWER, kind="text",                    x=96,  y=29, layer=4, shadow=True),
    dict(id=135, key="air",           grp=LOWER, src="oxygen_bar_fill/horizontal/20", frames=20, x=117, y=14, layer=5),
    dict(id=136, key="armor",         grp=LOWER, src="armor_bar_fill/horizontal/20",  frames=20, x=18,  y=14, layer=5),
    dict(id=213, key="up_outline",    grp=UPPER, src="hud_outline.png",          x=0,   y=0,  layer=0),
    dict(id=214, key="mana",          grp=UPPER, src="mana_bar_fill/horizontal/20",   frames=20, x=16, y=28, layer=1),
    dict(id=215, key="food",          grp=UPPER, src="food_bar_fill/horizontal/20",   frames=20, x=13, y=21, layer=1),
    dict(id=216, key="health",        grp=UPPER, src="health_bar_fill/horizontal/20", frames=20, x=14, y=14, layer=1),
]

LEVEL_FONT_ASCII = "textures/font/default/ascii.png"   # inside HappyHUD/ of the zip
NEG_MAX = 512                                          # spaces font covers advances 1..512
LAYER_Z = 0.05


def find_roots(src: Path):
    """Return (frame_root, happyhud_root, itemsadder_root) inside the extracted zip."""
    frame_root = next(src.rglob("textures/font/assets/elpe"))
    hh = next(p for p in src.rglob("HappyHUD") if (p / "textures" / "font" / "default" / "ascii.png").exists())
    ia = next(p for p in src.rglob("ItemsAdder") if (p / "contents").exists())
    return frame_root, hh, ia


def glyph_advance(img: Image.Image, scale: float = 1.0) -> int:
    """Vanilla BitmapProvider rule (assumed): advance = int(0.5 + actualWidth*scale) + 1,
    actualWidth = rightmost column that contains a non-transparent pixel, + 1."""
    a = img.convert("RGBA").getchannel("A")
    px = a.load()
    w, h = img.size
    actual = 0
    for x in range(w - 1, -1, -1):
        if any(px[x, y] for y in range(h)):
            actual = x + 1
            break
    return int(0.5 + actual * scale) + 1


def jdump(obj, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


# --------------------------------------------------------------- shader -----
def shader_vsh(slot: int, hide_level: bool) -> str:
    y0 = 3 + 19 * slot + 7          # boss bar title y (12+19*slot-9) + 7 (glyph top = y + 7 - ascent)
    cases = []
    for e in sorted(ELEMENTS, key=lambda e: e["id"]):
        g = e["grp"]
        mode = 1 if g["anchor"] == "C" else 2
        ox = g["base_x"] + e["x"]
        oy = g["top_up"] - e["y"]
        both = "true" if e.get("shadow") else "false"
        cases.append(
            f"            case {e['id']}: mode = {mode}; ox = {ox:.1f}; oy = {oy:.1f}; "
            f"layer = {e['layer'] * LAYER_Z:.2f}; both = {both}; break; // {e['key']}")
    switch_body = "\n".join(cases)
    hide = "true" if hide_level else "false"
    return f"""#version 150

// ElpeHud - rendertype_text for Minecraft 1.21.1 (GENERATED by tools/generate_pack.py).
// Edit the ELEMENTS table in the generator instead of this file.
//
// Contract with the plugin: the boss bar title has total advance 0 (every glyph is followed by a
// negative space of the same width), so the client centres it at x = floor(guiWidth/2) and every
// glyph x relative to that point is its own offset inside the string.
// Vertical: ascent = -(id*1000+500); glyph top vertex Y = EH_Y0 + id*1000 + 500 (+0 .. +height).

in vec3 Position;
in vec4 Color;
in vec2 UV0;
in ivec2 UV2;

uniform sampler2D Sampler2;

uniform mat4 ModelViewMat;
uniform mat4 ProjMat;
uniform vec2 ScreenSize;
uniform int FogShape;

out float vertexDistance;
out vec4 vertexColor;
out vec2 texCoord0;

// Boss bar slot {slot}: title y = 12 + 19*{slot} - 9 = {3 + 19 * slot}; +7 from the glyph ascent formula.
#define EH_Y0 {y0:.1f}
#define EH_HIDE_VANILLA_LEVEL {hide}

// same maths as vanilla fog.glsl (kept inline so no #moj_import signature can break)
float eh_fog_distance(vec3 pos, int shape) {{
    if (shape == 0) {{
        return length(pos);
    }}
    return max(length(pos.xz), abs(pos.y));
}}

void main() {{
    vec3 pos = Position;
    bool hide = false;

    // ProjMat[3][3] == 1.0  -> orthographic projection -> GUI text
    if (ProjMat[3][3] == 1.0 && Color.a != 0.0) {{
        float id = floor(Position.y / 1000.0);
        float rem = Position.y - id * 1000.0;

        // 1.21.1 has no GuiScale uniform: recover it from ProjMat (2/guiW) and ScreenSize
        float guiScale = max(round(ProjMat[0][0] * ScreenSize.x * 0.5), 1.0);
        float gw = ceil(ScreenSize.x / guiScale - 0.01);   // vanilla guiWidth()  (int)
        float gh = ceil(ScreenSize.y / guiScale - 0.01);   // vanilla guiHeight() (int)
        float cx = floor(gw * 0.5);                        // vanilla guiWidth()/2

        if (id > 99.0 && rem >= 450.0 && rem < 900.0) {{
            int mode = 0;          // 0 = leave alone, 1 = anchor centre, 2 = anchor right edge
            float ox = 0.0;        // x offset from the anchor (base + layer)
            float oy = 0.0;        // glyph top, measured UP from the bottom of the screen
            float layer = 0.0;
            bool both = false;     // also move the shadow pass (z == 0)

            switch (int(id)) {{
{switch_body}
            default: break;
            }}

            if (mode != 0 && (both || (Position.z != 0.0 && Position.z != -90.0))) {{
                float anchorX = (mode == 1) ? cx : gw;
                pos.x = Position.x - cx + anchorX + ox;
                pos.y = Position.y - (id * 1000.0 + 500.0) - EH_Y0 + gh - oy;
                pos.z = Position.z + layer;
            }}
        }} else if (EH_HIDE_VANILLA_LEVEL) {{
            // vanilla xp level number: 4 black copies + one 0x80FF20 copy, drawn at y = gh - 35
            bool inBox = abs(Position.x - cx) < 48.0 && Position.y > gh - 40.0 && Position.y < gh - 22.0;
            bool green = abs(Color.r - 0.502) < 0.02 && abs(Color.g - 1.0) < 0.02 && abs(Color.b - 0.125) < 0.02;
            bool black = (Color.r + Color.g + Color.b) < 0.01;
            if (inBox && (green || black)) {{
                hide = true;
            }}
        }}
    }}

    gl_Position = hide ? vec4(2.0, 2.0, 2.0, 1.0) : ProjMat * ModelViewMat * vec4(pos, 1.0);

    vertexDistance = eh_fog_distance(pos, FogShape);
    vertexColor = Color * texelFetch(Sampler2, UV2 / 16, 0);
    texCoord0 = UV0;
}}
"""


SHADER_FSH = """#version 150

// ElpeHud - rendertype_text fragment shader (vanilla 1.21.1 behaviour, fog inlined).

uniform sampler2D Sampler0;

uniform vec4 ColorModulator;
uniform float FogStart;
uniform float FogEnd;
uniform vec4 FogColor;

in float vertexDistance;
in vec4 vertexColor;
in vec2 texCoord0;

out vec4 fragColor;

vec4 eh_linear_fog(vec4 inColor, float dist, float fogStart, float fogEnd, vec4 fogColor) {
    if (dist <= fogStart) {
        return inColor;
    }
    float fogValue = dist < fogEnd ? smoothstep(fogStart, fogEnd, dist) : 1.0;
    return vec4(mix(inColor.rgb, fogColor.rgb, fogValue * fogColor.a), inColor.a);
}

void main() {
    vec4 color = texture(Sampler0, texCoord0) * vertexColor * ColorModulator;
    if (color.a < 0.1) {
        discard;
    }
    fragColor = eh_linear_fog(color, vertexDistance, FogStart, FogEnd, FogColor);
}
"""

SHADER_JSON = {
    "blend": {"func": "add", "srcrgb": "srcalpha", "dstrgb": "1-srcalpha"},
    "vertex": "rendertype_text",
    "fragment": "rendertype_text",
    "attributes": ["Position", "Color", "UV0", "UV2"],
    "samplers": [{"name": "Sampler0"}, {"name": "Sampler2"}],
    "uniforms": [
        {"name": "ModelViewMat", "type": "matrix4x4", "count": 16,
         "values": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]},
        {"name": "ProjMat", "type": "matrix4x4", "count": 16,
         "values": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]},
        {"name": "ColorModulator", "type": "float", "count": 4, "values": [1.0, 1.0, 1.0, 1.0]},
        {"name": "FogStart", "type": "float", "count": 1, "values": [0.0]},
        {"name": "FogEnd", "type": "float", "count": 1, "values": [1.0]},
        {"name": "FogColor", "type": "float", "count": 4, "values": [0.0, 0.0, 0.0, 0.0]},
        {"name": "FogShape", "type": "int", "count": 1, "values": [0]},
        {"name": "ScreenSize", "type": "float", "count": 2, "values": [1.0, 1.0]},
    ],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="RPG_HOTBAR.zip or the extracted folder")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent), help="project root")
    ap.add_argument("--slot", type=int, default=0, help="boss bar slot the HUD bar occupies (0 = first)")
    ap.add_argument("--keep-vanilla-level", action="store_true", help="do not hide the vanilla xp level number")
    args = ap.parse_args()

    out = Path(args.out)
    tmp = None
    src = Path(args.src)
    if src.is_file():
        tmp = tempfile.TemporaryDirectory()
        with zipfile.ZipFile(src) as z:
            z.extractall(tmp.name)
        src = Path(tmp.name)
    frame_root, hh, ia = find_roots(src)

    res = out / "src/main/resources"
    pack = res / "pack" / "assets"
    if (res / "pack").exists():
        shutil.rmtree(res / "pack")

    # ------------------------------------------------ glyph assignment
    next_cp = 0xE000
    providers = []
    csv_lines = ["# key,frame,codepoint_hex,advance   (generated - do not edit)"]
    for e in sorted(ELEMENTS, key=lambda e: e["id"]):
        if e.get("kind") == "text":
            continue
        ascent = -(e["id"] * 1000 + 500)
        frames = e.get("frames")
        if frames:
            for n in range(1, frames + 1):
                srcf = frame_root / e["src"] / f"{n}.png"
                img = Image.open(srcf)
                rel = f"font/elpe/{e['key']}/{n}.png"
                dst = pack / NS / "textures" / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(srcf, dst)
                providers.append({"type": "bitmap", "file": f"{NS}:{rel}", "height": img.height,
                                  "ascent": ascent, "chars": [chr(next_cp)]})
                csv_lines.append(f"{e['key']},{n},{next_cp:04X},{glyph_advance(img)}")
                next_cp += 1
        else:
            srcf = frame_root / e["src"]
            img = Image.open(srcf)
            rel = f"font/elpe/{e['key']}.png"
            dst = pack / NS / "textures" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(srcf, dst)
            providers.append({"type": "bitmap", "file": f"{NS}:{rel}", "height": img.height,
                              "ascent": ascent, "chars": [chr(next_cp)]})
            csv_lines.append(f"{e['key']},0,{next_cp:04X},{glyph_advance(img)}")
            next_cp += 1
    assert next_cp < 0xF000
    jdump({"providers": providers}, pack / NS / "font" / "hud.json")

    # ------------------------------------------------ level digits font (id 133)
    lvl = next(e for e in ELEMENTS if e.get("kind") == "text")
    ascii_png = hh / LEVEL_FONT_ASCII
    dst = pack / NS / "textures" / "font" / "level" / "ascii.png"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ascii_png, dst)
    aimg = Image.open(ascii_png).convert("RGBA")
    cell = aimg.width // 16
    rows = []
    for r in range(aimg.height // cell):
        row = ["\u0000"] * 16
        if r == 3:
            for d in range(10):
                row[d] = str(d)
        rows.append("".join(row))
    jdump({"providers": [
        {"type": "space", "advances": {" ": 4}},
        {"type": "bitmap", "file": f"{NS}:font/level/ascii.png", "height": cell,
         "ascent": -(lvl["id"] * 1000 + 500), "chars": rows},
    ]}, pack / NS / "font" / "level.json")
    for d in range(10):
        o = ord(str(d))
        crop = aimg.crop(((o % 16) * cell, (o // 16) * cell, (o % 16) * cell + cell, (o // 16) * cell + cell))
        csv_lines.append(f"level,{d},{o:04X},{glyph_advance(crop, 8 / cell)}")

    # ------------------------------------------------ spaces font
    adv = {}
    for n in range(1, NEG_MAX + 1):
        adv[chr(0xE000 + n)] = n
        adv[chr(0xF000 + n)] = -n
    jdump({"providers": [{"type": "space", "advances": adv}]}, pack / NS / "font" / "spaces.json")
    csv_lines.append(f"meta,hudFont,{NS}:hud,0")
    csv_lines.append(f"meta,levelFont,{NS}:level,0")
    csv_lines.append(f"meta,spacesFont,{NS}:spaces,0")
    csv_lines.append(f"meta,negBase,F000,{NEG_MAX}")
    (res / "glyphs.csv").write_text("\n".join(csv_lines) + "\n", encoding="utf-8")

    # ------------------------------------------------ shader
    sh = pack / "minecraft" / "shaders" / "core"
    sh.mkdir(parents=True, exist_ok=True)
    (sh / "rendertype_text.vsh").write_text(shader_vsh(args.slot, not args.keep_vanilla_level), encoding="utf-8")
    (sh / "rendertype_text.fsh").write_text(SHADER_FSH, encoding="utf-8")
    jdump(SHADER_JSON, sh / "rendertype_text.json")

    # ------------------------------------------------ transparent vanilla HUD sprites (reused as-is)
    spr_src = ia / "contents" / "minecraft" / "resourcepack" / "assets" / "minecraft" / "textures" / "gui" / "sprites"
    spr_dst = pack / "minecraft" / "textures" / "gui" / "sprites"
    for sub in ("hud", "boss_bar/yellow_background.png"):
        s = spr_src / sub
        if s.is_dir():
            shutil.copytree(s, spr_dst / sub)
        else:
            (spr_dst / sub).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(s, spr_dst / sub)

    # ------------------------------------------------ manifest + dist copy
    files = sorted(p.relative_to(res / "pack").as_posix() for p in (res / "pack").rglob("*") if p.is_file())
    (res / "pack" / "manifest.txt").write_text("\n".join(files) + "\n", encoding="utf-8")
    dist = out / "dist" / "ItemsAdder" / "contents" / NS / "resourcepack"
    if (out / "dist").exists():
        shutil.rmtree(out / "dist")
    shutil.copytree(res / "pack" / "assets", dist / "assets")
    print(f"ok: {len(files)} pack files, {next_cp - 0xE000} hud glyphs, {len(csv_lines)} glyph rows")
    if tmp:
        tmp.cleanup()


if __name__ == "__main__":
    sys.exit(main())
