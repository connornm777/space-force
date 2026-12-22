"""Guns, lasers and force fields: anything a ship does to things it is not touching."""
import math

import numpy as np

from craft import perp

GUN_DELAY, GUN_KICK = 0.2, 3.0             # seconds between shots, recoil impulse
BULLET_SPEED, BULLET_LIFE = 120.0, 7.0
BULLET_DAMAGE = 0.34                       # share of an ordinary part destroyed per hit
PART_RADIUS = 0.45

LASER_RANGE, LASER_POWER = 260.0, 22.0     # reach, battery use per second
LASER_DAMAGE = 1.2                         # ordinary parts destroyed per second
MELT_TIME = 0.06                           # seconds to split a rock, times its radius squared
HOSTILE_LASER = 0.12                       # hostile lasers are this much weaker

FIELD_RANGE, FIELD_SPEED = 160.0, 220.0
FIELD_COST, FIELD_RECHARGE = 25.0, 0.8
FIELD_PUSH, FIELD_MAX_KICK = 160.0, 7.0    # impulse at the centre, and the most it changes a speed
FIELD_BULLET_KICK = 30.0


class Bullet:
    def __init__(self, pos, vel, hostile):
        self.pos, self.vel, self.hostile = pos, vel, hostile
        self.life = BULLET_LIFE


def closest(rel, path):
    """How near a move along `path` from the origin gets to each point in `rel`,
    and how far along (0 to 1) that happens. Works on arrays of either."""
    t = np.clip((rel * path).sum(-1) / np.maximum((path * path).sum(-1), 1e-9), 0, 1)
    return np.sqrt(((rel - t[..., None] * path) ** 2).sum(-1)), t


def may_hit(craft, world, hostile):
    """Pilots do not hit their own side; loose wreckage stops everything."""
    return craft.command is None or (craft is world.player) == hostile


def fire(world, dt):
    world.beams = []
    for craft in list(world.crafts):
        if craft not in world.crafts:      # broken up by a shot earlier in this step
            continue
        for i, p in enumerate(craft.parts):
            p.cooldown -= dt
            if p.kind == "gun" and p.on and p.cooldown <= 0:
                p.cooldown = GUN_DELAY
                aim = craft.rotation() @ np.array(p.facing, float)
                muzzle = craft.world_parts()[i] + aim * 0.6
                world.bullets.append(Bullet(muzzle, craft.velocity_at(muzzle) + aim * BULLET_SPEED,
                                            craft is not world.player))
                craft.hit(i, -aim * GUN_KICK)
        for i, p in enumerate(craft.parts):
            if p.kind == "laser" and craft.aim is not None and (p.on or craft.trigger):
                share = craft.draw_power(LASER_POWER * dt)
                if share > 0:
                    shine(world, craft, i, share * dt)


def shine(world, craft, i, dt):
    """Run one laser for dt seconds towards the point the craft is aiming at."""
    hostile = craft is not world.player
    start = craft.world_parts()[i]
    ray = craft.aim - start
    ray = ray / max(math.hypot(*ray), 1e-6)
    reach, target = LASER_RANGE, None

    def cross_circle(centre, radius):
        """Distance along the ray to a circle, or infinity."""
        rel = centre - start
        along = float(rel @ ray)
        half = radius ** 2 - float(rel @ rel) + along ** 2
        return along - math.sqrt(half) if half > 0 and along > 0 else math.inf

    for b in world.bodies:
        reach = min(reach, max(0.0, cross_circle(b.pos, b.radius)))
    for a in world.asteroids:
        d = cross_circle(a.pos, a.radius)
        if d < reach:
            reach, target = max(d, 0.0), a
    for other in world.crafts:
        if other is craft or not may_hit(other, world, hostile):
            continue
        if cross_circle(other.pos, other.radius) >= reach + other.radius * 2:
            continue
        for j, centre in enumerate(other.world_parts()):
            d = cross_circle(centre, 0.5)
            if d < reach:
                reach, target = max(d, 0.0), (other, j)
    world.beams.append((start, start + ray * reach, hostile))
    if hostile:
        dt *= HOSTILE_LASER
    if isinstance(target, tuple):
        world.hurt(*target, LASER_DAMAGE * dt)
    elif target is not None:
        target.heat += dt / (MELT_TIME * target.radius ** 2)
        if target.heat >= 1:
            world.shatter(target, ray, scores=not hostile)


def move_bullets(world, dt):
    if not world.bullets:
        return
    pos = np.array([b.pos for b in world.bullets])
    vel = np.array([b.vel for b in world.bullets])
    spent = set()
    if world.asteroids:
        rocks = list(world.asteroids)
        rel = np.array([a.pos for a in rocks]) - pos[:, None]
        path = (vel[:, None] - np.array([a.vel for a in rocks])) * dt
        near, _ = closest(rel, path)
        for k, m in np.argwhere(near < np.array([a.radius for a in rocks])):
            if k not in spent and rocks[m] in world.asteroids:
                spent.add(k)
                world.shatter(rocks[m], vel[k], scores=not world.bullets[k].hostile)
    for craft in list(world.crafts):
        close = np.sqrt(((craft.pos - pos) ** 2).sum(-1)) < craft.radius + 8
        for k in np.flatnonzero(close):
            b = world.bullets[k]
            if k in spent or craft not in world.crafts or not may_hit(craft, world, b.hostile):
                continue
            near, t = closest(craft.world_parts() - b.pos, (b.vel - craft.vel) * dt)
            touched = np.flatnonzero(near < PART_RADIUS + 0.1)
            if len(touched):
                spent.add(k)
                i = int(touched[t[touched].argmin()])
                world.burst(craft.world_parts()[i], craft.vel, 3)
                world.hurt(craft, i, BULLET_DAMAGE)
    alive = []
    for k, b in enumerate(world.bullets):
        b.pos = b.pos + b.vel * dt
        b.life -= dt
        body = world.nearest_body(b.pos)
        if k not in spent and b.life > 0 and math.hypot(*(b.pos - body.pos)) > body.radius:
            alive.append(b)
    world.bullets = alive


def start_field(world, craft, part, i):
    """Send out a pushing pulse if there is enough charge."""
    if part.cooldown > 0:
        return
    if craft.charge() < FIELD_COST:
        world.events.append("Not enough battery for the force field")
        return
    craft.draw_power(FIELD_COST)
    part.cooldown = FIELD_RECHARGE
    world.fields.append({"origin": craft.world_parts()[i], "radius": 0.0, "seen": {id(p): p for p in craft.parts}})


def move_fields(world, dt):
    """Each thing is pushed once, as the edge of the pulse passes it."""
    for f in world.fields:
        f["radius"] += FIELD_SPEED * dt
        for thing in world.asteroids + world.crafts + world.bullets:
            # ships are remembered by a part, because breaking up makes new Craft objects
            token = thing.parts[0] if hasattr(thing, "parts") else thing
            rel = thing.pos - f["origin"]
            dist = math.hypot(*rel)
            if dist > f["radius"] or id(token) in f["seen"]:
                continue
            f["seen"][id(token)] = token
            fade = max(0.0, 1 - dist / FIELD_RANGE)
            kick = FIELD_BULLET_KICK if isinstance(thing, Bullet) else min(FIELD_MAX_KICK, FIELD_PUSH / thing.mass)
            thing.vel = thing.vel + rel / max(dist, 1e-6) * kick * fade
    world.fields = [f for f in world.fields if f["radius"] < FIELD_RANGE]
