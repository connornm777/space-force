"""A round patch of space without a way out: what leaves on one side comes back in on the opposite side."""
import math
import random

import numpy as np

from world import Asteroid, Body, World

RIM = 300.0
ROCKS, MOST = 7, 14                 # asteroids in the first wave, and in the last ones
CLEAR = 90.0                        # no asteroids start this close to the ship
NEXT_WAVE = 4.0


class Arena(World):
    map_zoom, radar_range = 1.2, 330.0
    most_hostiles = 0

    def arrange(self, craft, start):
        self.home, self.rim = None, RIM
        hub = Body("Hub", np.zeros(2), 32, 4, math.inf, (150, 160, 175))
        self.bodies = [hub]
        craft.pos, craft.vel = np.array([0.0, 110.0]), np.array([hub.orbit_speed(110), 0.0])
        self.wave, self.wait = 0, 0.0
        self.send_wave(craft)

    def send_wave(self, craft):
        self.wave += 1
        for _ in range(min(MOST, ROCKS + 2 * (self.wave - 1))):
            while True:
                a, r = random.uniform(0, 2 * math.pi), RIM * random.uniform(0.4, 0.97)
                pos = r * np.array([math.cos(a), math.sin(a)])
                if math.hypot(*(pos - craft.pos)) > CLEAR:
                    break
            way = random.uniform(0, 2 * math.pi)
            self.asteroids.append(Asteroid(pos, random.uniform(6, 16) * np.array([math.cos(way), math.sin(way)]), random.uniform(4.4, 5.5)))

    def across(self, pos):
        """The place on the other side that a point beyond the rim is the same as."""
        return pos - 2 * RIM * pos / math.hypot(*pos)

    def step(self):
        super().step()
        for thing in (*self.asteroids, *self.crafts, *self.bullets, *self.slugs, *self.missiles, *(h for h in self.hooks if not h.holding)):
            x, y = thing.pos
            if x * x + y * y > RIM ** 2:
                here = thing.pos
                thing.pos = self.across(here)
                if thing is self.player and self.course and self.course.thing is None:
                    self.course.pos = self.course.pos + thing.pos - here
        self.radar.update(self, 0.0)

    def ghosts(self, things, depth):
        """What is close to the rim, as seen from the other side of it: (thing, place)."""
        return [(t, t.pos - 2 * RIM * t.pos / r) for t in things if (r := math.hypot(*t.pos)) > RIM - depth]

    def predict(self, craft, steps=205, longest=20.0):
        """See World.predict. It ends at the rim."""
        points, body = super().predict(craft, steps, min(longest, 0.5))
        out = next((k for k, (x, y) in enumerate(points) if x * x + y * y > RIM ** 2), None)
        return (points, body) if out is None else (points[:out + 1], None)

    def populate(self):
        """Without a mission, a bigger wave follows once everything is gone."""
        if self.mission or self.asteroids or self.player is None:
            self.wait = NEXT_WAVE
            return
        self.wait -= 1 / 60
        if self.wait <= 0:
            self.send_wave(self.player)
            self.events.append(f"Wave {self.wave}")
            self.noise("goal", self.player.pos)
