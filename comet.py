"""A comet on its way to a planet, and the forecast of where it will end up."""
import math
import random

import numpy as np

import air
from doom import Doom
from craft import perp
from world import Asteroid

SIZE, DANGEROUS = 32.0, 12.0        # radius of the comet; pieces smaller than the second burn up in the air
SOFTNESS = 1.3                      # it is ice, so it breaks far more easily than a rock of this size would
COMING = 160.0                      # seconds until it hits
SPEED, TILT = 73.5, 0.25            # speed at the ground, and how far from straight down (radians)
FROM = (1.9, 2.6)                   # directions it may come from, away from Pebble
DEBRIS, LOOK = 8, 0.5              # rocks around it; seconds between forecasts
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
        return (Comet if size >= DANGEROUS else Crumb)(pos, vel, size)


class Crumb(Asteroid):
    """A small piece of a comet. The air burns it up before it reaches the ground."""
    crumb = True

    def piece(self, pos, vel, size):
        return Crumb(pos, vel, size)


class Fate:
    """Where a piece is going: the path, seconds until it hits (None if it misses), and how low it gets."""

    def __init__(self, piece, path, hits, lowest):
        self.piece, self.path, self.hits, self.lowest = piece, path, hits, lowest


def foresee(body, piece):
    x, y = (piece.pos - body.pos).tolist()
    vx, vy = piece.vel.tolist()
    reach, time, lowest, path = body.radius + piece.radius, 0.0, math.inf, [piece.pos]
    falling = False
    for k in range(900):
        r = math.hypot(x, y)
        lowest = min(lowest, r - reach)
        if r < reach:
            return Fate(piece, path, time, lowest)
        if x * vx + y * vy <= 0:
            falling = True
        elif (falling and (r > 3 * body.radius or lowest > 5 * body.radius)          # it has passed and is on its way out again
              or (vx * vx + vy * vy) / 2 > body.mu / r):                          # or it never comes back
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


class Peril:
    """A comet that falls towards a planet, and the watch on where its pieces are going."""

    def __init__(self, world, planet):
        self.world, self.planet = world, planet
        pos, vel = self.back_from_impact()
        self.comet = Comet(pos, vel, SIZE)
        world.asteroids.append(self.comet)
        self.struck, self.look, self.fates, self.calm = False, 0.0, [], 0.0
        for _ in range(DEBRIS):
            a, r = random.uniform(0, 2 * math.pi), random.uniform(90, 420)
            spot = pos + r * np.array([math.cos(a), math.sin(a)])
            world.asteroids.append(Asteroid(spot, vel + np.random.uniform(-1.5, 1.5, 2), random.uniform(1.5, 5)))
        self.watch()

    def back_from_impact(self):
        """Where it has to be now to hit in COMING seconds: the fall, run backwards from the ground."""
        a = random.uniform(*FROM)
        out = np.array([math.cos(a), math.sin(a)])
        rel = out * (self.planet.radius + SIZE)
        vel = SPEED * (out * math.cos(TILT) + perp(out) * math.sin(TILT))
        step = 0.02
        for _ in range(int(COMING / step)):
            vel = vel - rel * (self.planet.mu / math.hypot(*rel) ** 3 * step)
            rel = rel + vel * step
        return self.planet.pos + rel, -vel

    @property
    def pieces(self):
        return [a for a in self.world.asteroids if isinstance(a, Comet)]

    def watch(self):
        self.fates = [foresee(self.planet, p) for p in self.pieces]

    @property
    def threats(self):
        """Pieces that will hit, or come so low that the air catches them. The first to arrive comes first."""
        return sorted((f for f in self.fates if f.lowest < air.TOP), key=lambda f: math.inf if f.hits is None else f.hits)

    def update(self, dt):
        self.look -= dt
        if self.look <= 0:
            self.look = LOOK
            self.watch()
        self.calm = 0.0 if self.threats or self.struck else self.calm + dt

    def strike(self, piece, body):
        """A big piece has come down. If it is on the planet to protect, that is the end of it."""
        world = self.world
        world.asteroids.remove(piece)
        out = piece.pos - body.pos
        ground = body.pos + out * body.radius / math.hypot(*out)
        for _ in range(3):
            world.burst(ground, piece.vel * -0.2, 90)
        world.blasts.append([ground, 0.0])
        world.noise("boom", world.player.pos if world.player else ground)
        if body is self.planet and not self.struck:
            self.struck = True
            world.events.append(f"The comet hit {body.name}")
            world.doom = Doom(world, body, ground)

    @property
    def averted(self):
        return not self.struck and self.calm >= SAFE
