"""What a comet does to a planet: a wave of rock and wreckage runs around it, and everything behind the wave burns.

`Doom` keeps the time and smashes what the wave reaches. `draw` paints it, for as much of the planet as is on the screen."""
import math
import random

import pygame

import numpy as np

from ending import smooth

STARTS, MEETS, LASTS = 0.8, 11.5, 15.0     # seconds until the wave sets off, until its two halves meet on the far side, and until the pilot has the view back
HIGH, LONG = 190.0, 470.0                  # how high the wave is, and how far it stretches back
FIRE = 45.0                                # height of the flames
BOOM = 1.7                                 # seconds between rumbles
# The outline of the wave, from its foot up over the breaking crest and down its back: (distance behind the front, height)
OUTLINE = ((0, 0), (22, 0.28), (20, 0.52), (-8, 0.72), (-48, 0.83), (-78, 0.80), (-72, 0.92), (-36, 1.0), (20, 0.98), (90, 0.82), (180, 0.56), (300, 0.28), (LONG, 0))
ROCK = ((58, 42, 36), (84, 62, 50), (112, 88, 72), (74, 66, 66))
METAL = ((150, 160, 180), (108, 118, 140), (60, 92, 150), (190, 110, 60))


class Doom:
    words, shown = None, 0.0

    def __init__(self, world, planet, ground):
        self.planet, self.time, self.rumble = planet, 0.0, 0.0
        out = ground - planet.pos
        self.angle = math.atan2(out[1], out[0])          # where the comet came down
        self.ground = ground
        world.course = world.warp = world.targeting = None
        dice = random.Random(4)
        # (place on its way round in the wave, depth below the surface, size, turn, side, colour, whether it is wreckage)
        self.lumps = [(dice.random(), dice.uniform(0.0, 0.75) ** 1.4, dice.uniform(7, 25), dice.uniform(0, 6.3), side, dice.random(), k % 4 == 0)
                      for side in (-1, 1) for k in range(110)]
        self.thrown = [(dice.gauss(0, 0.5), dice.uniform(60, 190), dice.uniform(5, 16), dice.random()) for _ in range(70)]
        self.veins = []                                   # cracks full of lava: (angle, depth) from the surface down
        for _ in range(90):
            a, deep = dice.uniform(-math.pi, math.pi), dice.uniform(0, 0.75) * planet.radius
            vein = [(a, deep)]
            for _ in range(5):
                deep += dice.uniform(-20, 60)
                a += dice.uniform(-1, 1) * 40 / max(60.0, planet.radius - deep)
                vein.append((a, max(0.0, min(0.95 * planet.radius, deep))))
            self.veins.append(vein)

    @property
    def over(self):
        return self.time >= LASTS

    @property
    def focus(self):
        """How much of the view belongs to this, from 0 to 1."""
        return smooth(self.time / 0.8) * (1 - smooth((self.time - LASTS + 1.2) / 1.2))

    @property
    def middle(self):
        """The view starts where the comet came down and then takes in the whole planet."""
        return self.ground + (self.planet.pos - self.ground) * smooth((self.time - 1.5) / 3)

    @property
    def span(self):
        """How much of the world is as high as the screen."""
        return 800 + (2 * self.planet.radius + 2.6 * HIGH - 800) * smooth((self.time - 1.5) / 3)

    @property
    def front(self):
        """How far round the wave has come, on both sides, as an angle."""
        k = max(0.0, min(1.0, (self.time - STARTS) / (MEETS - STARTS)))
        return math.pi * k ** 1.15

    @property
    def strength(self):
        """The wave rises at the start, and falls together once its halves have met."""
        return smooth((self.time - STARTS) / 1.6) * (1 - smooth((self.time - MEETS) / 1.8))

    def reached(self, pos):
        """Whether the wave has been at this place on the planet."""
        out = pos - self.planet.pos
        return self.time > STARTS and abs(math.remainder(math.atan2(out[1], out[0]) - self.angle, 2 * math.pi)) <= self.front

    def skip(self, world):
        if self.time > 1.0:
            self.time = max(self.time, LASTS - 1.2)

    def update(self, world, dt):
        self.time += dt
        ear = world.player.pos if world.player else self.ground
        self.rumble -= dt
        if self.rumble <= 0 and self.time < MEETS + 1:
            self.rumble = BOOM
            world.noise("boom", ear, 0.8)
        high = max(HIGH * self.strength, FIRE)
        for craft in list(world.crafts):
            if world.altitude(craft.pos, self.planet) < high and self.reached(craft.pos):
                world.break_up(craft, range(len(craft.parts)), ())
        world.asteroids = [a for a in world.asteroids if world.altitude(a.pos, self.planet) > high + a.radius or not self.reached(a.pos)]


