package dev.elpe.hud;

import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.TextComponent;
import net.kyori.adventure.text.format.NamedTextColor;

/**
 * Builds the boss bar title. Every glyph is followed by a negative space of the same advance, so
 * the whole string has width 0. The shader (rendertype_text.vsh) then places each glyph by its id.
 * Order only matters for readability: the shader assigns z per id.
 */
final class HudRenderer {

    private final GlyphTable table;

    HudRenderer(GlyphTable table) {
        this.table = table;
    }

    Component render(HudState s) {
        TextComponent.Builder b = Component.text();
        // lower HUD (ids 128-136)
        glyph(b, "outline_left", 0);
        glyph(b, "outline_right", 0);
        glyph(b, "outline", 0);
        glyph(b, "exp_empty", 0);
        if (s.exp() > 0) {
            glyph(b, "exp_fill", s.exp());
        }
        if (s.level() > 0) {
            level(b, s.level());
        }
        if (s.air() > 0) {
            glyph(b, "air", s.air());
        }
        if (s.armor() > 0) {
            glyph(b, "armor", s.armor());
        }
        // upper HUD (ids 213-216)
        glyph(b, "up_outline", 0);
        if (s.mana() > 0) {
            glyph(b, "mana", s.mana());
        }
        if (s.food() > 0) {
            glyph(b, "food", s.food());
        }
        if (s.health() > 0) {
            glyph(b, "health", s.health());
        }
        return b.color(NamedTextColor.WHITE).build();
    }

    private void glyph(TextComponent.Builder b, String key, int frame) {
        GlyphTable.Glyph g = table.get(key, frame);
        if (g == null) {
            return;
        }
        b.append(Component.text(new String(Character.toChars(g.codePoint()))).font(table.hudFont));
        negative(b, g.advance());
    }

    /** Level number: centred on the layer x by shifting the cursor back by half the text width. */
    private void level(TextComponent.Builder b, int level) {
        String digits = Integer.toString(level);
        int total = 0;
        for (int i = 0; i < digits.length(); i++) {
            GlyphTable.Glyph g = table.get("level", digits.charAt(i) - '0');
            if (g == null) {
                return;
            }
            total += g.advance();
        }
        int half = total / 2;
        negative(b, half);
        b.append(Component.text(digits).font(table.levelFont));
        negative(b, total - half);
    }

    private void negative(TextComponent.Builder b, int width) {
        String s = table.negative(width);
        if (!s.isEmpty()) {
            b.append(Component.text(s).font(table.spacesFont));
        }
    }
}
