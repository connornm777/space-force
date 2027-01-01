"""The insect queen, the boss of the fourth level. She sits on the ground of a planet that is full of ant lions.

She lobs eggs that stick to ships and rocks and hatch spiders, and throws asteroids. The shell on her back soaks up nearly
everything, so shots only hurt from the side: from low over the ground, or standing on it. Before the whale has bitten her
it is closed tight, and nothing gets through, see sting.py."""
import math
import random

import numpy as np

from bug import aim_throw
from craft import perp
from spiders import Egg, Web
from world import Asteroid

HEALTH, SHELL = 1700.0, 0.06         # share of the damage that gets through the shell
SIDE, ABOVE = math.radians(30), math.radians(50)     # seen lower than this her flank is open, higher than that only her back shows
# (along the ground from her middle towards the head, height, radius) of the pieces of her body
PIECES = ((40, 25, 9), (24, 19, 12), (6, 19, 15), (-15, 23, 21), (-38, 22, 22), (-60, 16, 14))
MASS = 80000.0
REACH = 850.0                        # she leaves ships alone that are further away
EGG_EVERY, EGG_SPEED, EGG_ERROR = 3.4, 72.0, 0.08
CLUTCH, SPREAD = 3, 0.4              # eggs at a time. The first is aimed, the others are this far off
BROOD, CROWDED = 18, 30              # no more spiders than this hatch, and no more eggs come with this many of both
WEB_EVERY, WEB_SPEED, WEB_ERROR = 8.0, 125.0, 0.04
ROCK_EVERY, ROCK_SPEED, ROCK_ERROR, ROCKS = 6.0, 92.0, 0.07, (2.0, 3.8)
CLAWS, SNAP = 15.0, 0.8              # what comes this close to her is torn up, a part or two every so many seconds
TURN_TIME = 2.0                      # seconds before she turns to a ship on her other side
SCORE = 5000


class Flesh(Asteroid):
    toughness, limb, porous = HEALTH, True, 0.15

    def __init__(self, queen, radius):
        super().__init__((0, 0), (0, 0), radius)
        self.whale, self.mass, self.spin, self.angle = queen, MASS, 0.0, 0.0


