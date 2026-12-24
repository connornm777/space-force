"""The warp drive (beta): a very fast jump in a straight line, for ships that can take it.

The pilot picks a destination and the drive warms up. Then the ship is carried there along the line
between the two. Nothing steers it on the way, and it hits whatever is on that line. The drive also
stretches the ship along the line and squeezes it from the sides, harder the faster it goes, so long
jumps are the dangerous ones. Afterwards the ship has the velocity it had before.
"""
import math

import numpy as np

WARM_UP, POWER = 5.0, 14.0           # seconds, and battery use per second meanwhile
TOP_SPEED, GAIN = 4000.0, 1600.0     # speed, and how quickly it is reached and lost again
SLOWEST = 120.0                      # speed at both ends of a jump
SHORTEST = 100.0                     # no jumps over less than this
JOLT, JOLT_TIME = 1.3, 0.3           # extra strain, and for how long, when a jump is broken off


def strain_at(speed):
    """How hard the drive pulls on the ship, as a share of the most it does."""
    return 0.15 + 0.85 * speed / TOP_SPEED


def fastest(distance):
    """The highest speed reached in a jump over this distance."""
    return min(TOP_SPEED, math.sqrt(GAIN * distance + SLOWEST ** 2))


def drive(craft):
    return craft and next((p for p in craft.parts if p.kind == "warp"), None)


class Warp:
    """One jump, from picking the destination until it is over."""

    def __init__(self, goal):
        self.goal, self.way = np.array(goal, float), np.zeros(2)
        self.phase = "warming"       # then "jump", and "jolt" if it is broken off
        self.charge, self.speed, self.jolt = 0.0, 0.0, 0.0

    @property
    def jumping(self):
        return self.phase == "jump"


def start(world, goal):
    craft = world.player
    if craft is None or world.warp:
        return
    problem = "The warp drive does not work in curved space" if world.curved else \
        "The warp drive needs a battery" if not craft.batteries else \
        "Too close for a warp jump" if math.hypot(*(goal - craft.pos)) < SHORTEST else None
    if problem:
        world.events.append(problem)
        world.noise("deny", craft.pos)
        return
    world.warp = Warp(goal)


def stop(world):
    """Switch the drive off. In the middle of a jump that jolts the ship."""
    warp = world.warp
    if warp is None or world.player is None:
        return
    if warp.jumping:
        warp.phase, warp.jolt = "jolt", JOLT_TIME
        world.noise("warp-out", world.player.pos)
        world.events.append("Jump broken off")
    elif warp.phase == "warming":
        end(world)
        world.events.append("Warp cancelled")


def end(world):
    world.warp = None
    if world.player:
        world.player.strain = None


def update(world, dt):
    """Everything but the moving, which carry does."""
    warp, craft = world.warp, world.player
    if warp is None:
        return
    if craft is None or drive(craft) is None:
        if craft:
            world.events.append("Warp drive lost")
        end(world)
        return
    gap = warp.goal - craft.pos
    left = math.hypot(*gap)
    if warp.phase == "warming":
        warp.way = gap / max(left, 1e-6)
        warp.charge += craft.draw_power(POWER * dt) * dt / WARM_UP
        craft.strain = warp.way, strain_at(0) * warp.charge
        if warp.charge >= 1:
            warp.phase, warp.speed = "jump", SLOWEST
            world.noise("warp-go", craft.pos)
    elif warp.jumping:
        warp.speed = min(TOP_SPEED, warp.speed + GAIN * dt, math.sqrt(2 * GAIN * left + SLOWEST ** 2))
        craft.strain = warp.way, strain_at(warp.speed)
    else:
        warp.jolt -= dt
        craft.strain = warp.way, JOLT * strain_at(warp.speed)
        if warp.jolt <= 0:
            end(world)


def carry(world, craft, before, vel, dt):
    """Move the ship along the line for one step, up to the first thing in the way."""
    from weapons import PART_RADIUS, closest
    warp = world.warp
    left = float((warp.goal - before) @ warp.way)
    path = warp.way * min(warp.speed * dt, max(left, 0.0))
    craft.vel, craft.spin, craft.landed = vel, 0.0, False
    spots = craft.world_parts() - craft.pos + before
    first, hit, parts = 1.0, None, ()
    for thing in [*world.bodies, *world.asteroids, *(c for c in world.crafts if c is not craft)]:
        rel = thing.pos - before
        near, t = closest(rel, path)
        if near > thing.radius + craft.radius:
            continue
        if thing in world.bodies:
            # the way in counts, not the point closest to the middle
            t = max(0.0, float(t - math.sqrt(max(0.0, thing.radius ** 2 - near ** 2)) / max(math.hypot(*path), 1e-6)))
            touched = range(len(craft.parts)) if near < thing.radius else ()
        elif hasattr(thing, "parts"):
            gaps = closest(thing.world_parts()[None] - spots[:, None], path)[0]
            touched = np.flatnonzero(gaps.min(1) < 2 * PART_RADIUS)
        else:
            touched = np.flatnonzero(closest(thing.pos - spots, path)[0] < thing.radius + PART_RADIUS)
        if len(touched) and t < first or len(touched) and hit is None:
            first, hit, parts = float(t), thing, touched
    craft.pos = before + path * first
    if hit is not None:
        crash(world, craft, hit, list(parts))
    elif left <= warp.speed * dt:
        end(world)
        world.noise("warp-out", craft.pos)
        world.events.append("Arrived")


def crash(world, craft, thing, parts):
    push = world.warp.way
    end(world)
    world.noise("boom", craft.pos)
    world.blasts.append([craft.pos.copy(), 0.0])
    if thing in world.bodies:
        world.events.append(f"Flew into {thing.name} at warp speed")
        if thing.hole:
            world.swallow(thing, craft, np.array(parts))
            return
    elif hasattr(thing, "parts"):
        world.events.append("Hit a ship at warp speed")
        spots = craft.world_parts()
        gaps = np.sqrt(((thing.world_parts()[:, None] - spots) ** 2).sum(-1)).min(1)
        world.break_up(thing, np.flatnonzero(gaps < craft.radius + 1), ())
    else:
        world.events.append("Hit an asteroid at warp speed")
        world.shatter(thing, push)
    world.break_up(craft, parts, ())
