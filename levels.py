"""All the levels: where a flight can take place. Missions use them too, see missions.py."""
import math
import random
from dataclasses import dataclass

import numpy as np

import bug
import missions
import sting
from base import Pad
from craft import perp
from fort import Fort
from herd import Herd
from kraken import Lair
from queen import Queen
from spiders import Swarm
from twins import Twins
from mining import Mine
from onfoot import Farmer, Raid
from whale import TAME_TIME, Whale
from world import DT, Asteroid, Body, World

class Roswell(World):
    """The third level of the campaign: a farm planet, and the flying saucers that want its cows and people.

    Rocks for the saucers to throw circle high up. There are none near the ground, where they would rain on the cars."""
    hostile_kinds, most_hostiles, hostile_every, most_asteroids = ("saucer",), 2, 14.0, 120
    clear_height, appear_at, map_zoom = -math.inf, 320.0, 0.25
    FARMS, HERD, SKY = (math.pi / 2 + 0.28, math.pi / 2 - 0.75, math.pi / 2 + 2.6), 24, 200.0

    def arrange(self, craft, start):
        self.home = None
        planet = Body("Roswell", np.zeros(2), 420, 5, 9000, (110, 135, 95), belt=(620, 2400), air=0.1)
        self.bodies = [planet, Body("Zeta", np.array([-17000.0, 15000.0]), 2000, 8, math.inf, (255, 190, 110), deadly=True)]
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


class Homestead(Roswell):
    """Roswell on foot. The farmer starts at the farm next to the hangar."""
    zoom, most_hostiles = 22.0, 0

    def arrange(self, craft, start):
        super().arrange(craft, start)
        planet = self.bodies[0]
        self.hostile_wait = math.inf
        self.raid = Raid(planet)
        self.player = Farmer(planet, self.FARMS[0] - 14 / planet.radius)
        self.crafts = [self.player]

    def populate(self):
        pass                         # no rocks: they would only rain on the farm

    def step(self):
        super().step()
        self.raid.update(self, DT)

    def hurt(self, craft, i, amount):
        if craft is not self.player:
            super().hurt(craft, i, amount)
            return
        part = craft.parts[i]
        part.damage += amount * 1500 / part.type.crush / part.tough
        craft.unhurt = 0.0
        if part.damage >= 1:
            self.burst(craft.pos, craft.vel, 14)
            self.noise("help", craft.pos)
            self.crafts.remove(craft)
            self.player = None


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
    """Empty space, far from everything, with something enormous in it, and what lives on that."""
    most_hostiles, map_zoom = 0, 0.6
    ROCKS, NEAR = 60, 650.0
    HUNTED = 4                       # spiders about once the whale is tame

    def arrange(self, craft, start):
        self.home = None
        self.bodies = [Body("Faraway", np.array([0.0, -30000.0]), 900, 3, math.inf, (120, 110, 170))]
        self.hostile_wait, self.swarm = math.inf, Swarm()
        self.meet_whale(craft.pos + (-1000.0, 420.0))

    def meet_whale(self, pos, tame=False):
        self.whale = Whale(self, pos, 0.0)
        if tame:
            self.whale.ridden = TAME_TIME
            return
        for k in (3, 6):
            self.swarm.infest(self, self.whale.body[k], random.uniform(0, 2 * math.pi))

    def step(self):
        super().step()
        if self.whale and not self.queen:
            self.swarm.most = self.HUNTED if self.whale.tamed and not self.whale.dead else 0
        if not self.sting or self.sting.over:
            self.swarm.update(self, DT)

    def populate(self):
        """Drifting rocks. The whale pushes itself off them, and spiders hop between them."""
        if self.player is None:
            return
        self.asteroids = [a for a in self.asteroids if a.whale or a.gold or self.away(a.pos) < 1.3 * self.NEAR]
        loose = [a for a in self.asteroids if not a.whale and not a.gold]
        if len(loose) < self.ROCKS:
            a, r = random.uniform(0, 2 * math.pi), self.NEAR * (random.uniform(0.15, 1.2) if self.time < 1 else 1.2)
            spot = self.player.pos + r * np.array([math.cos(a), math.sin(a)])
            if self.free(spot):
                self.asteroids.append(Asteroid(spot, self.drift(spot) + np.random.uniform(-3, 3, 2), random.uniform(1.5, 5)))
        elif len(loose) > self.ROCKS + 25:           # too many boulders have been thrown
            self.asteroids.remove(max(loose, key=lambda a: self.away(a.pos)))

    def drift(self, spot):
        return np.zeros(2)

    def free(self, spot):
        return not self.whale or math.hypot(*(spot - self.whale.body[0].pos)) > 150


