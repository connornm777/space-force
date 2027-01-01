"""The scene before each boss fight. The world stands still while it is played, so nobody gets hurt, and a click skips it.

The black hole has its own, see arrival.py. `begin` says what a mission starts with, and `draw` paints what the world does not show."""
import math
import random

import numpy as np
import pygame

import visitors
from ending import smooth
from ui import BAD, text

IN, OUT = 1.2, 1.2                   # seconds for the view to get there, and back to the ship
LOUD = (255, 90, 70)


def begin(world):
    """The scene for the mission that has just begun, or None."""
    run = world.mission
    kind = SCENES.get(run.mission.key) if run else None
    return kind(world) if kind and world.player else None


def between(k, a, b):
    """From size a to size b, evenly for the eye."""
    return a * (b / a) ** smooth(k)


class Scene:
    lasts, lines, sounds = 10.0, (), ()      # sounds: (when, name)
    upright = None                           # the direction that is up in the picture, if it is not north

    def __init__(self, world):
        self.time, self.played = 0.0, 0
        self.begin(world)
        self.show(world, 0.0)

    def begin(self, world):
        pass

    def show(self, world, dt):
        """Move whatever moves in the scene to where it is now."""

    def finish(self, world):
        """Leave everything as the fight needs it."""

    @property
    def over(self):
        return self.time >= self.lasts

    @property
    def focus(self):
        """How much of the view belongs to the scene, from 0 to 1."""
        return smooth(self.time / IN) * (1 - smooth((self.time - self.lasts + OUT) / OUT))

    @property
    def words(self):
        return next((line for start, line in reversed(self.lines) if self.time >= start), None)

    @property
    def shown(self):
        return next((self.time - start for start, _ in reversed(self.lines) if self.time >= start), 0.0)

    def skip(self, world):
        if self.time < self.lasts - OUT:
            self.time, self.played = self.lasts - OUT, len(self.sounds)

    def update(self, world, dt):
        self.time += dt
        while self.played < len(self.sounds) and self.time >= self.sounds[self.played][0]:
            world.noise(self.sounds[self.played][1], world.player.pos if world.player else self.middle)
            self.played += 1
        self.show(world, dt)
        if self.time >= self.lasts - OUT:
            self.finish(world)


class CometScene(Scene):
    lasts = 10.5
    lines = ((0.8, "Far out in the dark, something has come loose."), (4.6, "A mountain of ice is falling straight towards Home."))
    sounds = ((0.6, "voice"), (4.8, "alarm"), (6.4, "alarm"), (8.0, "alarm"))

    def begin(self, world):
        self.comet, self.home = world.peril.comet, world.peril.planet

    def show(self, world, dt):
        self.comet.angle += 2 * self.comet.spin * dt

    @property
    def away(self):
        return smooth((self.time - 4.2) / 2.5)

    @property
    def middle(self):
        return self.comet.pos + (self.home.pos - self.comet.pos) * 0.5 * self.away

    @property
    def span(self):
        return between((self.time - 4.2) / 2.5, 210, 1.5 * math.hypot(*(self.comet.pos - self.home.pos)) + 800)


class BaseScene(Scene):
    lasts, span = 9.0, 120
    lines = ((0.8, "Anvil. The machine people have dug in here."), (3.6, "\"THIS WORLD IS OURS. TURN BACK, FLESH.\""), (6.3, "Their rail guns can hit you from very far away."))
    sounds = ((0.5, "voice"), (3.6, "machine"))

    def begin(self, world):
        self.place = np.mean([e.pos for e in world.fort.buildings], axis=0)
        out = self.place - world.fort.body.pos
        self.upright = math.atan2(out[1], out[0])
        self.middle = self.place + 14 * out / math.hypot(*out)


class MothershipScene(Scene):
    lasts = 13.0
    lines = ((0.8, "They were human once."), (3.4, "Long ago they left Earth behind, and traded flesh for steel, piece by piece."),
             (7.6, "\"RUST BELONGS TO THE MACHINES. YOU ARE OBSOLETE.\""))
    sounds = ((0.5, "voice"), (7.6, "machine"))
    speaks = 7.6

    def begin(self, world):
        self.craft = world.boss.craft(world)
        self.goal = self.craft.pos.copy()
        self.way = self.craft.vel / math.hypot(*self.craft.vel)

    def show(self, world, dt):
        self.craft.pos = self.goal - self.way * 260 * (1 - smooth(self.time / 8)) ** 1.5

    def finish(self, world):
        self.craft.pos = self.goal.copy()

    @property
    def middle(self):
        return self.goal - self.way * 215 * (1 - smooth(self.time / 8)) ** 1.5

    @property
    def span(self):
        return between((self.time - 3) / 5, 190, 75)


