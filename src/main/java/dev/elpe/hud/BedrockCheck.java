package dev.elpe.hud;

import org.bukkit.entity.Player;
import org.bukkit.plugin.java.JavaPlugin;

import java.lang.reflect.Method;
import java.util.UUID;

/** Bedrock detection through Floodgate or Geyser (reflection), with a name-prefix fallback. */
final class BedrockCheck {

    private final String prefix;
    private Method floodgateInstance;
    private Method floodgateIs;
    private Method geyserApi;
    private Method geyserIs;

    BedrockCheck(JavaPlugin plugin, String prefix) {
        this.prefix = prefix == null ? "" : prefix;
        try {
            Class<?> c = Class.forName("org.geysermc.floodgate.api.FloodgateApi");
            floodgateInstance = c.getMethod("getInstance");
            floodgateIs = c.getMethod("isFloodgatePlayer", UUID.class);
        } catch (ReflectiveOperationException | LinkageError ignored) {
            // Floodgate not installed
        }
        try {
            Class<?> c = Class.forName("org.geysermc.geyser.api.GeyserApi");
            geyserApi = c.getMethod("api");
            geyserIs = c.getMethod("isBedrockPlayer", UUID.class);
        } catch (ReflectiveOperationException | LinkageError ignored) {
            // Geyser API not available
        }
    }

    boolean isBedrock(Player p) {
        UUID id = p.getUniqueId();
        try {
            if (floodgateInstance != null) {
                Object api = floodgateInstance.invoke(null);
                if (api != null && (Boolean) floodgateIs.invoke(api, id)) {
                    return true;
                }
            }
        } catch (ReflectiveOperationException | RuntimeException ignored) {
            // fall through to the next check
        }
        try {
            if (geyserApi != null) {
                Object api = geyserApi.invoke(null);
                if (api != null && (Boolean) geyserIs.invoke(api, id)) {
                    return true;
                }
            }
        } catch (ReflectiveOperationException | RuntimeException ignored) {
            // fall through
        }
        return !prefix.isEmpty() && p.getName().startsWith(prefix);
    }
}
