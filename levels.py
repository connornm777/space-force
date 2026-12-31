"""All the levels: where a flight can take place. Missions use them too, see missions.py."""
import math
import random
from dataclasses import dataclass

import numpy as np

import bug
import hostiles
import missions
from base import Pad
from bug import Dunes
from craft import WHEEL, cross, perp
from fluid import Fluid
from fort import Fort
from herd import Herd
from hyperbolic import Hyperbolic
from kraken import Lair
from twins import Twins
from voyage import Voyage
from whale import Whale
from world import ASTEROID_RANGE, DT, Asteroid, Body, World

RING, RING_ROCKS = (1000.0, 1200.0), 220


class Ring(World):
    """A planet with a ring so full of rocks that you fly through it, not past it."""
    map_zoom = 0.2

    def arrange(self, craft, start):
        self.home = None
        self.bodies = [Body("Shepherd", np.array([-1500.0, 900.0]), 100, 2.5, 260, (165, 160, 150)),
                       Body("Halo", np.zeros(2), 550, 7, math.inf, (205, 175, 125), belt=RING)]
        planet, r = self.bodies[1], sum(RING) / 2
        craft.pos, craft.vel = np.array([0.0, r]), np.array([planet.orbit_speed(r), 0.0])
        for _ in range(4 * RING_ROCKS):
            self.add_rock(25.0)

    def add_rock(self, least):
        """Put a rock in the ring, at least this far from the player but not out of range."""
        if len(self.asteroids) >= RING_ROCKS or self.player is None:
            return
        planet, here = self.bodies[1], self.player.pos
        r, a = random.uniform(*RING), math.atan2(here[1], here[0]) + random.uniform(-0.8, 0.8)
        out = np.array([math.cos(a), math.sin(a)])
        if least < self.distance(out * r, here) < ASTEROID_RANGE:
            drift = np.random.uniform(-3, 3, 2)
            self.asteroids.append(Asteroid(out * r, -perp(out) * planet.orbit_speed(r) + drift, random.uniform(1.2, 5)))

    def populate(self):
        if self.player is None:
            return
        here = self.player.pos
        self.asteroids = [a for a in self.asteroids if self.away(a.pos) < 1.1 * ASTEROID_RANGE]
        self.add_rock(0.75 * ASTEROID_RANGE)


class Pocket(World):
    """A handful of planets small enough to run around, close enough to jump between."""
    map_zoom = 0.22

    def arrange(self, craft, start):
        self.home = None
        b = lambda name, x, y, radius, gravity, color: Body(name, np.array([x, y], float), radius, gravity,
                                                            radius + 110, color)
        self.bodies = [
            b("Pip", 0, 620, 70, 4, (110, 175, 120)), b("Crumb", 420, 560, 45, 4, (200, 150, 100)),
            b("Marble", 700, 180, 90, 4, (100, 140, 200)), b("Button", 480, -330, 55, 5, (200, 110, 120)),
            b("Acorn", 60, -640, 80, 4, (170, 130, 90)), b("Bead", -400, -420, 40, 5, (180, 180, 190)),
            b("Thimble", -690, -40, 65, 4, (150, 120, 190)), b("Dot", -430, 420, 35, 6, (220, 200, 110)),
            Body("Ember", np.zeros(2), 100, 5, math.inf, (255, 170, 80), deadly=True),
        ]
        pad = self.bodies[0]
        craft.pos = pad.pos + (0, pad.radius - (craft.r[:, 1].min() - 0.5))


class Giant(World):
    """A planet so big and heavy that reaching orbit takes a strong ship and most of its fuel."""
    map_zoom = 0.02
    clear_height = 800.0             # no hostile ships during the climb

    def arrange(self, craft, start):
        self.home = None
        planet = Body("Colossus", np.zeros(2), 10000, 18, math.inf, (150, 90, 70))
        self.bodies = [planet]
        craft.pos = np.array([0.0, planet.radius - (craft.r[:, 1].min() - 0.5)])

    def populate(self):
        """Rocks only high up, going the same way round as the ship: the other way they would be twice as fast as it."""
        if self.player and self.altitude(self.player.pos, self.bodies[0]) > 1000:
            super().populate()

    def add_orbiting(self, pos):
        before = len(self.asteroids)
        super().add_orbiting(pos)
        if len(self.asteroids) > before and cross(self.player.pos, self.player.vel) > 0:
            self.asteroids[-1].vel = -self.asteroids[-1].vel


