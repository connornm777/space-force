"""The hangar: a place in the world where a ship can be changed, refuelled, restocked and repaired.

On a planet it is a landing pad. Among black holes there is no ground, so it is a station in orbit there, and a ship
that floats inside it slowly enough is held in place."""
import math

import numpy as np

from craft import WHEEL, perp

PAD = 130.0                          # how far to either side of the pad a landed ship still counts as being there
DOCK, GENTLE = 40.0, 6.0             # distance from the middle of a station, and speed, at which it takes hold of a ship


class Pad:
    def __init__(self, body, angle=math.pi / 2):
        self.body, self.angle = body, angle
        self.up = np.array([math.cos(angle), math.sin(angle)])
        self.vel = np.zeros(2)

    @property
    def pos(self):
        return self.body.pos + self.body.radius * self.up

    def place(self, craft):
        """Stand a ship on the pad."""
        low = (craft.r[:, 1] - np.where(craft.wheels, WHEEL, 0.5)).min()
        craft.pos, craft.vel, craft.angle = self.pos - self.up * low, np.zeros(2), self.angle - math.pi / 2

    def holds(self, craft):
        return bool(craft.landed) and math.hypot(*craft.vel) < 1 and math.hypot(*(craft.pos - self.pos)) < PAD

    def update(self, world, dt):
        pass


class Station:
    """Circles around the point (0, 0), clockwise like everything else."""
    body = None

    def __init__(self, radius, speed, angle=math.pi / 2):
        self.radius, self.speed, self.angle = radius, speed, angle

    @property
    def up(self):
        return np.array([math.cos(self.angle), math.sin(self.angle)])

    @property
    def pos(self):
        return self.radius * self.up

    @property
    def vel(self):
        return -perp(self.up) * self.speed

    def place(self, craft):
        craft.pos, craft.vel, craft.angle = self.pos, self.vel, 0.0

    def near(self, craft):
        return math.hypot(*(craft.pos - self.pos)) < DOCK

    def holds(self, craft):
        return self.near(craft) and math.hypot(*(craft.vel - self.vel)) < GENTLE

    def update(self, world, dt):
        self.angle -= self.speed / self.radius * dt
        craft = world.player
        if craft and self.holds(craft) and (craft.push is None or not np.any(craft.push)):
            craft.vel = craft.vel + ((self.vel - craft.vel) * 2 + (self.pos - craft.pos) * 0.5) * dt
