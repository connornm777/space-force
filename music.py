"""The music: a calm track for each level of the campaign, and themes for the boss fights. The files are in music/, and each
repeats without a seam for as long as it is wanted. tools/compose.py makes most of them.

Unlike the effects they are streamed from their files, one at a time. In the browser a file is only downloaded when
its level or fight begins, see `fetch`; what is playing goes on until it is there."""
from pathlib import Path

import pygame

from visitors import Giants

FOLDER = Path(__file__).parent / "music"
THEMES = {"mothership": "6-boss-machine-ship", "saucers": "7-boss-flying-saucers",
          "dark": "8-boss-black-hole-monster", "queen": "9-boss-insect-queen",
          "home": "10-level-home", "rust": "11-level-rust-and-anvil", "roswell": "12-level-roswell", "hive": "13-level-the-hive",
          "holes": "14-level-black-holes", "comet": "15-boss-comet"}
LEVELS = {"pad": "home", "orbit": "home", "fort": "rust", "roswell": "roswell", "homestead": "roswell", "hive": "hive", "whale": "hive",
          "twins": "holes", "kraken": "holes", "hole": "holes"}      # the track for each map, see levels.py
CALM = set(LEVELS.values())        # the others are boss themes
LOUD = 0.75                        # compared with the effects
FADE_IN, FADE_OUT = 1.5, 2.0       # seconds


def theme(world):
    """What to play: the theme of the boss the player is up against, or else the track of the level."""
    beast = world.kraken
    if beast and beast.phase in ("man", "judged", "dead"):       # the end is quiet
        return None
    return fight(world) or LEVELS.get(world.level)


def fight(world):
    beast, run = world.kraken, world.mission
    if beast and beast.phase in ("arms", "swell", "throw", "beams", "fade"):
        return "dark"
    if world.queen and not world.queen.dead:
        return "queen"
    if world.boss and world.boss.alive(world):
        return "saucers" if isinstance(world.boss, Giants) else "mothership"
    if run and run.mission.key == "comet" and not run.done and not world.peril.struck:
        return "comet"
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
        if want and want != self.playing and not self.ready(want):
            want = self.playing
        if self.playing and self.playing != want:
            self.level -= dt / FADE_OUT
            if self.level <= 0:
                pygame.mixer.music.stop()
                self.playing = None
        elif self.playing:
            self.level = min(1.0, self.level + dt / FADE_IN)
        elif want:
            self.start(want)
        if self.playing:
            pygame.mixer.music.set_volume(max(0.0, self.level) * LOUD * volume)

    def ready(self, name):
        """Whether a track can be played. If its file is not here yet, ask for it."""
        path = FOLDER / f"{THEMES[name]}.ogg"
        if name in self.broken or path.exists():
            return name not in self.broken
        if Music.fetch and name not in self.asked:
            self.asked.add(name)
            Music.fetch(path.name)
        return False

    def start(self, name):
        try:
            pygame.mixer.music.load(str(FOLDER / f"{THEMES[name]}.ogg"))
            pygame.mixer.music.set_volume(0)
            pygame.mixer.music.play(-1)
            self.playing, self.level = name, 0.0
        except pygame.error:           # a mixer that cannot read the file: the game goes on without
            self.broken.add(name)
