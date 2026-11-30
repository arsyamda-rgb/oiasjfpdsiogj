package dev.elpe.hud;

/**
 * Everything the title depends on, already reduced to frame numbers. Two equal states build the
 * same title, so the boss bar is only touched when this record changes.
 * A frame of 0 means "do not draw that bar".
 */
record HudState(int health, int food, int armor, int air, int mana, int exp, int level) {
}
