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
PLASMA_SPEED, PLASMA_LIFE, PLASMA_SIZE = 110.0, 8.0, 0.8       # half as fast as bullets, and wide
PLASMA_DELAY, PLASMA_COST = 1.2, 15.0      # seconds between bolts, battery charge for each
PLASMA_MASS, PLASMA_DAMAGE, PLASMA_CHIP = 0.05, 0.45, 25.0     # damage to every part and every asteroid on the way
LIMB_BURN = 0.4                            # a bolt goes through many pieces of a long beast, so each takes less
PLASMA_COOLING = 0.85                      # share of its heat it keeps after each part it burns
MISSILE_SIZE, MISSILE_SAFE = 0.8, 0.5       # how near a shot must pass to hit one; seconds after launch before it can
PART_RADIUS = 0.45
MUZZLE_ROOM = 0.5                          # a weapon stays silent if its line of fire passes this close to the middle of an own part

LASER_RANGE, LASER_POWER = 1200.0, 22.0    # reach, battery use per second
LASER_DAMAGE = 1.0                         # ordinary parts destroyed per second
LASER_MELT, BULLET_CHIP = 14.0, 5.5        # damage to asteroids per second and per hit, see Asteroid.toughness
HOSTILE_LASER = 0.143                      # hostile lasers are this much weaker

FIELD_DEPTH = 14.0                         # thickness of the force field, starting at the ship's edge
FIELD_POWER = 8.0                          # battery use per second
# A bullet has to climb this much of its own energy to get in. One aimed at the middle manages it,
# slowed down; one that would pass further out than about a third of the ship's radius is turned away.
FIELD_BULLET_SHARE = 0.93
FIELD_PLASMA_SHARE = 0.4                   # the same for plasma, which is harder to stop
FIELD_FORCE = 800.0                        # push on asteroids and ships
FIELD_DRAG = 63.0                          # rail gun slugs lose a fifth of their speed on the way in: 14 / 63 of it, compounding
FIELD_BLAST = 0.7                          # share of an explosion that gets through


BLOCKABLE = ("gun", "laser", "plasma", "rail", "missile")      # weapons that do not fire through their own ship


class Bullet:
    speed, mass, damage, chip, size = BULLET_SPEED, BULLET_MASS, BULLET_DAMAGE, BULLET_CHIP, 0.1
    field_share, touched = FIELD_BULLET_SHARE, None
    windage = 0.0005

    def __init__(self, pos, vel, hostile):
        self.pos, self.vel, self.hostile = pos, vel, hostile
        self.life = BULLET_LIFE


class Plasma(Bullet):
    """A bolt that nothing but the ground stops. It burns each thing on its way once."""
    speed, mass, damage, chip, size = PLASMA_SPEED, PLASMA_MASS, PLASMA_DAMAGE, PLASMA_CHIP, PLASMA_SIZE
    field_share = FIELD_PLASMA_SHARE

    def __init__(self, pos, vel, hostile):
        super().__init__(pos, vel, hostile)
        self.heat = 1.0
        self.life, self.touched = PLASMA_LIFE, set()       # the parts, asteroids and missiles it has burnt


def closest(rel, path):
    """How near a move along `path` from the origin gets to each point in `rel`,
    and how far along (0 to 1) that happens. Works on arrays of either."""
    t = np.clip((rel * path).sum(-1) / np.maximum((path * path).sum(-1), 1e-9), 0, 1)
    return np.sqrt(((rel - t[..., None] * path) ** 2).sum(-1)), t


def force_of(world, vel, target_vel, pos, speed=BULLET_SPEED):
    """How hard a bullet hits compared with a usual shot. It goes with its energy as seen from the target, so running
    away from a shot softens it and flying into one makes it worse."""
    return ((vel - target_vel) ** 2).sum() / (speed * world.scale(pos)) ** 2


def may_hit(craft, world, hostile):
    """Pilots do not hit their own side; loose wreckage stops everything."""
    return craft.command is None or (craft is world.player) == hostile


def line_clear(spots, solid, i, way):
    """Whether a shot from part i, going `way` (a unit vector in the ship's own frame), misses the rest of its ship.
    `spots` are the places of all parts; shots pass over those that are not solid."""
    rel = spots - spots[i]
    return not (solid & (rel @ way > 0.1) & (np.abs(rel[:, 0] * way[1] - rel[:, 1] * way[0]) < MUZZLE_ROOM)).any()


def can_fire(craft, i):
    """Whether weapon i has a clear line of fire: missiles leave the way their launcher points, all else goes to the mouse."""
    if craft.command and craft.command.saucer:
        return True
    if craft.parts[i].kind == "missile":
        return line_clear(craft.r, craft.solid, i, np.array(craft.parts[i].facing, float))
    if craft.aim is None:
        return False
    way = (craft.aim - craft.world_parts()[i]) @ craft.rotation()
    return line_clear(craft.r, craft.solid, i, way / max(math.hypot(*way), 1e-6))


def obstructed(craft, key):
    """Whether the ship itself is in the way of every weapon in this group."""
    guns = [i for i, p in enumerate(craft.parts) if p.kind in BLOCKABLE and key in p.keys]
    return bool(guns) and not any(can_fire(craft, i) for i in guns)


