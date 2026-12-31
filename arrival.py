"""How the last fight begins: a ship of black magic flies into the hole, with the pirate on deck, and the hole opens an eye."""
import math

import numpy as np

from ending import smooth

LINES = ((1.2, "Something is coming, and it is not on any chart."), (4.4, "\"A hungry hole and nobody in it? Arr. It be MINE now!\""), (9.4, "The black hole has opened an eye."))
ENTERS, WAKES, LASTS = 8.0, 9.2, 12.0      # seconds until the ship is in the hole, the eye opens, and the pilot has the view back
FAR, TURNS = 620.0, 0.8                    # how far out it appears, and how much of a circle it flies on the way in
SIZE = 75.0                                # half the length of its hull
CLEAR = 200.0                              # rocks this close to the pilot's ship turn to dust


class Arrival:
    def __init__(self, world):
        self.hole, self.time, self.woken, self.inside = world.bodies[0], 0.0, False, False
        craft = world.player
        self.side = math.atan2(*(craft.pos - self.hole.pos)[::-1]) if craft else 0.0
        world.course, world.warp = None, None
        world.noise("voice", self.pos)

    @property
    def over(self):
        return self.time >= LASTS

    @property
    def focus(self):
        """How much of the view belongs to the scene, from 0 to 1."""
        return smooth(self.time / 1.5) * (1 - smooth((self.time - LASTS + 1.5) / 1.5))

    @property
    def words(self):
        return next((line for start, line in reversed(LINES) if self.time >= start), None)

    @property
    def shown(self):
        return next((self.time - start for start, _ in reversed(LINES) if self.time >= start), 0.0)

    @property
    def middle(self):
        return self.hole.pos + (self.pos - self.hole.pos) * 0.5 * (not self.inside)

    def spot(self, time):
        """Where the ship is: it circles in, faster and faster."""
        k = max(0.0, min(1.0, time / ENTERS))
        a = self.side + math.pi * 0.75 - 2 * math.pi * TURNS * k * k
        return self.hole.pos + FAR * (1 - k ** 1.7) * np.array([math.cos(a), math.sin(a)])

    @property
    def pos(self):
        return self.spot(self.time)

    @property
    def heading(self):
        way = self.spot(self.time + 0.05) - self.spot(self.time - 0.05)
        return math.atan2(way[1], way[0])

    @property
    def size(self):
        """The hole stretches time and light, so it seems to shrink as it falls in."""
        return SIZE * min(1.0, 0.15 + math.hypot(*(self.pos - self.hole.pos)) / 330)

    def skip(self, world):
        if 1.0 < self.time < WAKES:
            self.time = WAKES

    def update(self, world, dt):
        if self.over:
            return
        self.time += dt
        craft = world.player
        if craft:                                  # nobody is steering now, so keep the ship in orbit and out of trouble
            rel = craft.pos - self.hole.pos
            r = math.hypot(*rel)
            way = np.array([rel[1], -rel[0]]) / r
            want = way * math.copysign(self.hole.orbit_speed(r), float(way @ craft.vel) or 1.0) + rel / r * 60 * (r < 700)
            craft.vel = craft.vel + (want - craft.vel) * min(1.0, 1.5 * dt)
            for a in [a for a in world.asteroids if not a.whale and math.hypot(*(a.pos - craft.pos)) < CLEAR]:
                world.asteroids.remove(a)
                world.burst(a.pos, a.vel, 6)
        if self.time >= ENTERS and not self.inside:
            self.inside = True
            world.burst(self.hole.pos, np.zeros(2), 60)
            world.noise("swallow", self.hole.pos)
            world.noise("thunder", self.hole.pos)
        if self.time >= WAKES and not self.woken:
            self.woken = True
            world.wake()
            world.kraken.regrows = False
            world.kraken.call(world, self.hole.pos)