class Invasion(World):
    """Flying saucers over a planet with a thick belt of asteroids, which they use as ammunition."""
    hostile_kinds, most_hostiles, hostile_every, most_asteroids = ("saucer",), 3, 12.0, 170
    appear_at = 500.0

    def arrange(self, craft, start):
        self.home = None
        planet = Body("Roswell", np.zeros(2), 420, 5, math.inf, (110, 135, 95), belt=(700, 2400), air=0.1)
        self.bodies = [planet]
        self.hostile_wait = 5.0
        self.sent = 0
        self.settle(craft, planet)

    def settle(self, craft, planet):
        craft.pos, craft.vel = np.array([0.0, 1300.0]), np.array([planet.orbit_speed(1300), 0.0])
        self.herd = Herd(planet, [0.5, 2.6, 4.7], 24)

    def sends_rustler(self):
        """Every second one goes for the cows."""
        self.sent += 1
        return self.sent % 2 == 0 and bool(self.herd.animals)


class Farm(Invasion):
    """The same planet from the ground, where the cows are. No rocks: they rained down on the car."""
    most_asteroids = 0
    clear_height, appear_at, most_hostiles, hostile_every = -math.inf, 320.0, 2, 14.0

    def settle(self, craft, planet):
        low = (craft.r[:, 1] - np.where(craft.wheels, WHEEL, 0.5)).min()
        craft.pos = np.array([0.0, planet.radius - low])
        self.herd = Herd(planet, [math.pi / 2 + 0.1], 24)

    def sends_rustler(self):
        return bool(self.herd.animals)


class Range(World):
    """Empty space to try a ship in, with a few still rocks to aim at."""
    most_hostiles, map_zoom = 0, 0.6
    TARGETS = 6

    def arrange(self, craft, start):
        self.home = None
        self.bodies = [Body("Faraway", np.array([0.0, -60000.0]), 900, 1e-6, math.inf, (120, 110, 170))]
        self.hostile_wait = math.inf

    def populate(self):
        """Put out new targets once they are all gone or far behind."""
        if self.player is None or any(self.away(a.pos) < 600 for a in self.asteroids):
            return
        turn = random.uniform(0, 2 * math.pi)
        self.asteroids = []
        for k in range(self.TARGETS):
            a, r = turn + 2 * math.pi * k / self.TARGETS, random.uniform(90, 160)
            self.asteroids.append(Asteroid(self.player.pos + r * np.array([math.cos(a), math.sin(a)]), np.zeros(2), random.uniform(1.5, 5)))


class Deep(World):
    """Empty space, far from everything, with something enormous in it."""
    most_hostiles, map_zoom = 0, 0.6
    ROCKS, NEAR = 60, 650.0
    PREY, PREY_WAIT, appear_at = 1, 4.0, 380.0           # saucers that come after a tame whale, one at a time
    prey_wait = 3.0

    def arrange(self, craft, start):
        self.home = None
        self.bodies = [Body("Faraway", np.array([0.0, -30000.0]), 900, 3, math.inf, (120, 110, 170))]
        self.hostile_wait = math.inf
        self.whale = Whale(self, craft.pos + (-1000.0, 420.0), 0.0)

    def step(self):
        super().step()
        if self.whale and self.whale.tamed and not self.whale.dead and self.player and not self.player.landed:
            self.prey_wait -= DT
            if self.prey_wait <= 0 and len(hostiles.ships(self)) < self.PREY:
                self.prey_wait = self.PREY_WAIT
                hostiles.spawn(self, "saucer")

    def populate(self):
        """Drifting rocks to throw. The whale pushes itself off them."""
        if self.player is None:
            return
        self.asteroids = [a for a in self.asteroids if a.whale or self.away(a.pos) < 1.3 * self.NEAR]
        if len([a for a in self.asteroids if not a.whale]) < self.ROCKS:
            a, r = random.uniform(0, 2 * math.pi), self.NEAR * (random.uniform(0.15, 1.2) if self.time < 1 else 1.2)
            spot = self.player.pos + r * np.array([math.cos(a), math.sin(a)])
            if self.free(spot):
                self.asteroids.append(Asteroid(spot, np.random.uniform(-3, 3, 2), random.uniform(1.5, 5)))

    def free(self, spot):
        return math.hypot(*(spot - self.whale.body[0].pos)) > 150


