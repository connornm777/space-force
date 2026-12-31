"""A comet on its way to a planet, and the forecast of where it will end up."""
import math
import random

import numpy as np

import air
from craft import perp
from world import DT, Asteroid, Body, World

SIZE, DANGEROUS = 42.0, 12.0        # radius of the comet; pieces smaller than the second burn up in the air
SOFTNESS = 1.0                      # it is ice, so it breaks far more easily than a rock of this size would
COMING = 240.0                      # seconds until it hits
SPEED, TILT = 100.0, 0.25           # speed at the ground, and how far from straight down (radians)
DEBRIS, LOOK = 16, 0.5              # rocks around it; seconds between forecasts
SAFE = 3.0                          # seconds the forecast has to stay good
SUN = np.array([0.94, 0.34])        # direction the sunlight comes from; the tail points away from it


class Comet(Asteroid):
    ice = True
    porous = 0.13                   # shocks die out in loose ice

    def __init__(self, pos, vel, radius):
        super().__init__(pos, vel, radius)
        n = 22
        self.shape = [(2 * math.pi * k / n, random.uniform(0.88, 1.06)) for k in range(n)]
        self.spin = random.uniform(0.05, 0.12)
        self.shade = 185

    @property
    def toughness(self):
        return self.size ** 2 * SOFTNESS

    def piece(self, pos, vel, size):
        return (Comet if size >= DANGEROUS else Asteroid)(pos, vel, size)


class Fate:
    """Where a piece is going: the path, seconds until it hits (None if it misses), and how low it gets."""

    def __init__(self, piece, path, hits, lowest):
        self.piece, self.path, self.hits, self.lowest = piece, path, hits, lowest


def foresee(body, piece):
    x, y = (piece.pos - body.pos).tolist()
    vx, vy = piece.vel.tolist()
    reach, time, lowest, path = body.radius + piece.radius, 0.0, math.inf, [piece.pos]
    for k in range(900):
        r = math.hypot(x, y)
        lowest = min(lowest, r - reach)
        if r < reach:
            return Fate(piece, path, time, lowest)
        if x * vx + y * vy > 0:                     # on its way out again
            if r > 3 * body.radius or lowest > 5 * body.radius:
                break
        dt = min(2.0, max(0.03, 0.01 * r / math.hypot(vx, vy)))
        g = -body.mu / r ** 3
        vx, vy = vx + g * x * dt / 2, vy + g * y * dt / 2
        x, y = x + vx * dt, y + vy * dt
        g = -body.mu / math.hypot(x, y) ** 3
        vx, vy = vx + g * x * dt / 2, vy + g * y * dt / 2
        time += dt
        if k % 3 == 0:
            path.append(body.pos + (x, y))
    return Fate(piece, path, None, lowest)


class Approach(World):
    """Deep space next to the comet, on the same course towards Home."""
    most_hostiles, map_zoom = 0, 0.03

    def arrange(self, craft, start):
        planet = Body("Home", np.zeros(2), 600, 6, math.inf, (70, 130, 190), air=1.0)
        self.bodies, self.home, self.hostile_wait = [planet], planet, math.inf
        side = random.choice((-1, 1))
        pos, vel = self.back_from_impact(planet, side)
        self.comet = Comet(pos, vel, SIZE)
        self.asteroids = [self.comet]
        self.struck, self.look, self.fates, self.calm = False, 0.0, [], 0.0
        way = vel / math.hypot(*vel)
        craft.pos, craft.vel = pos - way * 40 + perp(way) * 105, vel.copy()
        craft.angle = math.atan2(way[1], way[0]) - math.pi / 2
        while len(self.asteroids) < DEBRIS + 1:
            a, r = random.uniform(0, 2 * math.pi), random.uniform(90, 420)
            spot = pos + r * np.array([math.cos(a), math.sin(a)])
            if math.hypot(*(spot - craft.pos)) > 40:
                self.asteroids.append(Asteroid(spot, vel + np.random.uniform(-1.5, 1.5, 2), random.uniform(1.5, 5)))
        self.watch()

    @staticmethod
    def back_from_impact(planet, side):
        """Where it has to be now to hit in COMING seconds: the fall, run backwards from the ground."""
        a = random.uniform(1.0, 2.1)
        out = np.array([math.cos(a), math.sin(a)])
        pos = planet.pos + out * (planet.radius + SIZE)
        vel = SPEED * (out * math.cos(TILT) + side * perp(out) * math.sin(TILT))
        step = 0.02
        for _ in range(int(COMING / step)):
            rel = pos - planet.pos
            vel = vel - rel * (planet.mu / math.hypot(*rel) ** 3 * step)
            pos = pos + vel * step
        return pos, -vel

    @property
    def pieces(self):
        return [a for a in self.asteroids if isinstance(a, Comet)]

    def watch(self):
        self.fates = [foresee(self.home, p) for p in self.pieces]

    @property
    def threats(self):
        """Pieces that will hit, or come so low that the air catches them. The first to arrive comes first."""
        return sorted((f for f in self.fates if f.lowest < air.TOP), key=lambda f: math.inf if f.hits is None else f.hits)

    def step(self):
        super().step()
        self.look -= DT
        if self.look <= 0:
            self.look = LOOK
            self.watch()
        self.calm = 0.0 if self.threats or self.struck else self.calm + DT

    def land_asteroid(self, a, body):
        if not isinstance(a, Comet) or math.hypot(*(a.pos - body.pos)) > body.radius + a.radius:
            super().land_asteroid(a, body)
            return
        self.asteroids.remove(a)
        ground = body.pos + (a.pos - body.pos) * body.radius / math.hypot(*(a.pos - body.pos))
        for _ in range(3):
            self.burst(ground, a.vel * -0.2, 90)
        self.blasts.append([ground, 0.0])
        self.noise("boom", self.player.pos if self.player else ground)
        if not self.struck:
            self.events.append("The comet hit Home")
        self.struck = True

    @property
    def averted(self):
        return not self.struck and self.calm >= SAFE

    def populate(self):
        """Nothing new comes along."""
