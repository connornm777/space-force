"""A giant ant lion that lives inside a desert planet.

It digs from one hole to the next, comes up on the side where the ship is, and hurls boulders at it. Whoever comes close
to the ground, or lands, gets bitten: it lunges out of the nearest hole, and hardly any part survives its jaws."""
import math
import random

import numpy as np

from world import Asteroid, Body, World

RADIUS, GRAVITY, HOLES = 420.0, 5.0, 8
START = 950.0                        # distance from the middle at which the pilot starts
SIZES = (13.0, 10.0, 16.0, 23.0, 28.0, 30.0, 28.0, 22.0)      # radius of each piece that sticks out, head first
MASS = 60000.0
HEALTH = 1600.0
SHELL = 0.4                          # share of the damage that gets through the plates; its head has none
FLINCH = 450.0                      # so much damage during one visit makes it dive
TALL = 115.0                         # how far it rears up out of a hole
DIG, RUMBLE, QUICK = (1.6, 3.2), 1.6, 1.0     # seconds underground, and of dust from a hole before it comes; when it hunts
RISE, SINK, LUNGE = 110.0, 130.0, 330.0       # speed of its head
THROWS, WINDUP = (3, 5), 1.4        # boulders per visit, and seconds for each
FLING, ERROR = 95.0, 0.1           # their speed, and how badly it aims
BOULDERS = (2.2, 4.2)
NEAR, REACH = 130.0, 290.0           # it hunts ships lower than this, and bites this far from its hole
COIL, BITE = 0.7, 19.0               # it draws back this long before it lunges, and crushes everything this close to the middle of its jaws
REST = 1.6                           # seconds that it lies there after a lunge
SCORE = 4000
FAR = 1500.0                        # it leaves ships alone that are further away than this


def unit(v):
    return v / max(math.hypot(*v), 1e-6)


class Chitin(Asteroid):
    """A piece of the bug."""
    toughness, limb, tender, porous = HEALTH, True, 2.0, 0.15

    def __init__(self, bug, radius):
        super().__init__((0, 0), (0, 0), radius)
        self.whale, self.mass, self.spin = bug, MASS, 0.0


