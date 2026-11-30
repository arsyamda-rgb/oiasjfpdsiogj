package dev.elpe.hud;

import net.kyori.adventure.key.Key;
import org.bukkit.plugin.java.JavaPlugin;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;
import java.util.TreeMap;

/**
 * Glyph characters + advance widths, read from glyphs.csv (written by tools/generate_pack.py).
 * Advances are needed to build the "negative space" that keeps the boss bar title width at 0.
 */
final class GlyphTable {

    record Glyph(int codePoint, int advance) {
    }

    private final Map<String, Glyph[]> glyphs = new HashMap<>();
    private final Map<String, String> meta = new HashMap<>();
    private int negBase = 0xF000;
    private int negMax = 512;

    Key hudFont;
    Key levelFont;
    Key spacesFont;

    static GlyphTable load(JavaPlugin plugin) throws IOException {
        GlyphTable t = new GlyphTable();
        Map<String, TreeMap<Integer, Glyph>> tmp = new HashMap<>();
        try (InputStream in = plugin.getResource("glyphs.csv")) {
            if (in == null) {
                throw new IOException("glyphs.csv missing from the jar - run tools/generate_pack.py before building");
            }
            BufferedReader r = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
            String line;
            while ((line = r.readLine()) != null) {
                line = line.trim();
                if (line.isEmpty() || line.startsWith("#")) {
                    continue;
                }
                String[] p = line.split(",", 4);
                if (p.length < 4) {
                    continue;
                }
                if (p[0].equals("meta")) {
                    t.meta.put(p[1], p[2]);
                    if (p[1].equals("negBase")) {
                        t.negBase = Integer.parseInt(p[2], 16);
                        t.negMax = Integer.parseInt(p[3]);
                    }
                    continue;
                }
                tmp.computeIfAbsent(p[0], k -> new TreeMap<>())
                        .put(Integer.parseInt(p[1]), new Glyph(Integer.parseInt(p[2], 16), Integer.parseInt(p[3])));
            }
        }
        for (Map.Entry<String, TreeMap<Integer, Glyph>> e : tmp.entrySet()) {
            int max = e.getValue().lastKey();
            Glyph[] arr = new Glyph[max + 1];
            e.getValue().forEach((frame, g) -> arr[frame] = g);
            t.glyphs.put(e.getKey(), arr);
        }
        t.hudFont = Key.key(t.require("hudFont"));
        t.levelFont = Key.key(t.require("levelFont"));
        t.spacesFont = Key.key(t.require("spacesFont"));
        return t;
    }

    private String require(String k) throws IOException {
        String v = meta.get(k);
        if (v == null) {
            throw new IOException("glyphs.csv: missing meta " + k);
        }
        return v;
    }

    /** @return the glyph or null when the key/frame does not exist */
    Glyph get(String key, int frame) {
        Glyph[] arr = glyphs.get(key);
        if (arr == null || frame < 0 || frame >= arr.length) {
            return null;
        }
        return arr[frame];
    }

    /** String of spaces-font characters whose advances add up to -width (empty for width <= 0). */
    String negative(int width) {
        if (width <= 0) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        int left = width;
        while (left > 0) {
            int n = Math.min(left, negMax);
            sb.append((char) (negBase + n));
            left -= n;
        }
        return sb.toString();
    }
}
