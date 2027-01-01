"""How the last fight begins: a ship of black magic comes by, with a pirate who is after the gold around the hole. The lump he
reels in knocks his chest of cursed treasure overboard. It falls into the hole, and he jumps in after it. His greedy soul is what wakes the hole up."""
import math

import numpy as np

from ending import smooth

LINES = ((1.0, "Gold circles the black hole. And gold brings pirates."), (4.0, "\"Arr! Every last lump of it goes in me cursed chest!\""),
         (7.7, "\"No! No, no, no! Me treasure!\""), (11.7, "The hole swallows the chest, and the curse with it."), (13.4, "\"That be MY gold! Give it BACK!\""),
         (16.9, "Nothing is left of him but a greedy soul."), (18.9, "And now the dark has one."), (20.9, "It wants more."), (23.6, "It wants everything."))
OPENS, DROPS, SUNK = 4.2, 7.5, 11.5        # seconds until the chest opens, slides off the deck, and is in the hole
JUMPS, ENTERS = 13.2, 16.4                 # until he jumps after it, and is in there as well
WAKES, GROWN, LOOKS, LASTS = 20.6, 23.2, 22.8, 27.0       # the arms burst out, are as long as they get, the eye opens, and the pilot has the view back
BEATS = (17.4, 18.6, 19.5, 20.1, 20.4)     # of its heart, faster and faster
FAR, NEAR, TURNS = 620.0, 330.0, 0.45      # how far out it appears and stays, and how much of a circle it flies in between
SIZE = 75.0                                # half the length of its hull
HAULS, KNOCKS = 1.8, DROPS - 0.4           # he harpoons a lump of gold, and it hits the hull
SINKS = 15.0                               # when the empty ship begins to fall in, too
ARMS_FROM = 20.0                           # length of the arms when they burst out
CLEAR = 200.0                              # rocks this close to the pilot's ship turn to dust