class Bug:
    def __init__(self, planet):
        self.planet = planet
        self.holes = [2 * math.pi * k / HOLES + 0.2 for k in range(HOLES)]
        self.body = [Chitin(self, r) for r in SIZES]
        self.health, self.hurt = HEALTH, 0.0
        self.mood, self.time, self.left = "under", 2.0, 0
        self.hole = self.holes[0]
        self.head = self.gate(self.hole)
        self.jaw, self.roar, self.saddle = 0.0, 0.0, None       # how far its jaws are open, and seconds of shaking left
        self.goal, self.bitten = None, False
        self.hunting = self.warned = False

    @property
    def dead(self):
        return self.health <= 0

    @property
    def out(self):
        return self.mood not in ("under", "rumble")

    @property
    def share(self):
        return max(0.0, self.health / HEALTH)

    def up(self, hole):
        return np.array([math.cos(hole), math.sin(hole)])

    def gate(self, hole):
        return self.planet.pos + self.planet.radius * self.up(hole)

    def wound(self, world, amount, piece):
        if self.dead:
            return
        amount *= 1.0 if piece is self.body[0] else SHELL
        self.health -= amount
        self.hurt += amount
        piece.glow = max(piece.glow, 0.15)
        if self.dead:
            self.mood, self.time = "dead", 0.0
            world.score += SCORE
            world.noise("boom", self.head)
            self.call(world)
            for b in self.body:
                world.burst(b.pos, np.zeros(2), 25)
            world.events.append("The bug is dead. The desert is quiet")
        elif self.hurt > FLINCH and self.mood in ("rise", "throw"):
            self.set("sink")

    def call(self, world):
        world.noise("whale", self.head)
        self.roar = 1.6

    def set(self, mood, time=0.0):
        self.mood, self.time = mood, time

    # ------------------------------------------------------------ what it does

    def far(self, craft):
        return math.hypot(*(craft.pos - self.planet.pos)) > FAR

    def nearest_hole(self, pos):
        return min(self.holes, key=lambda h: math.hypot(*(pos - self.gate(h))))

    def prey(self, world, hole):
        """Whether the ship is low enough, and close enough to this hole, to be bitten."""
        c = world.player
        return c is not None and not c.droplet and world.altitude(c.pos, self.planet) < NEAR and math.hypot(*(c.pos - self.gate(hole))) < REACH

    def update(self, world, dt):
        self.roar = max(0.0, self.roar - dt)
        self.time -= dt
        craft, base, up = world.player, self.gate(self.hole), self.up(self.hole)
        if self.mood == "dead":
            self.head = self.head + ((base - up * 60) - self.head) * 0.35 * dt
        elif self.mood == "under":
            if craft and self.time <= 0 and not self.far(craft):
                near = self.nearest_hole(craft.pos)
                self.hunting = self.prey(world, near)
                sides = sorted(self.holes, key=lambda h: math.hypot(*(craft.pos + craft.vel - self.gate(h))))
                self.hole = near if self.hunting else random.choice(sides[:3])
                self.set("rumble", QUICK if self.hunting else RUMBLE)
                world.noise("thud", self.gate(self.hole))
                if self.hunting:
                    world.events.append("The ground is shaking. Get away!")
        elif self.mood == "rumble":
            if random.random() < 0.5:
                world.burst(base, up * 12, 2)
            if self.time <= 0:
                self.head, self.hurt, self.left = base - up * 45, 0.0, random.randint(*THROWS)
                world.asteroids += self.body
                self.set("rise")
                world.burst(base, up * 20, 40)
                self.call(world)
                if not self.warned:
                    self.warned = True
                    world.events.append("Shoot it in the head. Stay high, it bites!")
        elif self.mood == "rise":
            if self.go(base + up * (0.55 if self.hunting else 1.0) * TALL, RISE * (2 if self.hunting else 1), dt):
                self.set("throw", WINDUP)
        elif self.mood == "throw":
            sway = np.array([-up[1], up[0]]) * 14 * math.sin(world.time * 1.7)
            self.go(base + up * TALL + sway, 40, dt)
            if craft is None:
                self.set("sink")
            elif self.prey(world, self.hole):
                self.set("coil", COIL)
                world.noise("contact", self.head)
            elif self.prey(world, self.nearest_hole(craft.pos)):
                self.set("sink")                      # on its way to a closer hole
            elif self.time <= 0:
                self.fling(world, craft)
                self.left -= 1
                self.set("throw" if self.left else "sink", WINDUP)
        elif self.mood == "coil":
            self.go(base + up * 45, 90, dt)
            if craft is None:
                self.set("sink")
            elif self.time <= 0:
                time = math.hypot(*(craft.pos - self.head)) / LUNGE
                way = craft.pos + craft.vel * time - self.head
                self.goal, self.bitten = self.head + unit(way) * min(math.hypot(*way) + 12, REACH + 40), False
                self.set("lunge", 1.4)
                self.call(world)
        elif self.mood == "lunge":
            there = self.go(self.goal, LUNGE, dt)
            self.bite(world)
            if there or self.time <= 0:
                self.set("rest", REST)
        elif self.mood == "rest":
            if self.time <= 0:
                self.set("sink")
        elif self.mood == "sink" and self.go(base - up * 45, SINK, dt):
            world.asteroids = [a for a in world.asteroids if a.whale is not self]
            self.set("under", 0.4 if craft and self.prey(world, self.nearest_hole(craft.pos)) else random.uniform(*DIG))
        opening = self.mood in ("coil", "lunge") or self.mood == "throw" and self.time < 0.4
        self.jaw = max(0.0, min(1.0, self.jaw + (4 if opening else -2.5) * dt))
        if self.out:
            self.place(dt)

    def go(self, spot, speed, dt):
        """Move the head towards a spot. Returns whether it is there."""
        rel = spot - self.head
        far = math.hypot(*rel)
        self.head = self.head + rel * min(1.0, speed * dt / max(far, 1e-6))
        return far < speed * dt + 0.5

    def place(self, dt):
        """Lay the body along a curve that leaves the hole straight up and ends at the head."""
        up = self.up(self.hole)
        base = self.gate(self.hole) - up * 40
        bend = base + up * 0.6 * math.hypot(*(self.head - base))
        for k, b in enumerate(self.body):
            t = 1 - k / (len(self.body) - 1)
            spot = (1 - t) ** 2 * base + 2 * t * (1 - t) * bend + t * t * self.head
            b.vel = (spot - b.pos) / dt if math.hypot(*(spot - b.pos)) < 40 else np.zeros(2)
            b.pos, b.angle = spot, 0.0

    def fling(self, world, craft):
        size = random.uniform(*BOULDERS)
        start = self.head + unit(craft.pos - self.head) * (SIZES[0] + size + 1)
        rel, time = craft.pos - start, 0.0
        fall = world.gravity(start[None])[0]
        for _ in range(4):                            # where the ship will be, and how far the boulder drops on the way
            time = min(6.0, math.hypot(*(rel + craft.vel * time - fall * time * time / 4)) / FLING)
        way = unit(rel + craft.vel * time - fall * time * time / 4)
        a = math.atan2(way[1], way[0]) + random.gauss(0, ERROR)
        world.asteroids.append(Asteroid(start, FLING * np.array([math.cos(a), math.sin(a)]), size))
        world.noise("throw", start)

    def bite(self, world):
        """Everything that comes between its jaws during a lunge is crushed."""
        jaws = self.head + unit(self.goal - self.head) * min(1.6 * SIZES[0], math.hypot(*(self.goal - self.head)))
        for craft in list(world.crafts):
            if craft.droplet:
                continue
            caught = np.flatnonzero(np.hypot(*(craft.world_parts() - jaws).T) < BITE)
            if len(caught):
                if not self.bitten and craft is world.player:
                    self.bitten = True
                    world.events.append("It bit you!")
                world.break_up(craft, caught, ())


class Dunes(World):
    """A desert planet full of holes, and what digs them."""
    most_hostiles, most_asteroids, map_zoom = 0, 0, 0.3

    def arrange(self, craft, start):
        self.home = None
        planet = Body("Sahra", np.zeros(2), RADIUS, GRAVITY, math.inf, (214, 170, 105))
        self.bodies, self.hostile_wait = [planet], math.inf
        self.bug = Bug(planet)
        craft.pos, craft.vel = np.array([0.0, START]), np.array([planet.orbit_speed(START), 0.0])

    def step(self):
        super().step()
        self.bug.update(self, 1 / 60)

    def populate(self):
        """No belt here. Boulders that nobody will meet again are cleared away."""
        if self.player is not None:
            loose = [a for a in self.asteroids if not a.whale]
            old = {id(a) for a in loose if math.hypot(*(a.pos - self.player.pos)) > 1600}
            old |= {id(a) for a in loose[:max(0, len(loose) - 40)]}
            self.asteroids = [a for a in self.asteroids if id(a) not in old]
