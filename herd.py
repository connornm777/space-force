"""Cows and people on the ground of a planet, and what flying saucers do with them.

They wander about, and run when a saucer comes low. A saucer's beam lifts them on board (see saucers.py).
Shoot the saucer down and everybody it carries floats back to the ground."""
import math
import random

import numpy as np

WALK, RUN, FRIGHT = 1.2, 5.0, 70.0   # speeds, and how close a low saucer has to be to scare them
LIFT, FALL, G = 9.0, 7.0, 6.0        # speed in the beam, and fastest fall: they land softly
SLIDE = 25.0                         # speed along the ground towards the beam
SPREAD = 200.0                       # they live this far to either side of the barn


class Animal:
    """A cow or a person."""

    def __init__(self, planet, angle, kind):
        self.planet, self.kind = planet, kind
        self.angle, self.height = angle, 0.0      # place around the planet, and height above the ground
        self.way, self.think = random.choice((-1, 0, 1)), random.uniform(0, 4)
        self.speed, self.facing = 0.0, 1          # along the ground, counterclockwise, and the way it looks
        self.fall = 0.0
        self.saucer = None                        # command module of the saucer that has it
        self.aboard = False
        self.radius = 1.1

    @property
    def up(self):
        return np.array([math.cos(self.angle), math.sin(self.angle)])

    @property
    def pos(self):
        return self.planet.pos + (self.planet.radius + self.height + 0.8) * self.up

    @property
    def lifted(self):
        return self.saucer is not None and not self.aboard


class Herd:
    def __init__(self, planet, places, count):
        """`places` are the angles of the barns that they live around."""
        self.planet, self.barns = planet, places
        self.animals = [Animal(planet, places[i % len(places)] + random.uniform(0.01, SPREAD / planet.radius) * random.choice((-1, 1)),
                               "person" if i % 4 == 3 else "cow") for i in range(count)]
        self.size, self.gone = count, 0           # gone: carried off for good

    @property
    def taken(self):
        return self.gone + sum(a.aboard for a in self.animals)

    def carried(self, saucer):
        return [a for a in self.animals if a.saucer is saucer]

    def nearest(self, pos):
        """The one easiest to grab from here that no saucer has."""
        rel = pos - self.planet.pos
        here = math.atan2(rel[1], rel[0])
        return min((a for a in self.animals if a.saucer is None and a.height < 1), default=None, key=lambda a: abs(turn(a.angle - here)))

    def carry_off(self, saucer):
        """This saucer got away."""
        lost = self.carried(saucer)
        self.animals = [a for a in self.animals if a not in lost]
        self.gone += len(lost)

    def update(self, world, dt):
        ships = {c.command: c for c in world.crafts if c.command and c.command.saucer}
        low = [c for c in ships.values() if world.altitude(c.pos, self.planet) < FRIGHT]
        for a in self.animals:
            if a.saucer is not None:
                if a.saucer not in ships:
                    if a.aboard:
                        world.events.append(f"A {a.kind} got away")
                    a.saucer, a.aboard, a.fall = None, False, 0.0
                else:
                    self.follow(world, a, ships[a.saucer], dt)
                    continue
            if a.height > 0:
                a.fall = min(FALL, a.fall + G * dt)
                a.height = max(0.0, a.height - a.fall * dt)
                continue
            a.think -= dt
            scare = min((c for c in low if math.hypot(*(c.pos - a.pos)) < FRIGHT), default=None,
                        key=lambda c: math.hypot(*(c.pos - a.pos)))
            if a.think <= 0:
                a.way, a.think = random.choice((-1, 0, 0, 1)), random.uniform(1.5, 5)
                if scare is not None:
                    rel = scare.pos - self.planet.pos
                    a.way, a.think = -1 if turn(math.atan2(rel[1], rel[0]) - a.angle) > 0 else 1, 1.0
            pace = (RUN if a.kind == "person" else 0.6 * RUN) if scare is not None else WALK
            a.speed += (a.way * pace - a.speed) * min(1.0, 5 * dt)
            a.facing = a.way or a.facing
            a.angle += a.speed * dt / self.planet.radius

    def follow(self, world, a, ship, dt):
        """Up the beam, or along inside the saucer."""
        rel = ship.pos - self.planet.pos
        height = math.hypot(*rel) - self.planet.radius - 0.8
        side = turn(math.atan2(rel[1], rel[0]) - a.angle)
        if a.aboard:
            a.angle, a.height = a.angle + side, max(0.0, height)
            return
        a.angle += np.clip(side * min(1.0, 3 * dt), -SLIDE * dt / self.planet.radius, SLIDE * dt / self.planet.radius)
        a.height += min(LIFT * dt, max(0.0, height - a.height))
        if height - a.height < 2.5:
            a.aboard = True
            world.noise("beamed-up", a.pos)
            world.events.append(f"A saucer took a {a.kind}! {self.taken} of {self.size} gone")


def turn(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi
