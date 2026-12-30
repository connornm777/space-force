"""Guns, lasers and force fields: anything a ship does to things it is not touching."""
import math
from types import SimpleNamespace

import numpy as np

from craft import perp
from radar import Contact

GUN_DELAY, GUN_KICK = 0.17, 2.0            # seconds between shots, recoil impulse
HOSTILE_GUN = 1.2                          # hostile guns take this much longer between shots
BULLET_SPEED, BULLET_LIFE = 220.0, 12.0
BULLET_MASS = GUN_KICK / BULLET_SPEED
BULLET_DAMAGE = 0.14                       # share of an ordinary part destroyed by a hit at BULLET_SPEED, see force_of
MISSILE_SIZE, MISSILE_SAFE = 0.8, 0.5       # how near a shot must pass to hit one; seconds after launch before it can
PART_RADIUS = 0.45

LASER_RANGE, LASER_POWER = 1200.0, 22.0    # reach, battery use per second
LASER_DAMAGE = 1.0                         # ordinary parts destroyed per second
LASER_MELT, BULLET_CHIP = 14.0, 5.5        # damage to asteroids per second and per hit, see Asteroid.toughness
HOSTILE_LASER = 0.143                      # hostile lasers are this much weaker

FIELD_DEPTH = 14.0                         # thickness of the force field, starting at the ship's edge
FIELD_POWER = 8.0                          # battery use per second
# A bullet has to climb this much of its own energy to get in. One aimed at the middle manages it,
# slowed down; one that would pass further out than about a third of the ship's radius is turned away.
FIELD_BULLET_SHARE = 0.88
FIELD_FORCE = 800.0                        # push on asteroids and ships


class Bullet:
    def __init__(self, pos, vel, hostile):
        self.pos, self.vel, self.hostile = pos, vel, hostile
        self.life = BULLET_LIFE


def closest(rel, path):
    """How near a move along `path` from the origin gets to each point in `rel`,
    and how far along (0 to 1) that happens. Works on arrays of either."""
    t = np.clip((rel * path).sum(-1) / np.maximum((path * path).sum(-1), 1e-9), 0, 1)
    return np.sqrt(((rel - t[..., None] * path) ** 2).sum(-1)), t


def force_of(world, vel, target_vel, pos):
    """How hard a bullet hits compared with a usual shot. It goes with its energy as seen from the target, so running
    away from a shot softens it and flying into one makes it worse."""
    return ((vel - target_vel) ** 2).sum() / (BULLET_SPEED * world.scale(pos)) ** 2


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
            if p.cooldown > 0:
                continue
            if p.kind != "gun" or craft.aim is None or not p.on:
                continue
            here = craft.world_parts()[i]
            aim = gun_aim(world, craft, here) - here
            aim = aim / max(math.hypot(*aim), 1e-6)
            p.cooldown = GUN_DELAY * (1 if craft is world.player else HOSTILE_GUN)
            if not craft.use_ammo(1):
                world.noise("empty", here)
            else:
                world.noise("gun", here, 0.6)
                muzzle = here + aim * 0.6 * craft.scale
                world.bullets.append(Bullet(muzzle, craft.velocity_at(muzzle) + aim * BULLET_SPEED * craft.scale,
                                            craft is not world.player))
                craft.hit(i, -aim * GUN_KICK * craft.scale)
        for i, p in enumerate(craft.parts):
            if p.kind == "laser" and craft.aim is not None and p.on:
                share = craft.draw_power(LASER_POWER * dt)
                if share > 0:
                    shine(world, craft, i, share * dt)


def intercept(world, start, vel, thing, bullet_speed=BULLET_SPEED):
    """Where to point a gun at `start`, moving at `vel`, so its bullet meets the thing.

    Bullets keep the gun's own speed, and both they and the target fall under gravity.
    Returns a point to aim at, or None if no bullet lasts long enough.
    """
    if world.own_aim:
        return world.intercept(start, vel, thing) if bullet_speed == BULLET_SPEED else None
    ghost, step, t = Contact(thing), 0.1, 0.0
    aim, gap = ghost.pos - start, 0.0
    straight = vel + aim / max(math.hypot(*aim), 1e-6) * bullet_speed
    shot = SimpleNamespace(pos=start.copy(), vel=straight)         # shows how far a bullet falls on the way
    before = math.hypot(*aim)                      # how far the bullet still trails the target
    while t < BULLET_LIFE:
        world.coast(ghost, step)
        t += step
        world.coast(shot, step)
        last, aim = aim, ghost.pos - start - vel * t - (shot.pos - start - straight * t)
        gap = math.hypot(*aim) - bullet_speed * t
        if gap <= 0:
            part = before / max(before - gap, 1e-9)
            return start + last + (aim - last) * part
        before = gap
    return None


