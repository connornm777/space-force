"""The harpoon: a hook on a chain, for catching asteroids, ships and the ground.

A click shoots the hook at the mouse. Once it has caught something, holding the button winds the chain in,
and the right mouse button lets go. A chain can only pull. It pulls on the ship as hard as on the catch, so a
heavy rock swings the ship around just as much, and hard pulls strain the welds. Winding in something that
circles the ship makes it circle faster, which is the way to fling it. Hooked to a planet, the ship swings around
the hook, or winds itself down to the ground.
"""
import math

import numpy as np

from craft import cross
from weapons import PART_RADIUS, closest

HOOK_SPEED, KICK = 240.0, 3.0        # how fast it is shot, and the recoil impulse
LENGTH, SNAP = 250.0, 300.0          # longest chain, and the stretch at which one breaks
REEL = 22.0                          # chain wound in per second
TENSION = 900.0                      # hardest pull; beyond it more chain runs out
ROOM, BRAKE = 2.0, 1.2               # least gap to the catch, and how gently it is brought to that
TOUCHDOWN = 2.0                      # speed at which the winch lets the ship down onto a planet
RELOAD = 0.6


class Hook:
    def __init__(self, part, pos, vel):
        self.part, self.pos, self.vel = part, pos, vel
        self.size = 16.0             # for the drag of a fluid
        self.catch, self.spot = None, None       # an asteroid, or a part of a ship as `spot`
        self.ground = None           # or a planet, with where it sticks as seen from the middle
        self.length = LENGTH
        self.taut = 0.0              # how hard the chain pulls, up to 1

    @property
    def holding(self):
        return self.catch is not None or self.spot is not None or self.ground is not None


def update(world, dt):
    craft = world.player
    for hook in list(world.hooks):
        if craft is None or hook.part not in craft.parts:
            world.hooks.remove(hook)
    if craft is None:
        return
    for i, p in enumerate(craft.parts):
        if p.kind != "harpoon":
            continue
        hook = next((h for h in world.hooks if h.part is p), None)
        if p.on and not p.warned and craft.aim is not None:
            p.warned = True                        # once for each press
            if hook is None and p.cooldown <= 0:
                shoot(world, craft, i)
        elif not p.on:
            p.warned = False
    for hook in list(world.hooks):
        if hook.holding:
            pull(world, craft, hook, dt)
        else:
            fly(world, craft, hook, dt)


def shoot(world, craft, i):
    if world.curved:
        world.events.append("The harpoon does not work in curved space")
        world.noise("deny", craft.pos)
        return
    here = craft.world_parts()[i]
    aim = craft.aim - here
    aim = aim / max(math.hypot(*aim), 1e-6)
    world.hooks.append(Hook(craft.parts[i], here + aim * 0.6, craft.velocity_at(here) + aim * HOOK_SPEED))
    craft.hit(i, -aim * KICK)
    world.noise("harpoon", here)


def drop(world, hook):
    """The hook is gone, and a new one is ready soon."""
    world.hooks.remove(hook)
    hook.part.cooldown = RELOAD


def release(world):
    """The pilot lets go of everything on a chain."""
    for hook in [h for h in world.hooks if h.holding]:
        drop(world, hook)
        world.noise("separate", hook.pos)


def mount(craft, hook):
    i = craft.parts.index(hook.part)
    return i, craft.world_parts()[i]


def fly(world, craft, hook, dt):
    _, here = mount(craft, hook)
    if math.hypot(*(hook.pos - here)) > LENGTH:
        drop(world, hook)
        return
    before = hook.pos
    world.coast(hook, dt)
    path = hook.pos - before
    best = 2.0
    for a in world.asteroids:
        near, t = closest(a.pos - before, path - a.vel * dt)
        if near < a.radius + 0.4 and t < best:
            best, hook.catch, hook.spot = t, a, None
    for c in world.crafts:
        if c is craft or math.hypot(*(c.pos - before)) > c.radius + 10:
            continue
        near, t = closest(c.world_parts() - before, path - c.vel * dt)
        for j in np.flatnonzero(near < PART_RADIUS + 0.4):
            if t[j] < best:
                best, hook.catch, hook.spot = t[j], None, c.parts[j]
    body = world.nearest_body(hook.pos)
    if not hook.holding and world.altitude(hook.pos, body) < 0:
        if body.deadly:                            # stars burn it, black holes swallow it
            drop(world, hook)
            return
        rel = hook.pos - body.pos
        hook.ground = body, rel / math.hypot(*rel) * body.radius
    if hook.holding:
        place = caught_at(world, hook)[0]
        hook.length = math.hypot(*(place - here))
        world.noise("clank", place)


def caught_at(world, hook):
    """Where the hooked thing is, its velocity, radius, share of a push it gives in to, and the ship and part.
    None if it is no more."""
    if hook.ground is not None:
        body, rel = hook.ground
        return body.pos + rel, np.zeros(2), 0.0, 0.0, None, None
    if hook.catch is not None:
        a = hook.catch
        return (a.pos, a.vel, a.radius, 1 / a.mass, None, None) if a in world.asteroids else None
    c = next((c for c in world.crafts if hook.spot in c.parts), None)
    if c is None or c is world.player:
        return None
    j = c.parts.index(hook.spot)
    spot = c.world_parts()[j]
    return spot, c.velocity_at(spot), c.radius, 0.0 if c.anchor is not None else 1 / c.mass, c, j


def pull(world, craft, hook, dt):
    if world.squid and world.squid.saddle and world.squid.saddle[0] is hook:
        return                                     # the ship sits on the squid's back
    i, here = mount(craft, hook)
    found = caught_at(world, hook)
    if found is None:
        drop(world, hook)
        return
    place, vel, radius, ease, ship, j = found
    hook.pos, hook.vel = place, vel
    rel = place - here
    dist = max(math.hypot(*rel), 1e-6)
    if dist > SNAP:
        drop(world, hook)
        world.events.append("The chain broke")
        world.noise("snap", here)
        return
    way = rel / dist
    least = radius + craft.radius + ROOM
    if hook.part.on:
        hook.length = min(hook.length, max(0.0 if hook.ground else least, min(hook.length, dist) - REEL * dt))
    ease += 1 / craft.mass + float(cross(here - craft.pos, way)) ** 2 / craft.inertia
    if ship and ship.anchor is None:
        ease += float(cross(place - ship.pos, way)) ** 2 / ship.inertia
    apart = float((vel - craft.velocity_at(here)) @ way)
    impulse = max(0.0, (apart + 0.1 * (dist - hook.length) / dt) / ease)
    slowest = -BRAKE * max(0.0, dist - least)      # the winch brakes the catch, so that it does not ram the ship
    if hook.ground:
        slowest = min(slowest, -TOUCHDOWN)
    if apart < slowest and dist < least + 25 and (hook.part.on or not hook.ground):
        impulse = (apart - slowest) / ease
    impulse = max(-TENSION * dt, min(TENSION * dt, impulse))
    hook.taut = abs(impulse) / (TENSION * dt)
    if hook.taut > 0.99 and dist > hook.length + 2:
        hook.length = min(LENGTH, dist - 2)        # chain runs out
    craft.shove(i, way * impulse / dt, dt)
    if hook.catch is not None:
        hook.catch.vel = hook.catch.vel - way * impulse * (1 / hook.catch.mass)
    elif ship and ship.anchor is None:
        ship.shove(j, -way * impulse / dt, dt)