class Arrival:
    def __init__(self, world):
        self.haul = world.haul                     # the lump of gold he reels in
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
    def span(self):
        """Height of the view: close to the hole when he falls in, and wide once the arms come out."""
        close = smooth((self.time - JUMPS - 0.8) / (ENTERS - JUMPS - 0.8))
        return 560 - 250 * close + 470 * smooth((self.time - WAKES + 0.3) / 1.6)

    @property
    def words(self):
        return next((line for start, line in reversed(LINES) if self.time >= start), None)

    @property
    def shown(self):
        return next((self.time - start for start, _ in reversed(LINES) if self.time >= start), 0.0)

    @property
    def middle(self):
        return self.hole.pos + (self.pos - self.hole.pos) * 0.5 * (1 - smooth((self.time - JUMPS - 0.8) / (ENTERS - JUMPS - 0.8)))

    def spot(self, time):
        """Where the ship is: it circles in, stays there, and sinks once nobody steers it any more."""
        k, sunk = smooth(time / 6), max(0.0, min(1.0, (time - SINKS) / 4)) ** 2
        a = self.side + math.pi * 0.75 - 2 * math.pi * TURNS * k - 0.006 * time - 1.5 * sunk
        return self.hole.pos + (FAR + (NEAR - FAR) * k) * (1 - sunk) * np.array([math.cos(a), math.sin(a)])

    @property
    def pos(self):
        return self.spot(self.time)

    @property
    def gone(self):
        """Whether the ship has followed them into the hole."""
        return self.time > SINKS and math.hypot(*(self.pos - self.hole.pos)) < 1.3 * self.hole.radius

    @property
    def heading(self):
        way = self.spot(self.time + 0.05) - self.spot(self.time - 0.05)
        a = math.atan2(way[1], way[0])
        level = 0.0 if self.hole.pos[0] > self.pos[0] else math.pi       # it lies nearly still while he counts his gold
        calm = smooth((self.time - 3) / 1.5) * (1 - smooth((self.time - SINKS) / 1.5))
        since = self.time - DROPS + 0.5                                 # a lurch, and the chest slides off
        lurch = 0.3 * math.sin(4 * since) * math.exp(-0.9 * since) if since > 0 else 0.03 * math.sin(2 * self.time)
        return level + ((a - level + math.pi) % (2 * math.pi) - math.pi) * (1 - 0.9 * calm) - lurch * math.cos(level)

    @property
    def size(self):
        """The hole stretches time and light, so the ship seems to shrink as it falls in."""
        return SIZE * min(1.0, 0.1 + math.hypot(*(self.pos - self.hole.pos)) / 300)

    @property
    def lid(self):
        """How far the chest is open."""
        return smooth((self.time - OPENS) / 0.8)

    def fall(self, start, end, off, late=0.0):
        """Where something is that leaves the deck at `start` and is in the hole at `end`, or None. `off` is where on the deck it was,
        forward and up."""
        k = (self.time - late - start) / (end - start)
        if not 0 <= k < 1:
            return None
        left = self.hole.pos[0] < self.spot(start)[0]
        rel = self.spot(start) + np.array([-off[0] if left else off[0], off[1]]) - self.hole.pos
        a, r = math.atan2(rel[1], rel[0]) - 0.7 * k ** 3, math.hypot(*rel) * (1 - k ** 2.2)
        hop = np.array([0.0, 60 * k * (1 - k) ** 2])
        return self.hole.pos + r * np.array([math.cos(a), math.sin(a)]) + hop

    @property
    def chest(self):
        return self.fall(DROPS, SUNK, (-30.0, 12.0))

    @property
    def lump(self):
        """Where the lump of gold is that he reels in. It swings into the hull, and falls into the hole as well."""
        if HAULS < self.time < KNOCKS:
            k = (self.time - HAULS) / (KNOCKS - HAULS)
            return self.pos + np.array([0.0, -25.0]) + (1 - k ** 2.5) * (self.hole.pos - self.pos) * 0.62 + 45 * math.sin(math.pi * k) * np.array([1.0, 0.3])
        return self.fall(KNOCKS, SUNK + 0.6, (0.0, -25.0)) if self.time >= KNOCKS else None

    @property
    def soul(self):
        """His soul on its way from the edge of the hole to its heart: (distance from the middle as a share of the radius, angle), or None."""
        k = (self.time - ENTERS) / 1.9
        return ((1 - smooth(k)) * 0.8, self.side + 2.0 - 7 * smooth(k)) if k >= 0 and self.time < WAKES + 0.5 else None

    @property
    def man(self):
        return self.fall(JUMPS, ENTERS, (-45.0, 45.0))

    @property
    def greed(self):
        """How much of the curse the hole has taken in, from 0 to 1."""
        return 0.25 * smooth((self.time - SUNK) / 0.6) + 0.75 * smooth((self.time - ENTERS) / (WAKES - ENTERS))

    @property
    def beat(self):
        """How strongly its heart beats now, from 0 to 1."""
        return max((math.exp(-4 * (self.time - b)) for b in (SUNK, ENTERS, *BEATS, WAKES) if self.time >= b), default=0.0)

    def skip(self, world):
        if 1.0 < self.time < WAKES:
            self.time = WAKES

    def update(self, world, dt):
        if self.over:
            return
        before, self.time = self.time, self.time + dt
        for moment, sound in ((HAULS, "harpoon"), (KNOCKS, "thud"), (KNOCKS, "rock-small"), (ENTERS + 0.4, "voice"), (OPENS, "coins"), (OPENS + 1.2, "coins"), (DROPS - 0.4, "clank"), (DROPS, "help"), (JUMPS, "help"), (SUNK, "swallow"), (SUNK, "hole-go"),
                              *((b, "thud") for b in BEATS), (LOOKS, "gnaw")):
            if before < moment <= self.time:
                world.noise(sound, self.hole.pos if moment >= SUNK else self.pos)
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
        if self.time >= WAKES and not self.woken:
            self.woken = True
            world.wake()
            world.kraken.regrows = False
            world.kraken.call(world, self.hole.pos)
            world.noise("thunder", self.hole.pos)
            world.burst(self.hole.pos, np.zeros(2), 120)
        if self.woken and world.kraken:
            self.unfold(world)

    def unfold(self, world):
        """The arms burst out one after the other, and then it opens its eye."""
        beast = world.kraken
        for k, arm in enumerate(beast.arms):
            late = 0.22 * (k * 5 % len(beast.arms))
            t = max(0.0, min(1.0, (self.time - WAKES - late) / (GROWN - WAKES - 1.1)))
            out = 1 - (1 - t) ** 3
            a = arm.slot + 1.1 * (1 - out) + 0.4 * math.sin(1.4 * self.time + arm.phase)
            arm.tip = self.hole.pos + (ARMS_FROM + 300 * out) * np.array([math.cos(a), math.sin(a)])
            arm.vel = np.zeros(2)
            beast.place(world, arm, None)
        blink = 1 - 0.9 * math.exp(-((self.time - LOOKS - 1.0) / 0.1) ** 2)
        beast.lid = smooth((self.time - LOOKS) / 0.7) * blink