class Hive(Deep):
    """The fourth level of the campaign: Sahra, a desert planet full of insects, and a small moon with the hangar on it."""
    map_zoom, ROCKS = 0.17, 45
    NEST = math.pi / 2               # where on Sahra the queen sits
    BINS = (math.pi / 2 + 0.55, math.pi / 2 - 0.55)     # on the moon, on both sides of the hangar
    PITS = (1.3, 1.9, 2.5)           # how far from there the holes of the ant lions are, on both sides

    def arrange(self, craft, start):
        self.home = None
        moon = Body("Oasis", np.zeros(2), 130, 2.5, 420, (105, 150, 110))
        sahra = Body("Sahra", np.array([1250.0, 450.0]), bug.RADIUS, bug.GRAVITY, 1000, (214, 170, 105))
        self.bodies = [moon, sahra, Body("Shams", np.array([15000.0, -14000.0]), 3200, 2, math.inf, (255, 105, 70), deadly=True)]      # an old red star
        self.hostile_wait, self.swarm = math.inf, Swarm()
        self.bugs = [bug.Bug(sahra, [self.NEST + side * a for a in self.PITS]) for side in (-1, 1)]
        self.swarm.place = sahra, 900.0
        self.base = Pad(moon)
        self.base.place(craft)
        self.swarm.most = 4
        self.mine = Mine(sahra, moon, self.BINS)

    def free(self, spot):
        return all(math.hypot(*(spot - b.pos)) > b.radius + 200 for b in self.bodies) and super().free(spot)

    def drift(self, spot):
        """Around a planet they are in orbit, or they would all fall down."""
        b = self.nearest_body(spot)
        rel = spot - b.pos
        r = math.hypot(*rel)
        return -perp(rel / r) * b.orbit_speed(r) if r < 5000 else np.zeros(2)

    def step(self):
        super().step()
        if self.sting is None and sting.begins(self):
            self.sting = sting.Sting(self)
        if self.sting and not self.sting.over:
            self.sting.update(self, DT)
        else:
            for b in self.bugs:
                b.update(self, DT)
        if self.whale and self.whale.drift is not None and self.whale.dead and all(self.queen.gap(b.pos) > 700 for b in self.whale.body):
            self.asteroids = [a for a in self.asteroids if a.whale is not self.whale]       # gone into the dark
            self.whale = None
        self.mine.update(self, DT)
        if self.queen:
            self.queen.update(self, DT)

    def bring_whale(self):
        """It comes from the side that has no planets, with spiders on its back."""
        self.swarm.place = None
        self.meet_whale((self.player.pos if self.player else self.base.pos) + (-900.0, 500.0))
        self.events.append("Something enormous is coming")

    def bring_queen(self):
        """She comes out. The tame whale is there to help, or another one if that is dead or was never met."""
        for s in self.swarm.parasites:
            self.swarm.remove(self, s)
        if self.whale and not self.whale.tamed or self.whale and self.whale.dead:
            self.asteroids = [a for a in self.asteroids if a.whale is not self.whale]
            self.hooks = [h for h in self.hooks if h.catch not in self.whale.body]
            self.whale = None
        if self.whale is None:
            self.meet_whale((self.player.pos if self.player else self.base.pos) + (-500.0, 400.0), tame=True)
        self.events.append("The whale is with you. Harpoon it, ride it, and steer it at her")
        self.swarm.most, self.swarm.place = 0, None
        self.queen = Queen(self, self.bodies[1], self.NEST)


class Frontier(World):
    """The second level of the campaign: the same planets as in the first, with an enemy base on Anvil."""
    map_zoom, radar_range = 0.07, 2500.0

    def arrange(self, craft, start):
        super().arrange(craft, "pad")
        self.hostile_wait = math.inf
        self.fort = Fort(self, next(b for b in self.bodies if b.name == "Anvil"), math.pi / 2)
        self.base = self.pads[1]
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
    Level("kraken", "The hungry dark", "Something lives in this black hole, and its arms are longer than you think.", Lair),
    Level("homestead", "Roswell on foot", "A farm on Roswell, a shotgun, and visitors.", Homestead, grounded=True, free=False),
    Level("fort", "Rust and Anvil", "Two planets side by side, and an enemy base on one of them.", Frontier, gravity=4.0, grounded=True, free=False),
    Level("hive", "The hive", "Sahra, a desert planet full of insects, and its small moon Oasis.", Hive, gravity=2.5, grounded=True),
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
