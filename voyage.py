"""Two small solar systems with a wide gulf between them. A warp drive crosses it in seconds, engines take minutes."""
import math

import numpy as np

import warp
from world import Body, World

GULF = np.array([56000.0, 16000.0])            # from one star to the other; it is 50,000 from the start to the other star


class Voyage(World):
    map_zoom, least_zoom = 0.0095, 0.004

    def arrange(self, craft, start):
        b = lambda name, x, y, *rest, **kw: Body(name, np.array([x, y], float), *rest, **kw)
        x, y = GULF
        self.bodies = sorted([
            b("Amber", 0, 0, 1500, 15, math.inf, (255, 205, 110), deadly=True, belt=(4000, 5500)),
            b("Cradle", 9000, -1500, 600, 6, 5000, (70, 130, 190), belt=(1100, 1800), air=1.0),
            b("Clinker", -5000, 6500, 380, 4, 3000, (185, 110, 75)),
            b("Orphan", 0.5 * x + 4000, 0.5 * y - 6000, 420, 5, 4000, (105, 110, 135)),
            b("Cobalt", x, y, 1200, 18, 26000, (150, 200, 255), deadly=True, belt=(3500, 4700)),
            b("Haven", x - 7000, y + 5000, 550, 5, 4000, (105, 175, 125), belt=(1200, 1900), air=0.8),
            b("Sleet", x + 5500, y + 6500, 300, 3, 2500, (205, 220, 235)),
        ], key=lambda body: body.reach)
        self.home = next(b for b in self.bodies if b.name == "Cradle")
        r = 1000.0
        craft.pos, craft.vel = self.home.pos + (0, r), np.array([self.home.orbit_speed(r), 0.0])

    def populate(self):
        """The gulf is empty."""
        if self.player and warp.top_speed(self, self.player.pos) > 6000:
            self.asteroids = [a for a in self.asteroids if self.away(a.pos) < 1150]
            return
        super().populate()
