"""All the levels: where a flight can take place. Missions use them too, see missions.py."""
import math
import random
from dataclasses import dataclass

import numpy as np

import missions
from craft import cross, perp
from fluid import Fluid
from fort import Fort
from hyperbolic import Hyperbolic
from twins import Twins
from world import ASTEROID_RANGE, Asteroid, Body, World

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


class Stronghold(World):
    """A bare planet with an enemy base on it. Radar sees far enough to show the guns before they fire."""
    map_zoom, radar_range = 0.15, 2500.0

    def arrange(self, craft, start):
        self.home = None
        planet = Body("Anvil", np.zeros(2), 500, 4, math.inf, (140, 105, 95))
        self.bodies = [planet]
        self.fort = Fort(self, planet, math.pi / 2)
        out = np.array([math.cos(0.65), math.sin(0.65)])
        craft.pos, craft.vel = out * 2350, perp(out) * planet.orbit_speed(2350)


@dataclass(eq=False)
class Level:
    key: str
    name: str
    brief: str
    world: type = World
    gravity: float = 6.0             # on the ground there, or at Home
    grounded: bool = False           # whether ships have to lift off
    free: bool = True                # whether it can be flown without a mission


LEVELS = [
    Level("pad", "Home", "Lift off from the ground, with a whole solar system above you.", grounded=True),
    Level("orbit", "Home orbit", "The same solar system, starting in orbit. Good for ships too heavy to lift off."),
    Level("pocket", "Pocket planets", "Eight tiny planets around a small star. Hop from one to the next.", Pocket, gravity=4.0, grounded=True),
    Level("giant", "Colossus", "A huge, heavy planet with three times Home's gravity. Orbit takes seven times the speed.", Giant,
          gravity=18.0, grounded=True),
    Level("ring", "The ring", "Start in the middle of a planet's crowded ring. Bring guns, or steer well.", Ring),
    Level("hole", "Black hole", "It grows with every rock that falls in, and slows your clock when you get close."),
    Level("twins", "Twin black holes", "Two black holes circle each other. Both pull on you at once.", Twins),
    Level("fluid", "Fluid space", "Everything drags and makes waves, and the waves push back.", Fluid),
    Level("hyperbolic", "Hyperbolic space", "Straight lines drift apart, and there is far too much room.", Hyperbolic),
    Level("fort", "Anvil", "A planet with an enemy base, guarded by rail guns.", Stronghold, free=False),
]


def find(key):
    return next(level for level in LEVELS if level.key == key)


def make_world(parts, start):
    """`start` is the key of a level, or a Mission."""
    return find(getattr(start, "start", start)).world(parts, start)


def title(start):
    """What to call a choice from the level menu."""
    if isinstance(start, missions.Mission):
        return f"Mission {missions.number(start)}: {start.name}"
    return find(start).name
