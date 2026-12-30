"""The droplet: a hidden ship. Name a ship "droplet" in the hangar to fly it.

It is a single mirror-smooth drop that nothing can harm. It needs no fuel, turns on the spot, and its course follows
its push almost at once instead of drifting on. It has no weapons, because it goes straight through whatever it hits.
"""
import math

import numpy as np

NAME = "droplet"
ACCELERATION, TOP_SPEED = 600.0, 900.0
TURN_RATE = 9.0                    # radians per second
WIDTH = 0.9                        # how far to either side it cuts through things
PIERCE = 10.0                      # speed it needs for that
GAP = 0.8                          # height of its middle when it stands on the ground


def fly(craft, world, dt):
    """Moves it on by dt, in place of Craft.step."""
    pilot = craft.command
    craft.age += dt
    craft.impact[:] = 0
    craft.stress[:] = 0
    craft.spin = (craft.turn or 0.0) * TURN_RATE
    craft.angle += craft.spin * dt
    still, scale = world.still(craft.pos), craft.scale
    vel = craft.vel + world.gravity(craft.pos[None])[0] * dt
    push = np.array(craft.push if craft.push is not None else (0.0, 0.0), float) / craft.mass
    strength = math.hypot(*push)
    pilot.firing = min(1.0, strength / ACCELERATION)
    if strength > 1e-6:
        way = craft.rotation() @ push / strength
        gain = min(strength, ACCELERATION) * dt * scale
        rel = vel - still
        along = float(rel @ way)
        if strength > 0.9 * ACCELERATION:          # flown by hand: lose the speed in every other direction
            aside = rel - along * way
            rel = rel - aside * min(1.0, 2 * gain / max(math.hypot(*aside), 1e-6))
        if along < TOP_SPEED * scale:
            rel = rel + way * min(gain, TOP_SPEED * scale - along)
        vel = still + rel
    craft.vel, craft.pos = vel, craft.pos + vel * dt
    # any ground stops it, even a star or an event horizon
    craft.landed = False
    body = world.nearest_body(craft.pos)
    rel = craft.pos - body.pos
    dist, reach = math.hypot(*rel), body.radius + GAP * scale
    if dist < reach:
        out = rel / max(dist, 1e-6)
        craft.pos = body.pos + out * reach
        craft.vel = craft.vel - out * min(0.0, float(craft.vel @ out))
        craft.landed = True
        if strength < 1e-6:
            craft.vel = craft.vel * 0.9
    return np.zeros(0, int), np.zeros(0, int)


def pierce(world, craft, dt):
    """Destroy whatever lies on the way it came in this step."""
    path = craft.vel * dt
    start, length = craft.pos - path, max(float(path @ path), 1e-9)
    width = WIDTH * craft.scale
    def off(points):
        """How far these points are from the way it came."""
        rel = points - start
        t = np.clip((rel @ path) / length, 0, 1)
        return np.sqrt(((rel - t[..., None] * path) ** 2).sum(-1))
    def fast(thing):
        return math.hypot(*(craft.vel - thing.vel)) > PIERCE * craft.scale
    for a in list(world.asteroids):
        if off(a.pos) < a.radius + width and fast(a):
            world.shatter(a, craft.vel)
    for c in list(world.crafts):
        if c is craft or off(c.pos) > c.radius + width or not fast(c):
            continue
        cut = np.flatnonzero(off(c.world_parts()) < 0.6 * c.scale + width)
        if len(cut):
            world.break_up(c, cut, ())