def gun_aim(world, craft, here, speed=BULLET_SPEED):
    """Guns shoot at the mouse, or lead the target if it is on something radar is tracking."""
    track = world.radar.pick(craft.aim, world.pick_radius) if craft is world.player else None
    lead = intercept(world, here, craft.velocity_at(here), track.thing, speed) if track else None
    return craft.aim if lead is None else lead


def light_path(world, start, ray):
    """Corner points of a laser beam: a straight line, unless a black hole bends it.

    Near a hole this follows the exact path of light around a non-spinning black
    hole: the curve whose acceleration is -1.5 * horizon * h^2 * r / |r|^5, where h
    is the beam's (constant) angular momentum about the hole.
    """
    if world.own_light:
        return world.light_path(start, ray)
    b = world.nearest_body(start)
    if not b.hole:
        return np.array([start, start + ray * LASER_RANGE])
    bx, by = b.pos
    x, y, vx, vy = start[0] - bx, start[1] - by, ray[0], ray[1]
    strength = 1.5 * b.radius * (x * vy - y * vx) ** 2
    points, travelled = [(x + bx, y + by)], 0.0
    r = math.hypot(x, y)
    while travelled < LASER_RANGE and r > b.radius * 0.95:
        length = min(15.0, 0.05 * r)
        step = length / math.hypot(vx, vy)
        pull = -strength / r ** 5
        vx, vy = vx + pull * x * step / 2, vy + pull * y * step / 2
        x, y = x + vx * step, y + vy * step
        r = math.hypot(x, y)
        pull = -strength / r ** 5
        vx, vy = vx + pull * x * step / 2, vy + pull * y * step / 2
        points.append((x + bx, y + by))
        travelled += length
    return np.array(points)