def fire(world, dt):
    world.beams = []
    for craft in list(world.crafts):
        if craft not in world.crafts:      # broken up by a shot earlier in this step
            continue
        for i, p in enumerate(craft.parts):
            p.cooldown -= dt
            if p.cooldown > 0:
                continue
            if p.kind not in ("gun", "plasma") or craft.aim is None or not p.on or not can_fire(craft, i):
                continue
            here = craft.world_parts()[i]
            aim = craft.aim - here
            aim = aim / max(math.hypot(*aim), 1e-6)
            if p.kind == "plasma":
                p.cooldown = PLASMA_DELAY
                if craft.charge() < PLASMA_COST:
                    world.noise("empty", here)
                    continue
                craft.draw_power(PLASMA_COST)
                world.noise("plasma", here)
                world.bullets.append(Plasma(here + aim * craft.scale, craft.velocity_at(here) + aim * PLASMA_SPEED * craft.scale,
                                            craft is not world.player))
                craft.hit(i, -aim * PLASMA_MASS * PLASMA_SPEED * craft.scale)
                continue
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
            if p.kind == "laser" and craft.aim is not None and p.on and can_fire(craft, i):
                share = craft.draw_power(LASER_POWER * dt)
                if share > 0:
                    shine(world, craft, i, share * dt)


def intercept(world, start, vel, thing, bullet_speed=BULLET_SPEED, life=BULLET_LIFE):
    """Where to point a gun at `start`, moving at `vel`, so its bullet meets the thing.

    Bullets keep the gun's own speed, and both they and the target fall under gravity.
    Returns a point to aim at, or None if no bullet lasts long enough.
    """
    ghost, step, t = Contact(thing), 0.1, 0.0
    aim, gap = ghost.pos - start, 0.0
    straight = vel + aim / max(math.hypot(*aim), 1e-6) * bullet_speed
    shot = SimpleNamespace(pos=start.copy(), vel=straight)         # shows how far a bullet falls on the way
    before = math.hypot(*aim)                      # how far the bullet still trails the target
    while t < life:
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
    if len(points) < 2:                          # it starts inside the hole, and light does not get out
        points.append((x + bx, y + by))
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
            targets += [((other, j), centre, 0.5 * other.scale) for j, centre in enumerate(other.world_parts()) if other.solid[j]]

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
        world.wear_down(target, LASER_MELT * target.tender * dt, along[k], scores=not hostile)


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
        wide = np.array([0.0 if b.touched is None else b.size * world.scale(b.pos) for b in world.bullets])
        for k, m in np.argwhere(near < np.array([a.radius for a in rocks]) + wide[:, None]):
            b = world.bullets[k]
            if k not in spent and rocks[m] in world.asteroids and not (b.touched and rocks[m] in b.touched):
                if b.touched is None:
                    spent.add(k)
                world.burst(pos[k] + vel[k] * dt * when[k, m], rocks[m].vel, 4)
                world.noise("hit", rocks[m].pos)
                pieces = world.wear_down(rocks[m], b.chip * (LIMB_BURN if b.touched is not None and rocks[m].limb else 1) * force_of(world, vel[k], rocks[m].vel, pos[k], b.speed), vel[k], scores=not b.hostile)
                if b.touched is not None:
                    b.touched.update([rocks[m], *pieces])
    for m in world.missiles:
        if m.age > MISSILE_SAFE:
            near, _ = closest(m.pos - pos, (vel - m.vel) * dt)
            for k in np.flatnonzero(near < MISSILE_SIZE * world.scale(m.pos)):
                b = world.bullets[k]
                if k not in spent and not (b.hostile and m.hostile) and not (b.touched and m in b.touched):
                    if b.touched is None:
                        spent.add(k)
                    else:
                        b.touched.add(m)
                    m.health -= b.damage * force_of(world, vel[k], m.vel, m.pos, b.speed)
    for craft in list(world.crafts):
        close = np.sqrt(((craft.pos - pos) ** 2).sum(-1)) < craft.radius + 8
        for k in np.flatnonzero(close):
            b = world.bullets[k]
            if k in spent or craft not in world.crafts or not may_hit(craft, world, b.hostile):
                continue
            near, t = closest(craft.world_parts() - b.pos, (b.vel - craft.vel) * dt)
            touched = np.flatnonzero((near < (PART_RADIUS + b.size) * craft.scale) & craft.solid)
            if b.touched is not None:
                burn(world, b, craft, [craft.parts[i] for i in touched if craft.parts[i] not in b.touched])
            elif len(touched):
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


def burn(world, bolt, craft, parts):
    """Plasma goes through all of these parts of a ship."""
    if not parts:
        return
    bolt.touched.update(parts)
    if craft.owner and craft.owner.whole:
        bolt.touched.update(craft.parts)
        parts = parts[:1]
    amount = bolt.damage * bolt.heat * force_of(world, bolt.vel, craft.vel, bolt.pos, bolt.speed)
    bolt.heat *= PLASMA_COOLING ** len(parts)
    world.noise("sizzle", bolt.pos)
    for part in parts:                              # the ship may come apart as we go
        now = next((c for c in world.crafts if part in c.parts), None)
        if now:
            i = now.parts.index(part)
            world.burst(now.world_parts()[i], now.vel, 2)
            world.hurt(now, i, amount)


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
                kick = push_out(craft, b, 0.0, b.field_share * b.speed ** 2 / 2 / FIELD_DEPTH, dt)
                craft.vel = craft.vel - kick * b.mass / craft.mass
        for thing in world.asteroids + world.crafts + world.slugs:
            if thing is not craft and getattr(thing, "shooter", None) is not craft.command:
                kick = push_out(craft, thing, thing.radius, FIELD_FORCE / thing.mass, dt)
                if kick.any() and thing in world.slugs:
                    rel = thing.vel - craft.vel
                    slowed = -rel * (1 - math.exp(-math.hypot(*rel) / craft.scale * dt / FIELD_DRAG))
                    thing.vel, kick = thing.vel + slowed, kick + slowed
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
