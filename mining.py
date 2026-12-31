"""Gold: the asteroids around the insects' planet that are full of it, and the bins on the moon that it belongs in."""
import math
import random

import numpy as np

from craft import perp
from missions import NEED
from world import Asteroid

WHOLE = 3.0                          # size of a whole rock, which holds 100 tons
ROCKS = 6                            # in orbit at first
HEIGHTS = (270.0, 360.0)             # of their orbits, out of reach of the ant lions' jaws but not of their boulders
WIDE, HIGH = 7.0, 5.0                # half the width of a bin, and its height
ROOM = 2.5                           # what falls this far past its edges still counts


class Gold(Asteroid):
    gold = True
    HEAVY, HARD = 1.7, 6.0           # compared with rock

    def __init__(self, pos, vel, radius):
        super().__init__(pos, vel, radius)
        self.mass *= self.HEAVY
        self.nuggets = [(random.uniform(0, 2 * math.pi), random.uniform(0.1, 0.75), random.uniform(0.1, 0.24)) for _ in range(9)]      # angle, distance, size

    @property
    def toughness(self):
        return super().toughness * self.HARD

    @property
    def tons(self):
        return 100 * (self.size / WHOLE) ** 2

    def piece(self, pos, vel, size):
        return Gold(pos, vel, size)


class Mine:
    def __init__(self, planet, moon, bins):
        """`bins` are their angles on the moon."""
        self.planet, self.moon, self.bins = planet, moon, bins
        self.tons, self.open = 0.0, False
        self.filled = [0.0] * len(bins)

    def begin(self, world):
        self.open = True
        for k in range(ROCKS):
            self.add(world, 2 * math.pi * (k + random.uniform(0.2, 0.8)) / ROCKS)

    def add(self, world, a):
        out = np.array([math.cos(a), math.sin(a)])
        r = self.planet.radius + random.uniform(*HEIGHTS)
        world.asteroids.append(Gold(self.planet.pos + r * out, -perp(out) * self.planet.orbit_speed(r), WHOLE))

    def rocks(self, world):
        return [a for a in world.asteroids if a.gold]

    def place(self, k):
        """Bin number k: the middle of its floor, and which way is up."""
        up = np.array([math.cos(self.bins[k]), math.sin(self.bins[k])])
        return self.moon.pos + self.moon.radius * up, up

    def carried(self, world):
        """The gold that the ship has hold of, or None."""
        held = [h.catch for h in world.hooks] + [world.tractor.thing if world.tractor else None]
        return next((a for a in held if getattr(a, "gold", False) and a in world.asteroids), None)

    def update(self, world, dt):
        rocks = self.rocks(world)
        for a in rocks:
            for k in range(len(self.bins)):
                floor, up = self.place(k)
                rel = a.pos - floor
                if abs(float(rel @ perp(up))) < WIDE + ROOM and float(rel @ up) - a.radius < HIGH and float(rel @ up) > -a.radius:
                    self.take(world, a, k)
                    break
        if self.open and self.tons < NEED and self.tons + sum(a.tons for a in rocks) < NEED:       # some was lost in space
            self.add(world, random.uniform(0, 2 * math.pi))

    def take(self, world, a, k):
        world.asteroids.remove(a)
        self.tons += a.tons
        self.filled[k] += a.tons
        world.burst(a.pos, np.zeros(2), 20)
        world.noise("coins", a.pos)
        world.score += int(a.tons)
        world.events.append(f"{a.tons:.0f} tons of gold in the bin")