class GiantScene(Scene):
    lasts = 13.5
    zaps, grow = (2.6, 4.4, 6.0, 8.2), 1.3          # when each gray, and then the saucer, is hit by the ray, and how long it grows
    lines = ((0.6, "The grays have had enough."), (2.4, "\"ayyy lmao\""), (7.9, "\"ayyy lmao\""), (10.6, "Three giant grays, and one giant saucer."))
    sounds = ((2.4, "ayy"), (2.6, "zap"), (4.2, "ayy"), (4.4, "zap"), (5.8, "ayy"), (6.0, "zap"), (7.9, "ayy"), (8.2, "zap"), (9.4, "thud"))

    def begin(self, world):
        self.boss = world.boss
        self.craft, self.planet = self.boss.craft(world), self.boss.planet
        self.upright = self.boss.angle
        self.up = np.array([math.cos(self.upright), math.sin(self.upright)])

    def grown(self, k):
        """How far number k has grown, from 0 to 1, with a bounce."""
        t = (self.time - self.zaps[k]) / self.grow
        return 0.0 if t <= 0 else 1.0 if t >= 1 else smooth(t) + 0.12 * math.sin(3 * math.pi * t) * (1 - t)

    def show(self, world, dt):
        apart = self.widen(0.09, 0.4, 1.0)
        for k, (g, place) in enumerate(zip(self.boss.crew, visitors.PLACES)):
            g.tall = 1 + (visitors.GIANT - 1) * self.grown(k)
            g.angle_on = self.boss.angle + place * apart / self.planet.radius
            g.facing = -1 if k == 2 else 1
            g.gun = g.angle_on + (1.15 if self.time < self.zaps[3] - 0.5 else 0.25) * -g.facing
            g.settle()
        self.craft.scale = 1 + (visitors.WIDE_SAUCER - 1) * self.grown(3)
        self.craft.pos = self.planet.pos + (self.planet.radius + self.widen(9, 52, visitors.HOVER)) * self.up

    def finish(self, world):
        self.time, now = 99.0, self.time             # everything as it is at the end
        self.show(world, 0.0)
        self.time = now
        for g in self.boss.crew:
            g.follow()

    def widen(self, a, b, c):
        """From a to b while the first gray grows, and on to c with the others."""
        t = self.time - self.zaps[0]
        return between((t + 0.3) / 1.2, a, b) * between((t - 1.5) / 4.5, 1, c / b)

    @property
    def span(self):
        return self.widen(24, 105, 220)

    @property
    def middle(self):
        return self.planet.pos + (self.planet.radius + self.widen(5, 24, 52)) * self.up


class QueenScene(Scene):
    lasts, span = 10.5, 210
    lines = ((0.8, "The sand of Sahra is moving."), (3.4, "Every spider and every ant lion came from her."), (6.8, "You have taken her gold. She would like it back."))
    sounds = ((0.6, "rock-big"), (1.6, "rock-big"), (2.6, "rock-big"), (4.6, "whale"))

    def begin(self, world):
        self.queen = world.queen
        self.upright = self.queen.angle
        self.middle = self.queen.at(-8, 35)

    def show(self, world, dt):
        self.queen.heave = 2.8 * (1 - smooth((self.time - 1) / 3.5))        # buried, and then she comes up
        self.queen.place(self.time)
        if dt and 0.6 < self.time < 4.5:
            for _ in range(3):
                world.burst(self.queen.at(random.uniform(-80, 60), 1), 7 * self.queen.up, 1)

    def finish(self, world):
        self.queen.heave = 0.0
        self.queen.place(self.time)


SCENES = {"comet": CometScene, "siege": BaseScene, "mothership": MothershipScene, "carrier": GiantScene, "queen": QueenScene}


# ------------------------------------------------------------ drawing

def draw(surf, scene, flight):
    w, h = flight.size
    if isinstance(scene, CometScene) and 4.6 < scene.time < scene.lasts - 0.5:
        warning(surf, scene.time, "COMET INCOMING", "On course for Home")
    elif isinstance(scene, MothershipScene) and scene.time > scene.speaks:
        side = int(min(0.42 * h, 380))
        draw_machine(surf, pygame.Rect(40, h - 170 - side, side, side), scene.time, smooth((scene.time - scene.speaks) / 0.4))
    elif isinstance(scene, GiantScene):
        for k, start in enumerate(scene.zaps):
            t = scene.time - start
            if -0.3 < t < scene.grow + 0.5:
                draw_zap(surf, scene, flight, k, t)


def warning(surf, time, title, line):
    """A big red sign that flashes."""
    w, h = surf.get_size()
    on = time % 0.9 < 0.62
    band = pygame.Surface((w, 132), pygame.SRCALPHA)
    band.fill((120, 8, 4, 170 if on else 90))
    for y in (0, 118):
        for x in range(-40 + int(60 * time) % 48, w + 40, 48):
            pygame.draw.polygon(band, (255, 200, 40, 230), [(x, y + 14), (x + 14, y), (x + 38, y), (x + 24, y + 14)])
    surf.blit(band, (0, h * 0.3 - 66))
    text(surf, f"WARNING: {title}", (w / 2, h * 0.3 - 12), (255, 245, 235) if on else LOUD, 72, "center")
    text(surf, line, (w / 2, h * 0.3 + 30), (255, 220, 150), 28, "center")


def draw_zap(surf, scene, flight, k, t):
    """The green ray, rings around whoever grows, and what they say about it."""
    z = flight.shown_zoom
    hit = k == 3
    g = scene.boss.crew[1 if hit else k]
    head = g.pos + 1.15 * g.tall * g.up
    hand = g.pos + (0.45 * g.up + 0.9 * np.array([math.cos(g.gun), math.sin(g.gun)])) * g.tall
    target, size = (scene.craft.pos, 3.2 * scene.craft.scale) if hit else (g.pos + 0.5 * g.tall * g.up, 1.5 * g.tall)
    a, b = flight.px(hand), flight.px(target if hit else head)
    if 0 <= t < 0.9:
        n = np.array([b[1] - a[1], a[0] - b[0]], float) / max(math.dist(a, b), 1)
        points = [tuple(np.array(a) + (np.array(b) - a) * s + n * random.uniform(-7, 7) * (0 < s < 1)) for s in np.linspace(0, 1, 9)]
        pygame.draw.lines(surf, (60, 200, 90), False, points, 7)
        pygame.draw.lines(surf, (220, 255, 220), False, points, 3)
    if t >= 0:
        for j in range(3):
            r = (t * 1.5 + j / 3) % 1
            if t < scene.grow:
                pygame.draw.circle(surf, tuple(int(c * (1 - r)) for c in (120, 255, 150)), flight.px(target), max(3, size * z * (0.5 + r)), 3)
    x, y = flight.px(head + 0.8 * g.tall * g.up)
    box = pygame.Rect(0, 0, 200, 52)
    box.midbottom = max(110, min(flight.size[0] - 110, x + 70)), max(70, y - 18)
    pygame.draw.rect(surf, (245, 250, 245), box, border_radius=16)
    pygame.draw.polygon(surf, (245, 250, 245), [(box.centerx - 50, box.bottom - 2), (box.centerx - 24, box.bottom - 2), (x + 8, y)])
    text(surf, "ayyy lmao", box.center, (20, 40, 28), 36, "center")


def draw_machine(surf, box, time, seen):
    """The captain on the screen: half of the face is still human."""
    pad = pygame.Surface(box.size)
    pad.fill((16, 10, 14))
    s = box.width / 200
    at = lambda *points: [(x * s, y * s) for x, y in points]
    skin, steel, dark, red = (176, 148, 132), (128, 138, 152), (52, 58, 70), (255, 50, 36)
    pygame.draw.polygon(pad, (40, 44, 56), at((14, 200), (40, 158), (78, 146), (122, 146), (160, 158), (186, 200)))
    for x in (70, 84, 116, 130):                         # cables into the neck
        pygame.draw.line(pad, dark, *at((x, 128), (x + (x - 100) * 0.9, 190)), int(6 * s))
    face = [(100, 18), (66, 24), (48, 52), (46, 90), (58, 124), (82, 150), (100, 154)]
    pygame.draw.polygon(pad, skin, at(*face))
    pygame.draw.polygon(pad, steel, at(*[(200 - x, y) for x, y in face]))
    for a, b in (((100, 60), (146, 48)), ((108, 104), (150, 96)), ((126, 22), (122, 58)), ((130, 102), (124, 140))):
        pygame.draw.line(pad, dark, *at(a, b), max(1, int(2 * s)))
    for x, y in ((140, 60), (142, 88), (112, 32), (130, 130), (110, 146)):
        pygame.draw.circle(pad, dark, *at((x, y)), 3 * s)
    pygame.draw.line(pad, (120, 92, 82), *at((60, 64), (88, 68)), int(5 * s))                 # a tired brow and a human eye
    pygame.draw.ellipse(pad, (232, 228, 220), pygame.Rect(62 * s, 72 * s, 24 * s, 11 * s))
    pygame.draw.circle(pad, (70, 110, 140), *at((75, 77)), 5 * s)
    glow = 0.75 + 0.25 * math.sin(9 * time)
    for r, k in ((17, 0.3), (12, 0.6), (7, 1.0)):
        pygame.draw.circle(pad, tuple(int(c * k * glow) for c in red), *at((124, 77)), r * s)
    pygame.draw.circle(pad, (255, 220, 200), *at((124, 77)), 2.5 * s)
    pygame.draw.line(pad, (140, 110, 98), *at((100, 84), (92, 108)), int(3 * s))
    talk = 7 * abs(math.sin(11 * time)) * (time % 1.7 < 1.3)
    pygame.draw.polygon(pad, (40, 16, 18), at((78, 124), (122, 124), (118, 128 + talk), (82, 128 + talk)))
    for x in range(104, 122, 5):
        pygame.draw.line(pad, steel, *at((x, 123), (x, 129 + talk)), max(1, int(2 * s)))
    for y in range(int(30 * time) % 6, box.height, 6):       # lines of an old screen
        pygame.draw.line(pad, (10, 6, 10), (0, y), (box.width, y))
    pygame.draw.rect(pad, BAD, pad.get_rect(), 3)
    pad.set_alpha(int(255 * seen))
    surf.blit(pad, box)
