"""The warp drive (beta): a bubble of bent space that carries the ship wherever the pilot clicks, for a few seconds.

In the bubble the ship moves like the droplet: it races through the point that was clicked, then brakes. Engines, weapons
and gravity do nothing in there. It protects nobody: whatever the bubble touches destroys the ship, and
is not harmed itself. When it bursts, the ship has the speed it had before.
"""
import math

import numpy as np

import droplet
import harpoon
import rail

COST = 150.0                       # battery charge to blow the bubble
LASTS = 4.0                        # seconds
ACCELERATION, TOP_SPEED = 450.0, 700.0
GAP = 1.0                          # room between the ship and the edge of the bubble
LOOK = 1.5                         # seconds ahead that it warns of things in the way


def drive(craft):
    return craft and next((p for p in craft.parts if p.kind == "warpdrive"), None)


def problem(world):
    """Why the drive cannot be started now, or None."""
    craft = world.player
    if world.curved:
        return "The warp drive does not work in curved space"
    if craft.landed:
        return "Take off before you warp"
    if not craft.batteries:
        return "The warp drive needs a battery"
    if craft.charge() < COST:
        return f"The warp drive needs {COST:.0f} battery charge, you have {craft.charge():.0f}"
    touching = next((name for name, seconds in look(world, craft) if seconds == 0), None)
    if touching:
        return f"Too close to {touching} to warp"


def switch(world):
    """The drive's key went down: blow the bubble, or burst it early."""
    craft = world.player
    if world.warp:
        world.warp.end(world)
        return
    why = problem(world)
    if why:
        world.events.append(why)
        world.noise("deny", craft.pos)
        return
    craft.draw_power(COST)
    harpoon.release(world)
    world.tractor = None
    rail.disarm(craft)
    world.warp, world.course, world.targeting = Warp(craft), None, None
    for p in craft.parts:
        p.firing = 0.0
        p.on = False
    world.noise("warp-go", craft.pos)


class Warp:
    def __init__(self, craft):
        self.left = LASTS
        self.before = craft.vel.copy()
        self.danger = None         # (name, seconds from now) of what it is about to hit

    def strength(self):
        """How strongly space is bent, from 0 to 1."""
        return min(1.0, (LASTS - self.left) / 0.3, max(0.0, self.left) / 0.3)

    def end(self, world):
        world.warp = world.course = None
        world.player.vel = self.before
        world.noise("warp-end", world.player.pos)

    def move(self, world, craft, dt):
        """Moves the player's ship on by dt, in place of Craft.step."""
        self.left -= dt
        if self.left <= 0 or not drive(craft):
            self.end(world)
            return
        craft.age += dt
        craft.spin, craft.landed = 0.0, False
        craft.impact[:] = craft.stress[:] = 0
        if world.course:
            craft.vel = droplet.steer(craft, world, world.course, dt, ACCELERATION, TOP_SPEED)
        self.danger = min(look(world, craft), key=lambda hit: hit[1], default=None)
        craft.pos = craft.pos + craft.vel * dt
        if self.danger and self.danger[1] <= dt:
            world.warp = world.course = None
            world.events.append(f"Hit {self.danger[0]} at warp speed")
            world.break_up(craft, range(len(craft.parts)), ())


def obstacles(world):
    """Everything the bubble can run into, as (thing, its name, its velocity, its radius)."""
    still = np.zeros(2)
    yield from ((b, b.name, still, b.radius) for b in world.bodies)
    yield from ((a, "an asteroid", a.vel, a.radius) for a in world.asteroids)
    yield from ((c, "a ship" if c.command else "wreckage", c.vel, c.radius) for c in world.crafts if c is not world.player)
    yield from ((m, "a missile", m.vel, 0.5) for m in world.missiles)
    yield from ((s, "a slug", s.vel, s.radius) for s in world.slugs)


def look(world, craft):
    """What is in the way if the ship keeps going like this: [(name, seconds until the bubble touches it)]."""
    things = list(obstacles(world))
    rel = np.array([t[0].pos for t in things]) - craft.pos
    path = np.array([t[2] for t in things]) - craft.vel
    reach = np.array([t[3] for t in things]) + craft.radius + GAP
    # the times when the distance equals the reach solve a quadratic
    a, b, c = (path ** 2).sum(1), (rel * path).sum(1), (rel ** 2).sum(1) - reach ** 2
    inside = b ** 2 - a * c
    when = np.where(c <= 0, 0.0, (-b - np.sqrt(np.maximum(inside, 0))) / np.maximum(a, 1e-9))
    hits = (c <= 0) | (inside > 0) & (b < 0) & (when < LOOK)
    return [(t[1], float(s)) for t, s, hit in zip(things, when, hits) if hit]