def shine(world, craft, i, dt):
    """Run one laser for dt seconds towards the point the craft is aiming at."""
    hostile = craft is not world.player
    start = craft.world_parts()[i]
    ray = craft.aim - start
    points = light_path(world, start, ray / max(math.hypot(*ray), 1e-6))

    targets = [(b, b.pos, b.radius) for b in world.bodies]
    targets += [(a, a.pos, a.radius) for a in world.asteroids]
    for other in world.crafts:
        if other is not craft and may_hit(other, world, hostile):
            targets += [((other, j), centre, 0.5 * other.scale) for j, centre in enumerate(other.world_parts())]

    targets += [(m, m.pos, MISSILE_SIZE * world.scale(m.pos)) for m in world.missiles
                if m.age > MISSILE_SAFE and not (hostile and m.hostile)]

    # where each stretch of the beam enters each target
    begin, along = points[:-1], np.diff(points, axis=0)
    lengths = np.sqrt((along ** 2).sum(-1))
    along = along / lengths[:, None]
    rel = np.array([t[1] for t in targets]) - begin[:, None]
    middle = (rel * along[:, None]).sum(-1)
    half = np.array([t[2] for t in targets]) ** 2 - (rel ** 2).sum(-1) + middle ** 2
    root = np.sqrt(np.maximum(half, 0))
    enter = np.maximum(middle - root, 0)
    hits = (half > 0) & (middle + root > 0) & (enter <= lengths[:, None])
    target = None
    if hits.any():
        k = int(hits.any(1).argmax())       # the first stretch that meets anything
        m = int(np.where(hits[k], enter[k], np.inf).argmin())
        target = targets[m][0]
        points = np.vstack([points[:k + 1], begin[k] + along[k] * enter[k, m]])
    world.beams.append((points, hostile))
    if hostile:
        dt *= HOSTILE_LASER
    if isinstance(target, tuple):
        world.hurt(*target, LASER_DAMAGE * dt)
    elif target in world.missiles:
        target.health -= LASER_DAMAGE * dt
    elif target in world.asteroids:
        target.glow = min(1.0, target.glow + 4 * dt)
        world.wear_down(target, LASER_MELT * dt, along[k], scores=not hostile)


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
        near, when = closest(rel, path)
        for k, m in np.argwhere(near < np.array([a.radius for a in rocks])):
            if k not in spent and rocks[m] in world.asteroids:
                spent.add(k)
                world.burst(pos[k] + vel[k] * dt * when[k, m], rocks[m].vel, 4)
                world.noise("hit", rocks[m].pos)
                world.wear_down(rocks[m], BULLET_CHIP * force_of(world, vel[k], rocks[m].vel, pos[k]), vel[k], scores=not world.bullets[k].hostile)
    for m in world.missiles:
        if m.age > MISSILE_SAFE:
            near, _ = closest(m.pos - pos, (vel - m.vel) * dt)
            for k in np.flatnonzero(near < MISSILE_SIZE * world.scale(m.pos)):
                if k not in spent and not (world.bullets[k].hostile and m.hostile):
                    spent.add(k)
                    m.health -= BULLET_DAMAGE * force_of(world, vel[k], m.vel, m.pos)
    for craft in list(world.crafts):
        close = np.sqrt(((craft.pos - pos) ** 2).sum(-1)) < craft.radius + 8
        for k in np.flatnonzero(close):
            b = world.bullets[k]
            if k in spent or craft not in world.crafts or not may_hit(craft, world, b.hostile):
                continue
            near, t = closest(craft.world_parts() - b.pos, (b.vel - craft.vel) * dt)
            touched = np.flatnonzero(near < (PART_RADIUS + 0.1) * craft.scale)
            if len(touched):
                spent.add(k)
                i = int(touched[t[touched].argmin()])
                craft.hit(i, (b.vel - craft.vel) * BULLET_MASS)
                world.burst(craft.world_parts()[i], craft.vel, 3)
                world.noise("hit", b.pos)
                world.hurt(craft, i, BULLET_DAMAGE * force_of(world, b.vel, craft.vel, b.pos))
    alive = []
    for k, b in enumerate(world.bullets):
        b.pos = b.pos + b.vel * dt
        b.life -= dt
        body = world.nearest_body(b.pos)
        if k not in spent and b.life > 0 and math.hypot(*(b.pos - body.pos)) > body.radius:
            alive.append(b)
    world.bullets = alive


def run_fields(world, dt):
    """Force fields: a soft shell around the ship that pushes incoming things outwards."""
    for craft in world.crafts:
        craft.field_hits = None                    # None while off, else directions being pushed
        generator = next((p for p in craft.parts if p.kind == "field" and p.on), None)
        if generator is None:
            continue
        if craft.draw_power(FIELD_POWER * dt) < 1:
            for p in craft.parts:
                p.on = p.on and p.kind != "field"
            if craft is world.player:
                world.events.append("Force field is out of power")
                world.noise("field-off", craft.pos)
            continue
        craft.field_hits = []
        for b in world.bullets:
            if may_hit(craft, world, b.hostile):   # a ship's own shots pass freely
                kick = push_out(craft, b, 0.0, FIELD_BULLET_SHARE * BULLET_SPEED ** 2 / 2 / FIELD_DEPTH, dt)
                craft.vel = craft.vel - kick * BULLET_MASS / craft.mass
        for thing in world.asteroids + world.crafts + world.slugs:
            if thing is not craft and getattr(thing, "shooter", None) is not craft.command:
                kick = push_out(craft, thing, thing.radius, FIELD_FORCE / thing.mass, dt)
                craft.vel = craft.vel - kick * thing.mass / craft.mass


def push_out(craft, thing, size, acceleration, dt):
    """Push a thing outwards if its near side is inside the shell. Returns its change of velocity."""
    rel = thing.pos - craft.pos
    dist = max(math.hypot(*rel), 1e-6)
    if not craft.radius < dist - size < craft.radius + FIELD_DEPTH:
        return np.zeros(2)
    kick = rel / dist * acceleration * dt
    thing.vel = thing.vel + kick
    craft.field_hits.append(math.atan2(rel[1], rel[0]))
    return kick
