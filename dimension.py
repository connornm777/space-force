"""The archangel can leave this dimension: press T to slip away, and T again to come back somewhere else.

While it is away nothing can see, touch or pull at it, and it flies faster and straight through planets. It cannot
touch anything either. The world goes on without it."""
import math

import numpy as np

import droplet
from world import DT

KEY = "t"
BURST = 40


def slip(world):
    """Leave, or come back."""
    craft = world.player
    if craft is None or not craft.angel:
        return
    if world.curved:
        world.events.append("Space is too curved here to leave it")
        return
    craft.away = not craft.away
    world.course = None
    world.burst(craft.pos, craft.vel, BURST)
    world.noise("warp-go" if craft.away else "warp-end", craft.pos)
    if not craft.away:                         # as fast as it can fly here, at most
        still = world.still(craft.pos)
        rel = craft.vel - still
        craft.vel = still + rel * min(1.0, droplet.ANGEL.top_speed / max(math.hypot(*rel), 1e-6))


def step(world):
    """One step of the world. A ship that is away is taken out of it for that long."""
    craft = world.player
    if craft is None or not craft.away:
        world.step()
        return
    world.player = None
    world.crafts.remove(craft)
    try:
        world.step()
    finally:
        world.player = craft
        world.crafts.append(craft)
    droplet.fly(craft, world, DT)
    if world.rim and math.hypot(*craft.pos) > world.rim:       # this world is round in every dimension
        here = craft.pos
        craft.pos = world.across(here)
        if world.course:
            world.course.pos = world.course.pos + craft.pos - here