class Desert(Deep):
    """The third level of the campaign: a desert planet, and a small moon with the hangar on it."""
    map_zoom, appear_at, ROCKS = 0.12, 500.0, 45

    def arrange(self, craft, start):
        self.home = None
        moon = Body("Oasis", np.zeros(2), 130, 2.5, 420, (105, 150, 110))
        self.bodies = [moon, Body("Sahra", np.array([1900.0, 700.0]), bug.RADIUS, bug.GRAVITY, 1300, (214, 170, 105)),
                       Body("Faraway", np.array([0.0, -60000.0]), 900, 1e-6, math.inf, (120, 110, 170))]
        self.hostile_wait = math.inf
        self.base = Pad(moon)
        self.base.place(craft)

    def free(self, spot):
        """Rocks drift in open space. Near a planet they would only fall down."""
        return all(math.hypot(*(spot - b.pos)) > b.radius + 150 for b in self.bodies) and (not self.whale or super().free(spot))

    def step(self):
        super().step()
        if self.bug:
            self.bug.update(self, DT)

    def bring_whale(self):
        """It comes from the side that has no planets."""
        here = self.player.pos if self.player else self.base.pos
        self.whale = Whale(self, here + (-900.0, 500.0), 0.0)
        self.events.append("Something enormous is coming")

    def bring_bug(self):
        """The whale swims off, and the ant lion wakes up."""
        if self.whale:
            self.asteroids = [a for a in self.asteroids if a.whale is not self.whale]
            self.hooks = []
            self.whale = None
            self.events.append("The whale has left for the deep")
        self.bug = bug.Bug(self.bodies[1])


class Frontier(World):
    """The second level of the campaign: Rust with the hangar, and next to it Anvil with an enemy base."""
    map_zoom, radar_range = 0.07, 2500.0

    def arrange(self, craft, start):
        self.home = None
        rust = Body("Rust", np.array([-5200.0, 0.0]), 450, 4, 2200, (190, 95, 60))
        anvil = Body("Anvil", np.zeros(2), 500, 4, math.inf, (140, 105, 95))
        self.bodies = [rust, anvil]
        self.hostile_wait = math.inf
        self.fort = Fort(self, anvil, math.pi / 2)
        self.base = Pad(rust)
        self.base.place(craft)


@dataclass(eq=False)
class Level:
    key: str
    name: str
    brief: str
    world: type = World
    gravity: float = 6.0             # on the ground there, or at Home
    grounded: bool = False           # whether ships have to lift off
    free: bool = True                # whether it can be flown without a mission


TEST = "test"                        # where the hangar's test flights take place

LEVELS = [
    Level(TEST, "Empty space", "Nothing pulls and nobody shoots. A quiet place to try out a ship, with a few rocks to aim at.", Range),
    Level("pad", "Home", "Lift off from the ground, with a whole solar system above you.", grounded=True),
    Level("orbit", "Home orbit", "The same solar system, starting in orbit. Good for ships too heavy to lift off."),
    Level("pocket", "Pocket planets", "Eight tiny planets around a small star. Hop from one to the next.", Pocket, gravity=4.0, grounded=True),
    Level("giant", "Colossus", "A huge, heavy planet with three times Home's gravity. Orbit takes seven times the speed.", Giant,
          gravity=18.0, grounded=True),
    Level("stars", "Two suns", "Two solar systems with a wide gulf between them. Bring a warp drive.", Voyage),
    Level("ring", "The ring", "Start in the middle of a planet's crowded ring. Bring guns, or steer well.", Ring),
    Level("hole", "Black hole", "It grows with every rock that falls in, and slows your clock when you get close."),
    Level("twins", "Twin black holes", "Two black holes circle each other. Both pull on you at once.", Twins),
    Level("fluid", "Fluid space", "Everything drags and makes waves, and the waves push back.", Fluid),
    Level("hyperbolic", "Hyperbolic space", "Straight lines drift apart, and there is far too much room.", Hyperbolic),
    Level("saucers", "Saucer invasion", "Flying saucers with tractor beams. They throw rocks, pull you in, and steal cows.", Invasion),
    Level("farm", "Roswell farm", "Cows, people and flying saucers that want them. A good place to drive.", Farm, gravity=5.0, grounded=True),
    Level("whale", "Space whale", "It is older than the stars here, and it is hungry.", Deep),
    Level("bug", "The dunes", "A desert planet full of sand pits. Do not land there.", Dunes),
    Level("kraken", "The hungry dark", "Something lives in this black hole, and its arms are longer than you think.", Lair),
    Level("fort", "Rust and Anvil", "Two planets side by side, and an enemy base on one of them.", Frontier, gravity=4.0, grounded=True, free=False),
    Level("desert", "The desert", "Sahra, a desert planet, and its small moon Oasis.", Desert, gravity=2.5, grounded=True, free=False),
]


def find(key):
    return next(level for level in LEVELS if level.key == key)


def make_world(parts, start):
    """`start` is the key of a level, or a Mission."""
    return find(getattr(start, "start", start)).world(parts, start)


def title(start):
    """What to call a choice from the level menu."""
    if isinstance(start, missions.Mission):
        return f"{missions.label(start)}: {start.name}"
    return find(start).name