def draw(surf, doom, view):
    """`view` is the Flight that is being drawn."""
    planet, z, time = doom.planet, view.shown_zoom, doom.time
    R, front, size = planet.radius, doom.front, math.hypot(*view.size)
    if not view.visible(planet.pos, R + 2 * HIGH):
        return

    def at(a, h):
        a += doom.angle
        return view.px((planet.pos[0] + (R + h) * math.cos(a), planet.pos[1] + (R + h) * math.sin(a)))

    # the part of the edge that is on the screen, as angles from where the comet came down
    rel = view.eye - planet.pos
    here, reach = math.remainder(math.atan2(rel[1], rel[0]) - doom.angle, 2 * math.pi), size / z / R
    whole = reach > 1.2
    pieces = [(-front, front)] if whole else [(max(-front, here + turn - reach), min(front, here + turn + reach)) for turn in (-2 * math.pi, 0.0, 2 * math.pi)]
    for low, high in pieces:
        if front and high > low:
            burn(surf, doom, at, low, high, z, R if whole else min(R, 1.5 * size / z))
    for vein in doom.veins:
        a = math.remainder(vein[0][0], 2 * math.pi)
        if abs(a) < front - 0.05:
            spots = [at(b, -deep) for b, deep in vein if deep < scorched(doom, b)]
            if len(spots) < 2:
                continue
            if any(0 <= x <= view.size[0] and 0 <= y <= view.size[1] for x, y in spots):
                glow = 0.7 + 0.3 * math.sin(2 * time + 9 * a)
                pygame.draw.lines(surf, (int(235 * glow), int(95 * glow), 20), False, spots, max(1, min(12, int(3 * z))))
    if doom.strength > 0.01:
        for side in (-1, 1):
            wave(surf, doom, at, side, z, R)
    impact(surf, doom, at, z)


def scorched(doom, a):
    """How deep the ground is burnt at an angle from where the comet came down. It eats its way in behind the wave."""
    R = doom.planet.radius
    return min(0.999 * R, 0.55 * max(0.0, doom.front - abs(a)) * R + 170 * max(0.0, doom.time - MEETS) + 10 * math.sin(23 * a) + 14)


def burn(surf, doom, at, low, high, z, deep):
    """Black ground from one angle to another, with a glowing edge and flames on it."""
    R, time = doom.planet.radius, doom.time
    n = max(2, min(420, int((high - low) * R / max(5, 7 / z))))
    edge = [low + (high - low) * k / n for k in range(n + 1)]
    for color, less in (((120, 38, 18), 0), ((46, 20, 16), 9)):
        pygame.draw.polygon(surf, color, [at(a, 0) for a in edge] + [at(a, -max(0.0, min(deep, scorched(doom, a) - less))) for a in reversed(edge)])
    step = (high - low) / n * R
    for color, thick in (((110, 34, 16), 26), ((190, 62, 18), 13), ((255, 130, 40), 5)):
        pygame.draw.polygon(surf, color, [at(a, 0) for a in edge] + [at(a, -thick) for a in reversed(edge)])
    for color, tall in (((190, 45, 15), 1.0), ((245, 115, 25), 0.68), ((255, 215, 95), 0.36)):
        tongues = []
        for k, a in enumerate(edge):
            s = round(a * R / max(step, 1e-6))
            lick = 0.5 + 0.25 * math.sin(0.9 * s + 5 * time) + 0.25 * math.sin(2.3 * s - 7.3 * time)
            fresh = min(1.0, (doom.front - abs(a)) * R / 120)
            tongues.append(at(a, FIRE * tall * fresh * (0.25 + 0.75 * lick) * (1.0 if s % 2 else 0.45)))
        pygame.draw.polygon(surf, color, tongues + [at(a, 0) for a in reversed(edge)])


