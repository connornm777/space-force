"""The web version: the same game, started and called by page.js. Only runs in a browser, see build.py."""
import json

import page
import pygame

import flight
import levels
import parts
import sound

HEIGHT, LEAST = 800, (1100, 640)     # the picture is drawn at most this high, at least this large, and then stretched
LEFT_OUT = ("fluid", "hyperbolic")
CHECK = 0.5                          # seconds between looks for changed files in saves/

game, stored, wait = None, None, 0.0


def fitting():
    """Size of the picture: the shape of the browser window, but never so many pixels that drawing gets slow."""
    w, h = page.size()
    k = min(1.0, HEIGHT / h)
    k = max(k, LEAST[0] / w, LEAST[1] / h)
    return int(w * k), int(h * k)


def lighten():
    """Python runs less than half as fast here, so leave out what would make the game stutter."""
    levels.LEVELS[:] = [level for level in levels.LEVELS if level.key not in LEFT_OUT]
    levels.RING_ROCKS, levels.Invasion.most_asteroids = 100, 80
    draw_clouds = flight.Flight.draw_clouds
    def without_holes(self, surf, holes):          # there, bending the clouds takes longest; the stars still bend
        if not any(b.hole for b in self.world.bodies):
            draw_clouds(self, surf, holes)
    flight.Flight.draw_clouds = without_holes


def begin():
    global game, stored
    parts.SAVE_DIR.mkdir(exist_ok=True)
    for name, text in json.loads(page.load()).items():
        (parts.SAVE_DIR / name).write_text(text)
    stored = stamps()
    sound.RATE, sound.BUFFER = 22050, 2048
    lighten()
    from main import Game
    game = Game(fitting(), 0)


def resize():
    if game and fitting() != pygame.display.get_window_size():
        pygame.display.set_mode(fitting())


def stamps():
    return {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in parts.SAVE_DIR.iterdir()}


def store():
    """Copy saves/ to the browser's storage if anything in it changed: here files are gone once the page closes."""
    global stored
    now = stamps()
    if now != stored and page.store(json.dumps({name: (parts.SAVE_DIR / name).read_text() for name in now})):
        stored = now


def tick(dt):
    global wait
    game.frame(pygame.event.get(), dt)
    pygame.display.flip()
    wait += dt
    if wait > CHECK:
        wait = 0.0
        store()
