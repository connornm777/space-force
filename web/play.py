"""Runs the game in a browser, where page.js calls it. The game is the same one, see build.py."""
import json

import page
import pygame

import parts
import sound
from main import Game
from music import Music

HEIGHT, LEAST = 800, (1100, 640)     # the picture is drawn at most this high, at least this large, and then stretched
CHECK = 0.5                          # seconds between looks for changed files in saves/

game, stored, wait = None, None, 0.0


def fitting():
    """Size of the picture: the shape of the window, but never so many pixels that drawing gets slow."""
    w, h = (max(1, n) for n in page.size())
    k = max(min(1.0, HEIGHT / h), LEAST[0] / w, LEAST[1] / h)
    return int(w * k), int(h * k)


def begin():
    global game, stored
    parts.SAVE_DIR.mkdir(exist_ok=True)
    for name, text in json.loads(page.load()).items():
        (parts.SAVE_DIR / name).write_text(text)
    stored = stamps()
    sound.BUFFER = 2048              # with less, the sound stutters whenever a frame takes long
    Music.fetch = page.music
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
