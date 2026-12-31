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
from fort import Fort
from herd import Herd
from kraken import Lair
from twins import Twins
from whale import Whale
from world import ASTEROID_RANGE, DT, Asteroid, Body, World

class Roswell(World):
    """The third level of the campaign: a farm planet, and the flying saucers that want its cows and people.

    Rocks for the saucers to throw circle high up. There are none near the ground, where they would rain on the cars."""
    hostile_kinds, most_hostiles, hostile_every, most_asteroids = ("saucer",), 2, 14.0, 120
    clear_height, appear_at, map_zoom = -math.inf, 320.0, 0.25
    FARMS, HERD, SKY = (math.pi / 2 + 0.28, math.pi / 2 - 0.75, math.pi / 2 + 2.6), 24, 200.0

    def arrange(self, craft, start):
        self.home = None
        planet = Body("Roswell", np.zeros(2), 420, 5, math.inf, (110, 135, 95), belt=(620, 2400), air=0.1)
        self.bodies = [planet]
        self.hostile_wait, self.sent = 5.0, 0
        self.herd = Herd(planet, self.FARMS, self.HERD)
        self.base = Pad(planet)
        self.base.place(craft)

    def sends_rustler(self):
        """In the first mission all of them go for the cows, later every second one."""
        self.sent += 1
        return bool(self.herd.animals) and (self.sent % 2 == 0 or bool(self.mission) and self.mission.mission.key == "farm")

    def populate(self):
        crew = [a for a in self.asteroids if a.whale]
        self.asteroids = [a for a in self.asteroids if not a.whale]
        if self.player and self.altitude(self.player.pos, self.bodies[0]) > self.SKY:
            super().populate()
        self.asteroids += crew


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
    Level("hole", "Black hole", "It grows with every rock that falls in, and slows your clock when you get close."),
    Level("twins", "Twin black holes", "Two black holes circle each other. Both pull on you at once.", Twins),
    Level("roswell", "Roswell farm", "Cows, people and flying saucers that want them. A good place to drive.", Roswell, gravity=5.0, grounded=True),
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