class Queen:
    def __init__(self, world, planet, angle):
        self.planet, self.angle, self.facing = planet, angle, 1
        self.up = np.array([math.cos(angle), math.sin(angle)])
        self.body = [Flesh(self, r) for _, _, r in PIECES]
        world.asteroids += self.body
        self.health, self.roar, self.warned = HEALTH, 0.0, False
        self.egg_wait, self.rock_wait, self.web_wait, self.snap_wait, self.turn_wait = 3.0, 6.5, 5.0, 0.0, TURN_TIME
        world.swarm.HATCHED, world.swarm.CROWD = BROOD, 2      # so few on the whale do not keep it from eating
        self.bitten, self.stab = False, (0.0, self.up)      # how far her stinger is out, and where it goes
        self.heave = 0.0                 # how much she sinks down when she dies
        self.blocked = 0.0               # seconds that her shell still flashes from a shot
        self.place(0.0)

    @property
    def dead(self):
        return self.health <= 0

    @property
    def share(self):
        return max(0.0, self.health / HEALTH)

    def at(self, u, v):
        """A place given by the distance along the ground towards her head, and the height."""
        a = self.angle + self.facing * u / self.planet.radius
        return self.planet.pos + (self.planet.radius + v) * np.array([math.cos(a), math.sin(a)])

    def gap(self, pos):
        return min(math.hypot(*(b.pos - pos)) - b.radius for b in self.body)

    def guarded(self, world):
        """Whether her shell is still whole. Should the whale be dead, she can be hurt without its help."""
        return not self.bitten and world.whale is not None and not world.whale.dead

    @property
    def mouth(self):
        return self.at(57, 34)

    def place(self, time):
        for b, (u, v, r) in zip(self.body, PIECES):
            breath = 0.0 if self.dead else 0.8 * math.sin(1.6 * time + 0.05 * u)
            b.pos = self.at(u, (v + breath) * (1 - 0.35 * self.heave))
            b.vel = np.zeros(2)

    def openness(self, pos):
        """Share of the damage that a shot from this place does."""
        rel = pos - self.at(-10, 18)
        high = math.atan2(rel @ self.up, abs(rel @ perp(self.up)))
        return SHELL + (1 - SHELL) * max(0.0, min(1.0, (ABOVE - high) / (ABOVE - SIDE)))

    def wound(self, world, amount, piece):
        if self.dead:
            return
        share = 0.0 if self.guarded(world) else self.openness(world.player.pos) if world.player else SHELL
        self.health -= amount * share
        if share < 0.5:
            self.blocked = 0.2
            if not self.warned:
                self.warned = True
                world.events.append("Nothing gets through her shell. The whale could bite it open" if self.guarded(world)
                                    else "Her shell stops it. Shoot her from the side, low over the ground")
        else:
            piece.glow = max(piece.glow, 0.15)
        if self.dead:
            world.score += SCORE
            world.kills += 1
            world.events.append("The queen is dead")
            world.noise("boom", self.body[2].pos)
            self.call(world)
            for b in self.body:
                world.burst(b.pos, np.zeros(2), 30)
            for c in list(world.swarm.crawlers):
                world.swarm.squash(world, c)

    def call(self, world):
        world.noise("whale", self.body[0].pos)
        self.roar = 1.6

    def update(self, world, dt):
        self.roar, self.blocked = max(0.0, self.roar - dt), max(0.0, self.blocked - dt)
        self.place(world.time)
        if world.sting and not world.sting.over:
            return
        if self.dead:
            self.heave = min(1.0, self.heave + 0.6 * dt)
            return
        craft = world.player
        if craft is None or math.hypot(*(craft.pos - self.body[2].pos)) > REACH:
            return
        side = 1 if (craft.pos - self.body[2].pos) @ perp(self.up) > 0 else -1
        self.turn_wait = self.turn_wait - dt if side != self.facing else TURN_TIME
        if self.turn_wait <= 0:
            self.facing = side
        self.egg_wait -= dt
        self.rock_wait -= dt
        self.web_wait -= dt
        self.snap_wait -= dt
        if self.egg_wait <= 0:
            self.egg_wait = EGG_EVERY * random.uniform(0.8, 1.3)
            start = self.at(-66, 34)
            for k in range(min(CLUTCH, CROWDED - len(world.swarm.crawlers))):
                world.swarm.add(world, Egg(world.swarm, start, aim_throw(world, start, craft, EGG_SPEED, SPREAD if k else EGG_ERROR)))
            world.noise("squash", start)
        if self.web_wait <= 0 and not craft.droplet:
            self.web_wait = WEB_EVERY * random.uniform(0.8, 1.3)
            if not any(isinstance(c, Web) for c in world.swarm.crawlers):
                world.swarm.add(world, Web(world.swarm, self, self.mouth, aim_throw(world, self.mouth, craft, WEB_SPEED, WEB_ERROR)))
                world.noise("hiss", self.mouth)
        if self.rock_wait <= 0:
            self.rock_wait = ROCK_EVERY * random.uniform(0.8, 1.3)
            size = random.uniform(*ROCKS)
            start = self.at(44, 40 + size)
            world.asteroids.append(Asteroid(start, aim_throw(world, start, craft, ROCK_SPEED, ROCK_ERROR), size))
            world.noise("throw", start)
        if self.snap_wait <= 0 and not craft.droplet:
            spots = craft.world_parts()
            caught = np.flatnonzero(np.min([np.hypot(*(spots - b.pos).T) - b.radius for b in self.body], axis=0) < (CLAWS if craft.landed else 3.0))
            if len(caught):
                self.snap_wait = SNAP
                world.events.append("She is tearing your ship apart!")
                world.break_up(craft, caught[:2], ())
