"""The warp drive (beta): folds space so that a ship here comes out there, passing nothing in between.

The pilot picks a destination and the drive warms up. Then a circle opens around the destination. It
wanders and closes, and the pilot has to click as near to its middle as possible before it is gone.
The further out the click, the harder the jump pulls at the ship, however long the jump is. Outside
the circle nothing happens. Afterwards the ship has the velocity it had before.
"""
import math

import numpy as np

WARM_UP, POWER = 2.0, 35.0           # seconds, and battery use per second meanwhile
AIM_TIME = 5.0                       # how long the circle stays open
CLOSED = 0.35                        # its size at the end, as a share of its first size
JUMP_TIME = 1.4                      # the ship changes place halfway through
SHORTEST = 100.0                     # no jumps over less than this
CLEAR = 5.0                          # room needed between the destination and the ground
EASIEST, MISS_STRAIN = 0.05, 2.2     # strain of a perfect click, and what is added at the rim of the full circle


def strain_at(miss):
    """How hard the jump pulls on the ship. miss: distance from the middle, 1 at the rim of the full circle."""
    return EASIEST + MISS_STRAIN * miss ** 2


def safe_miss(load):
    """How far out a click may be before a weld snaps, if strain 1 loads the worst weld this much."""
    return math.sqrt(max(0.0, 0.95 / max(load, 1e-6) - EASIEST) / MISS_STRAIN)


def drive(craft):
    return craft and next((p for p in craft.parts if p.kind == "warp"), None)


class Warp:
    """One jump, from picking the destination until it is over."""

    def __init__(self, origin, goal):
        self.origin, self.goal = np.array(origin, float), np.array(goal, float)
        self.phase = "warming"       # then "aim" while the circle is open, and "jump"
        self.charge, self.age, self.miss = 0.0, 0.0, 0.0      # age: seconds in this phase
        self.hopped = False          # the ship is at the other end

    @property
    def jumping(self):
        return self.phase == "jump"

    def size(self):
        """The circle's radius now, as a share of its first one."""
        return 1 - (1 - CLOSED) * min(1.0, self.age / AIM_TIME) if self.phase == "aim" else 1.0

    def drift(self):
        """Where the circle's middle is, from the destination, in first radii. It speeds up."""
        if self.phase != "aim":
            return np.zeros(2)
        t = self.age * (1 + 0.12 * self.age)
        return min(1.0, self.age) * np.array([0.75 * math.sin(1.7 * t), 0.75 * math.sin(2.3 * t + 0.8 * min(1.0, self.age))])

    def bending(self):
        """How strongly space is bent around both ends, from 0 to 1."""
        if self.phase == "warming":
            return 0.35 * self.charge
        if self.phase == "aim":
            return 0.35 + 0.15 * self.age / AIM_TIME + 0.03 * math.sin(9 * self.age)
        t = self.age / JUMP_TIME
        return 0.5 + 0.5 * (2 * t) ** 2 if t < 0.5 else max(0.0, 2 - 2 * t) ** 1.5


def start(world, goal):
    craft = world.player
    if craft is None or world.warp:
        return
    inside = next((b for b in world.bodies if math.hypot(*(goal - b.pos)) < b.radius + craft.radius + CLEAR), None)
    problem = "The warp drive does not work in curved space" if world.curved else \
        "The warp drive needs a battery" if not craft.batteries else \
        "Too close for a warp jump" if math.hypot(*(goal - craft.pos)) < SHORTEST else \
        f"You cannot warp into {inside.name}" if inside else None
    if problem:
        world.events.append(problem)
        world.noise("deny", craft.pos)
        return
    world.warp = Warp(craft.pos, goal)


def click(world, spot):
    """A click while the circle is open. spot: where, from the destination, in first radii of the circle."""
    warp = world.warp
    if warp is None or warp.phase != "aim":
        return
    miss = math.hypot(*(spot - warp.drift()))
    if miss > warp.size():
        fail(world, "Missed the circle, no jump")
        return
    warp.phase, warp.age, warp.miss = "jump", 0.0, miss
    world.noise("warp-go", world.player.pos)


def fail(world, why):
    end(world)
    world.events.append(why)
    world.noise("deny", world.player.pos)


def stop(world):
    """Call it off. Once the jump itself has begun it is too late for that."""
    if world.warp and world.player and not world.warp.jumping:
        end(world)
        world.events.append("Warp cancelled")


def end(world):
    world.warp = None
    if world.player:
        world.player.strain = None


def update(world, dt):
    warp, craft = world.warp, world.player
    if warp is None:
        return
    if craft is None:
        end(world)
        return
    if not warp.jumping and drive(craft) is None:      # a jump that has begun carries on without it
        fail(world, "Warp drive lost")
        return
    warp.age += dt
    if not warp.hopped:
        warp.origin = craft.pos
    way = warp.goal - warp.origin
    way = way / max(math.hypot(*way), 1e-6)
    if warp.phase == "warming":
        warp.charge += craft.draw_power(POWER * dt) * dt / WARM_UP
        if warp.charge >= 1:
            warp.phase, warp.age = "aim", 0.0
            world.noise("ping", craft.pos)
    elif warp.phase == "aim":
        if warp.age >= AIM_TIME:
            fail(world, "Too late, the circle closed")
    else:
        craft.strain = way, strain_at(warp.miss) * math.sin(math.pi * min(1.0, warp.age / JUMP_TIME))
        if not warp.hopped and warp.age >= JUMP_TIME / 2:
            hop(world, craft)
        if warp.age >= JUMP_TIME:
            end(world)
            world.events.append(f"Arrived, {warp.miss * 100:.0f}% off centre")


def hop(world, craft):
    """The ship changes place. Loose things already there are pushed aside."""
    warp = world.warp
    warp.hopped, craft.pos, craft.landed = True, warp.goal.copy(), False
    for thing in [*world.asteroids, *(c for c in world.crafts if c is not craft)]:
        rel = thing.pos - craft.pos
        gap, room = math.hypot(*rel), thing.radius + craft.radius + 1
        if gap < room:
            thing.pos = craft.pos + (rel / gap if gap > 1e-6 else np.array([1.0, 0.0])) * room
    world.noise("warp-out", craft.pos)