def crest(doom, u):
    """The point a share u of the way along the outline of the wave: distance behind the front, and height."""
    k = min(len(OUTLINE) - 2, int(u * (len(OUTLINE) - 1)))
    t = u * (len(OUTLINE) - 1) - k
    (d, h), (e, i) = OUTLINE[k], OUTLINE[k + 1]
    return d + (e - d) * t, h + (i - h) * t


def wave(surf, doom, at, side, z, R):
    """One half of the wave: rock and torn metal, rolling up the front and breaking over it."""
    time, high = doom.time, HIGH * doom.strength
    spot = lambda d, h: at(side * max(0.0, doom.front - d / R), h)
    for color, share, back in (((48, 34, 30), 1.0, 0), ((70, 50, 42), 0.86, 16), ((92, 68, 56), 0.66, 34)):
        line = []
        for k in range(49):
            d, h = crest(doom, k / 48)
            rough = 1 + 0.05 * math.sin(3.1 * k + 6 * time) + 0.035 * math.sin(7.7 * k - 9 * time)
            line.append(spot(d + back, high * h * share * rough))
        pygame.draw.polygon(surf, color, line + [spot(LONG * k / 12, 0) for k in range(12, -1, -1)])
        if share == 1.0:
            pygame.draw.lines(surf, (225, 105, 40), False, line[4:36], max(1, int(4 * z)))        # lit by the fire
    for start, depth, big, turn, way, tint, metal in doom.lumps:
        if way != side:
            continue
        u = (start + 0.16 * time) % 1.0
        d, h = crest(doom, u)
        size = big * min(1.0, 4 * u, 5 * (1 - u)) * (0.4 + 0.6 * doom.strength)
        if size * z < 1:
            continue
        x, y = spot(d + 30 * depth, max(2.0, high * h * (1 - depth) + size * 0.3))
        a = turn + side * 3 * time
        c, s = math.cos(a) * size * z, math.sin(a) * size * z
        if metal:                                         # girders, panels and pieces of hull
            wide = 0.16 if tint < 0.4 else 0.5
            shape = [(x + c * u + s * v, y + s * u - c * v) for u, v in ((-1.2, -wide), (1.2, -wide), (1.0, wide), (-1.2, wide))]
            pygame.draw.polygon(surf, METAL[int(tint * 4)], shape)
            pygame.draw.polygon(surf, (30, 32, 42), shape, 1)
        else:
            shape = []
            for k in range(7):
                r = 0.75 + 0.3 * math.sin(5 * k + 20 * tint)
                b = 2 * math.pi * k / 7
                shape.append((x + r * (c * math.cos(b) + s * math.sin(b)), y + r * (s * math.cos(b) - c * math.sin(b))))
            pygame.draw.polygon(surf, ROCK[int(tint * 4)], shape)
            pygame.draw.polygon(surf, (32, 22, 20), shape, 1)


def impact(surf, doom, at, z):
    """The fireball where the comet came down, and the rocks it throws up. The same again, smaller, where the waves meet."""
    for since, place, much in ((doom.time, 0.0, 1.0), (doom.time - MEETS + 0.3, math.pi, 0.7)):
        if not 0 < since < 5:
            continue
        left = 1 - since / 5
        for color, share in (((120, 40, 20), 1.0), ((225, 90, 25), 0.8), ((255, 180, 70), 0.55), ((255, 245, 205), 0.3)):
            r = much * 240 * share * min(1.0, since * 2.2) ** 0.6 * (left if share == 1.0 else max(0.0, 1 - since / (4.5 * share + 0.6)))
            if r > 1:
                pygame.draw.circle(surf, color, at(place, r * 0.15), r * z)
        for lean, speed, size, tint in doom.thrown:
            h = much * speed * since - 26 * since ** 2
            if h > 0:
                a = place + math.sin(lean) * speed * since / 900
                pygame.draw.circle(surf, (255, int(110 + 120 * left * tint), 50) if tint > 0.5 else ROCK[int(tint * 4)], at(a, h), max(1, size * 0.6 * z))
