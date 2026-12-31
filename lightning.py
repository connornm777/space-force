"""Lightning: what the archangel smites things with. Hold the right mouse button while flying it.

A bolt leaps from its burning eye to the mouse, strikes everything around that point, and jumps on to what is near."""
import math
import random

import numpy as np

import rail

RANGE = 450.0
RADIUS = 9.0                        # around the point that is struck
JUMP, JUMPS = 90.0, 3               # how far it leaps on, and how often
POWER = 500.0                       # what big creatures feel of one strike
ROCK_POWER = 6000.0                 # what an asteroid does
WAIT = 0.45                         # seconds between strikes
LASTS = 0.35                        # seconds that a bolt stays in sight


class Bolt:
    """What is seen of it: a jagged line with branches."""

    def __init__(self, start, end, width=1.0):
        self.age, self.width = 0.0, width
        self.lines = [jagged(start, end)]
        for _ in range(4 if width >= 1 else 1):
            at = random.choice(self.lines[0][1:-1])
            way = (end - start) * random.uniform(0.12, 0.3)
            turn = random.choice((-1, 1)) * random.uniform(0.4, 0.9)
            c, s = math.cos(turn), math.sin(turn)
            self.lines.append(jagged(at, at + np.array([c * way[0] - s * way[1], s * way[0] + c * way[1]]), 6))


def jagged(start, end, steps=14):
    side = np.array([start[1] - end[1], end[0] - start[0]])
    return [start + (end - start) * k / steps + side * (random.uniform(-0.06, 0.06) if 0 < k < steps else 0) for k in range(steps + 1)]


def ground(world, start, end):
    """Where on the way to `end` it hits a planet, or `end` itself."""
    way = end - start
    length = max(math.hypot(*way), 1e-9)
    best = 1.0
    for b in world.bodies:
        rel = b.pos - start
        along = float(rel @ way) / length
        off2 = float(rel @ rel) - along ** 2
        if off2 < b.radius ** 2:
            t = (along - math.sqrt(b.radius ** 2 - off2)) / length
            if 0 < t < best:
                best = t
    return start + way * best


def touching(thing, point, reach):
    """How far a thing is from the point, if it is within reach of it."""
    far = np.hypot(*(thing.world_parts() - point).T).min() if hasattr(thing, "parts") else max(0.0, math.hypot(*(thing.pos - point)) - thing.radius)
    return far if far < reach else None


def near(world, craft, point, reach):
    """Everything it can strike within reach of a point, nearest first."""
    found = [(touching(t, point, reach), k, t) for k, t in enumerate([*world.crafts, *world.asteroids]) if t is not craft]
    return [t for far, _, t in sorted((f for f in found if f[0] is not None), key=lambda f: f[:2])]


def strike(world, thing, point):
    """Hurt one thing that is hit at this point."""
    push = thing.vel + (0.0, -1.0)
    if hasattr(thing, "parts"):
        hit = np.flatnonzero(np.hypot(*(thing.world_parts() - point).T) < RADIUS * world.scale(point))
        if len(hit):
            world.break_up(thing, hit, ())
    elif thing.whale:
        world.wear_down(thing, POWER, push)
    elif thing in world.asteroids:
        rail.pulverise(world, thing, ROCK_POWER, push)


def smite(world, craft, point):
    """One strike at the point, or as far towards it as it reaches, if it has been long enough since the last."""
    if world.smite_wait > 0:
        return
    world.smite_wait = WAIT
    scale = world.scale(craft.pos)
    way = point - craft.pos
    end = craft.pos + way * min(1.0, RANGE * scale / max(math.hypot(*way), 1e-9))
    end = ground(world, craft.pos, end)
    world.bolts.append(Bolt(craft.pos.copy(), end))
    world.noise("thunder", end)
    world.burst(end, np.zeros(2), 20)
    reach = RADIUS * world.scale(end)
    for m in world.missiles:
        if math.hypot(*(m.pos - end)) < reach:
            m.health = 0.0
    # a creature made of many pieces feels each strike once
    struck, beasts = [], set()
    for thing in near(world, craft, end, reach):
        beast = getattr(thing, "whale", None)
        if beast and beast in beasts:
            continue
        beasts.add(beast)
        struck.append((thing, end))
    here = end
    for _ in range(JUMPS if struck else 0):
        known = [t for t, _ in struck]
        thing = next((t for t in near(world, craft, here, JUMP * world.scale(here)) if not any(t is k for k in known)
                      and not (getattr(t, "whale", None) in beasts - {None})), None)
        if thing is None:
            break
        spots = thing.world_parts() if hasattr(thing, "parts") else thing.pos[None]
        there = spots[np.hypot(*(spots - here).T).argmin()].copy()
        world.bolts.append(Bolt(here, there, 0.6))
        struck.append((thing, there))
        beasts.add(getattr(thing, "whale", None))
        here = there
    for thing, at in struck:
        strike(world, thing, at)


def fade(world, dt):
    world.smite_wait = max(0.0, world.smite_wait - dt)
    for b in world.bolts:
        b.age += dt
    world.bolts = [b for b in world.bolts if b.age < LASTS]
