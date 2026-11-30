package dev.elpe.hud;

import org.bukkit.entity.Player;
import org.bukkit.plugin.java.JavaPlugin;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.UUID;
import java.util.logging.Level;

/**
 * Mana from MMOCore through reflection (no compile-time dependency).
 * Equivalent of the HappyHUD listener: value = %mmocore_mana%, max = %mmocore_stat_max_mana%.
 * Any failure (data not loaded yet, API changed) just hides the mana bar.
 */
final class ManaSource {

    private final JavaPlugin plugin;
    private final Method playerDataGet;
    private final boolean getByUuid;
    private final Method getMana;
    private final Method getStats;
    private Method getStat;
    private Class<?> statsClass;
    private boolean warned;

    private ManaSource(JavaPlugin plugin, Method playerDataGet, boolean getByUuid, Method getMana, Method getStats) {
        this.plugin = plugin;
        this.playerDataGet = playerDataGet;
        this.getByUuid = getByUuid;
        this.getMana = getMana;
        this.getStats = getStats;
    }

    /** @return null when MMOCore is absent or its API does not look like what we expect */
    static ManaSource create(JavaPlugin plugin) {
        if (!plugin.getServer().getPluginManager().isPluginEnabled("MMOCore")) {
            plugin.getLogger().info("MMOCore not found - mana bar hidden.");
            return null;
        }
        try {
            Class<?> pd = Class.forName("net.Indyuce.mmocore.api.player.PlayerData");
            Method get;
            boolean byUuid = true;
            try {
                get = pd.getMethod("get", UUID.class);
            } catch (NoSuchMethodException e) {
                get = pd.getMethod("get", org.bukkit.OfflinePlayer.class);
                byUuid = false;
            }
            Method mana = pd.getMethod("getMana");
            Method stats = pd.getMethod("getStats");
            plugin.getLogger().info("MMOCore found - mana bar enabled.");
            return new ManaSource(plugin, get, byUuid, mana, stats);
        } catch (ReflectiveOperationException | LinkageError e) {
            plugin.getLogger().log(Level.WARNING, "MMOCore is installed but its API was not recognised - mana bar hidden.", e);
            return null;
        }
    }

    /** @return {mana, maxMana} or null when unavailable */
    double[] read(Player p) {
        try {
            Object data = playerDataGet.invoke(null, getByUuid ? p.getUniqueId() : p);
            if (data == null) {
                return null;
            }
            double mana = ((Number) getMana.invoke(data)).doubleValue();
            Object stats = getStats.invoke(data);
            if (stats == null) {
                return null;
            }
            if (getStat == null || statsClass != stats.getClass()) {
                getStat = stats.getClass().getMethod("getStat", String.class);
                statsClass = stats.getClass();
            }
            double max = ((Number) getStat.invoke(stats, "MAX_MANA")).doubleValue();
            if (max <= 0) {
                return null;
            }
            return new double[]{mana, max};
        } catch (InvocationTargetException e) {
            // typically: player data not loaded yet right after join
            warnOnce(e.getCause() != null ? e.getCause() : e);
            return null;
        } catch (ReflectiveOperationException | RuntimeException e) {
            warnOnce(e);
            return null;
        }
    }

    private void warnOnce(Throwable t) {
        if (!warned) {
            warned = true;
            plugin.getLogger().log(Level.WARNING, "Could not read MMOCore mana (further errors are silent): " + t);
        } else {
            plugin.getLogger().log(Level.FINE, "MMOCore mana read failed", t);
        }
    }
}
