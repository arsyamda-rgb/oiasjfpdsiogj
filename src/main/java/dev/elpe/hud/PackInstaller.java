package dev.elpe.hud;

import org.bukkit.plugin.java.JavaPlugin;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.logging.Level;

/**
 * Copies the bundled pack (jar: pack/assets/**) to plugins/ItemsAdder/contents/elpehud/resourcepack/assets/.
 * Only runs again when the bundled pack changed (hash of pack/manifest.txt + the target path).
 */
final class PackInstaller {

    private PackInstaller() {
    }

    static void install(JavaPlugin plugin, String relativeTarget) {
        try {
            Path plugins = plugin.getDataFolder().getParentFile().toPath().toAbsolutePath().normalize();
            Path target = plugins.resolve(relativeTarget).normalize();
            if (!target.startsWith(plugins)) {
                plugin.getLogger().warning("pack.target must stay inside the plugins folder - pack not copied.");
                return;
            }
            List<String> files = new ArrayList<>();
            StringBuilder manifestText = new StringBuilder();
            try (InputStream in = plugin.getResource("pack/manifest.txt")) {
                if (in == null) {
                    plugin.getLogger().warning("pack/manifest.txt missing from the jar - pack not copied.");
                    return;
                }
                BufferedReader r = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
                String line;
                while ((line = r.readLine()) != null) {
                    line = line.trim();
                    if (line.startsWith("assets/")) {
                        files.add(line);
                    }
                    manifestText.append(line).append('\n');
                }
            }
            String hash = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-1")
                    .digest((manifestText + "|" + target).getBytes(StandardCharsets.UTF_8)));
            Path marker = plugin.getDataFolder().toPath().resolve("pack-installed.txt");
            if (Files.exists(marker) && Files.isDirectory(target)
                    && Files.readString(marker, StandardCharsets.UTF_8).trim().equals(hash)) {
                return; // already up to date
            }
            int copied = 0;
            for (String f : files) {
                Path dest = target.resolve(f.substring("assets/".length())).normalize();
                if (!dest.startsWith(target)) {
                    continue;
                }
                try (InputStream in = plugin.getResource("pack/" + f)) {
                    if (in == null) {
                        continue;
                    }
                    Files.createDirectories(dest.getParent());
                    Files.copy(in, dest, StandardCopyOption.REPLACE_EXISTING);
                    copied++;
                }
            }
            Files.createDirectories(marker.getParent());
            Files.writeString(marker, hash, StandardCharsets.UTF_8);
            plugin.getLogger().info("Copied " + copied + " pack files to " + target
                    + " - run /iazip (ItemsAdder) to rebuild the resource pack.");
        } catch (IOException | java.security.NoSuchAlgorithmException e) {
            plugin.getLogger().log(Level.WARNING, "Could not copy the resource pack to ItemsAdder", e);
        }
    }
}
