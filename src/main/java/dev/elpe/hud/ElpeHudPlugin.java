package dev.elpe.hud;

import net.kyori.adventure.bossbar.BossBar;
import net.kyori.adventure.text.Component;
import org.bukkit.attribute.Attribute;
import org.bukkit.attribute.AttributeInstance;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.player.PlayerChangedWorldEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.event.player.PlayerRespawnEvent;
import org.bukkit.plugin.java.JavaPlugin;
import org.bukkit.scheduler.BukkitTask;

import java.io.IOException;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

/**
 * ElpeHud - one boss bar per player; its title is the whole HUD. Positions come from the shader.
 */
public final class ElpeHudPlugin extends JavaPlugin implements Listener {

    /** Per-player state: the boss bar and the last state that was rendered into it. */
    private static final class PlayerHud {
        final Player player;
        final BossBar bar;
        HudState last;

        PlayerHud(Player player, BossBar bar) {
            this.player = player;
            this.bar = bar;
        }
    }

    private final Map<UUID, PlayerHud> huds = new HashMap<>();
    private HudRenderer renderer;
    private ManaSource mana;
    private BedrockCheck bedrock;
    private boolean disableBedrock;
    private double armorMax;
    private BossBar.Color barColor;
    private BukkitTask task;

    @Override
    public void onEnable() {
        saveDefaultConfig();
        GlyphTable table;
        try {
            table = GlyphTable.load(this);
        } catch (IOException | RuntimeException e) {
            getLogger().severe("Cannot load glyph table: " + e.getMessage());
            getServer().getPluginManager().disablePlugin(this);
            return;
        }
        renderer = new HudRenderer(table);

        if (getConfig().getBoolean("pack.auto-copy", true)) {
            PackInstaller.install(this, getConfig().getString("pack.target", "ItemsAdder/contents/elpehud/resourcepack/assets"));
        }

        mana = ManaSource.create(this);
        disableBedrock = getConfig().getBoolean("disable-bedrock-players", true);
        bedrock = new BedrockCheck(this, getConfig().getString("bedrock-prefix", "."));
        armorMax = Math.max(1.0, getConfig().getDouble("armor-max", 20.0));
        try {
            barColor = BossBar.Color.valueOf(getConfig().getString("bossbar.color", "YELLOW").toUpperCase());
        } catch (IllegalArgumentException e) {
            barColor = BossBar.Color.YELLOW;
        }

        getServer().getPluginManager().registerEvents(this, this);
        long interval = Math.max(1L, getConfig().getLong("update-interval-ticks", 5L));
        task = getServer().getScheduler().runTaskTimer(this, this::tick, 20L, interval);

        for (Player p : getServer().getOnlinePlayers()) {
            attach(p);
        }
    }

    @Override
    public void onDisable() {
        if (task != null) {
            task.cancel();
        }
        for (PlayerHud h : huds.values()) {
            h.player.hideBossBar(h.bar);
        }
        huds.clear();
    }

    // ------------------------------------------------------------------ events

    /** LOWEST: be the first boss bar a player gets (the shader assumes slot 0). */
    @EventHandler(priority = EventPriority.LOWEST)
    public void onJoin(PlayerJoinEvent e) {
        attach(e.getPlayer());
    }

    @EventHandler
    public void onQuit(PlayerQuitEvent e) {
        detach(e.getPlayer());
    }

    @EventHandler
    public void onRespawn(PlayerRespawnEvent e) {
        scheduleReshow(e.getPlayer());
    }

    @EventHandler
    public void onWorldChange(PlayerChangedWorldEvent e) {
        scheduleReshow(e.getPlayer());
    }

    /** Defensive: send the boss bar again after a respawn / dimension change. */
    private void scheduleReshow(Player p) {
        if (!huds.containsKey(p.getUniqueId())) {
            return;
        }
        getServer().getScheduler().runTaskLater(this, () -> {
            PlayerHud h = huds.get(p.getUniqueId());
            if (h != null && p.isOnline()) {
                p.hideBossBar(h.bar);
                p.showBossBar(h.bar);
            }
        }, 2L);
    }

    // ------------------------------------------------------------------ hud lifecycle

    private void attach(Player p) {
        if (huds.containsKey(p.getUniqueId())) {
            return;
        }
        if (disableBedrock && bedrock.isBedrock(p)) {
            return;
        }
        // progress 0 + PROGRESS overlay: the only vanilla pixels are the (blanked) background sprite
        BossBar bar = BossBar.bossBar(Component.empty(), 0.0f, barColor, BossBar.Overlay.PROGRESS);
        PlayerHud hud = new PlayerHud(p, bar);
        update(hud);                 // title is ready before the client ever sees the bar
        p.showBossBar(bar);
        huds.put(p.getUniqueId(), hud);
    }

    private void detach(Player p) {
        PlayerHud h = huds.remove(p.getUniqueId());
        if (h != null) {
            p.hideBossBar(h.bar);
        }
    }

    // ------------------------------------------------------------------ update loop

    private void tick() {
        for (PlayerHud h : huds.values()) {
            if (h.player.isOnline()) {
                update(h);
            }
        }
    }

    /** Samples the player; rebuilds + sends the title only if something changed. */
    private void update(PlayerHud h) {
        HudState s = sample(h.player);
        if (s.equals(h.last)) {
            return;
        }
        h.last = s;
        h.bar.name(renderer.render(s));
    }

    private HudState sample(Player p) {
        int health = frames(p.getHealth(), attribute(p, Attribute.GENERIC_MAX_HEALTH, 20.0), 20);
        int food = frames(p.getFoodLevel(), 20.0, 20);
        int armor = frames(attribute(p, Attribute.GENERIC_ARMOR, 0.0), armorMax, 20);

        // bubbles only while the air supply is not full (like vanilla)
        int maxAir = p.getMaximumAir();
        int curAir = p.getRemainingAir();
        int air = curAir < maxAir ? frames(Math.max(curAir, 0), maxAir, 20) : 0;

        int exp = frames(p.getExp(), 1.0, 60);
        int level = p.getLevel();

        int manaFrames = 0;
        if (mana != null) {
            double[] m = mana.read(p);
            if (m != null) {
                manaFrames = frames(m[0], m[1], 20);
            }
        }
        return new HudState(health, food, armor, air, manaFrames, exp, level);
    }

    private static double attribute(Player p, Attribute a, double fallback) {
        AttributeInstance inst = p.getAttribute(a);
        return inst == null ? fallback : inst.getValue();
    }

    /** value/max -> frame 0..n; any positive value shows at least frame 1. */
    private static int frames(double value, double max, int n) {
        if (value <= 0 || max <= 0) {
            return 0;
        }
        double ratio = Math.min(1.0, value / max);
        return Math.min(n, Math.max(1, (int) Math.round(ratio * n)));
    }
}
