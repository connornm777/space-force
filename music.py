"""Music for the boss fights. The themes are in music/, and each repeats without a seam for as long as its fight goes on.

Unlike the effects they are streamed from their files, one at a time. In the browser a theme is only downloaded when
its fight begins, see `fetch`."""
import math
from pathlib import Path

import pygame

from visitors import Carrier

FOLDER = Path(__file__).parent / "music"
THEMES = {"base": "5-boss-rail-gun-base", "mothership": "6-boss-mothership", "saucers": "7-boss-flying-saucers",
          "dark": "8-boss-black-hole-monster", "queen": "9-bug-planet"}
LOUD = 0.75                        # compared with the effects
FADE_IN, FADE_OUT = 1.5, 2.0       # seconds
HEARD, LOST = 3500.0, 4300.0       # distance from the base at which its theme begins, and at which it ends


def theme(world, now=None):
    """The boss the player is up against, or None. `now` is the theme that is playing already."""
    beast, run = world.kraken, world.mission
    if beast and beast.phase in ("arms", "swell", "throw", "fade"):
        return "dark"
    if world.queen and not world.queen.dead:
        return "queen"
    if world.boss and world.boss.craft(world):
        return "saucers" if isinstance(world.boss, Carrier) else "mothership"
    if run and run.mission.key == "siege" and world.fort.buildings:
        if world.player is None:
            return now
        near = min(math.hypot(*(e.pos - world.player.pos)) for e in world.fort.buildings)
        return "base" if near < (LOST if now == "base" else HEARD) else None
    return None


class Music:
    fetch = None                   # in the browser: a function that starts the download of a theme's file

    def __init__(self):
        self.playing, self.level = None, 0.0
        self.asked, self.broken = set(), set()

    def update(self, dt, want, volume):
        """Fade towards the theme that is wanted, or to silence."""
        if not pygame.mixer.get_init():
            return
        if self.playing and self.playing != want:
            self.level -= dt / FADE_OUT
            if self.level <= 0:
                pygame.mixer.music.stop()
                self.playing = None
        elif self.playing:
            self.level = min(1.0, self.level + dt / FADE_IN)
        elif want and want not in self.broken:
            self.start(want)
        if self.playing:
            pygame.mixer.music.set_volume(max(0.0, self.level) * LOUD * volume)

    def start(self, name):
        path = FOLDER / f"{THEMES[name]}.ogg"
        if not path.exists():
            if Music.fetch and name not in self.asked:
                self.asked.add(name)
                Music.fetch(path.name)
            return
        try:
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.set_volume(0)
            pygame.mixer.music.play(-1)
            self.playing, self.level = name, 0.0
        except pygame.error:           # a mixer that cannot read the file: the fight goes on without
            self.broken.add(name)
