"""Two solar systems, so far apart that only a warp drive gets a ship from one to the other in reasonable time."""
import math

import numpy as np

import warp
from world import Body, World

GULF = np.array([560000.0, 210000.0])          # from one star to the other


class Voyage(World):
    map_zoom, least_zoom = 0.0009, 0.0006

    def arrange(self, craft, start):
        b = lambda name, x, y, *rest, **kw: Body(name, np.array([x, y], float), *rest, **kw)
        x, y = GULF
        self.bodies = sorted([
            b("Amber", 0, 0, 2500, 15, math.inf, (255, 205, 110), deadly=True, belt=(8000, 11000)),
            b("Cradle", 20000, -3000, 600, 6, 5000, (70, 130, 190), belt=(1100, 1800), air=1.0),
            b("Clinker", -9000, 13000, 380, 4, 3000, (185, 110, 75)),
            b("Orphan", 0.5 * x + 9000, 0.5 * y - 24000, 420, 5, 6000, (105, 110, 135)),
            b("Cobalt", x, y, 2000, 18, 250000, (150, 200, 255), deadly=True, belt=(7000, 9500)),
            b("Haven", x - 16000, y + 9000, 550, 5, 5000, (105, 175, 125), belt=(1200, 1900), air=0.8),
            b("Sleet", x + 11000, y + 15000, 300, 3, 2500, (205, 220, 235)),
        ], key=lambda body: body.reach)
        self.home = next(b for b in self.bodies if b.name == "Cradle")
        r = 1000.0
        craft.pos, craft.vel = self.home.pos + (0, r), np.array([self.home.orbit_speed(r), 0.0])

    def populate(self):
        """The gulf is empty."""
        if self.player and warp.top_speed(self, self.player.pos) >= warp.DEEP_SPEED:
            self.asteroids = [a for a in self.asteroids if self.away(a.pos) < 1150]
            return
        super().populate()
