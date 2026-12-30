"""Hostile ships. They fly with the same parts and physics as the player:
turn, thrust, shoot. Any craft with a command module that isn't the player is one."""
import math
import random

import numpy as np

from craft import Craft
from parts import ENEMY_DIR, Design
from weapons import BULLET_SPEED

FIRST_WAIT, WAIT = 25.0, 40.0      # seconds until the first one, then between them
MOST = 2
APPEAR_AT = 850.0
LOSE_AT = 1600.0                   # give up when the player gets this far away
CLOSE, FAR = 55.0, 110.0           # distance they like to keep
GUN_REACH, LASER_REACH = 260.0, 155.0
DODGE_AT = 55.0                    # they swerve when a missile is this close
DEFEND = {"gun": (40.0, 0.35), "laser": (70.0, 0.02)}    # how close missiles get before they shoot, and how far they miss


def enemies(world):
    return [c for c in world.crafts if c is not world.player and c.command]


def spawn(world, name=None, pos=None, vel=None):
    """Bring in a hostile ship, matching the player's speed unless told otherwise.
    Returns it, or None if there is no room."""
    target = world.player
    if pos is None:
        a = random.uniform(0, 2 * math.pi)
        way = np.array([math.cos(a), math.sin(a)])
        pos = world.along(target.pos, way, world.appear_at) if world.curved else target.pos + world.appear_at * way
    body = world.nearest_body(pos)
    if world.altitude(pos, body) < (3 * body.radius if body.hole else 0) + 2 * world.low_height:
        return None
    parts = Design.load(name or random.choice(["raider", "raider", "gunboat"]), ENEMY_DIR).flight_parts()
    craft = Craft(parts, pos, random.uniform(0, 6.28), target.vel * world.scale(pos) if vel is None else vel)
    craft.scale = world.scale(pos)
    world.crafts.append(craft)
    return craft


def update(world, dt):
    target = world.player
    if target is None:
        for c in enemies(world):
            idle(c)
        return
    world.hostile_wait -= dt
    body = world.nearest_body(target.pos)
    high = world.altitude(target.pos, body) > world.clear_height
    if world.hostile_wait <= 0 and high and len(enemies(world)) < MOST:
        if spawn(world):
            world.hostile_wait = WAIT
    for c in enemies(world):
        if c.anchor is None and not (world.boss and c.command is world.boss.core):      # it looks after itself
            if any(p.weapon or p.type.thrust for p in c.parts):
                steer(world, c, target)
            else:
                give_up(world, c)


def give_up(world, c):
    """Nothing left to fight or fly with: the rest is just wreckage, and counts as a win."""
    idle(c)
    c.command.used = True
    world.count_kill()


def idle(c):
    c.turn = None
    for p in c.parts:
        p.on = False


def steer(world, c, target):
    for p in c.parts:              # they never run dry, which keeps them simple
        p.fuel, p.charge, p.ammo = p.type.fuel, p.type.charge, p.type.ammo
    way, dist, theirs = world.toward(c.pos, target.pos, target.vel)
    dist = max(dist, 1e-6)
    own = c.vel / c.scale
    door = shortcut(world, c, target, dist)

    # the velocity it would like, and the change needed to get it
    speed = min(45.0, (dist - FAR) * 0.3) if dist > FAR else -12.0 if dist < CLOSE else 0.0
    if door:                       # chase it through the wormhole
        path = door.pos - c.pos
        change = door.vel + path / max(math.hypot(*path), 1e-6) * 25.0 - own
    else:
        change = theirs + way * speed - own
    change = change - world.gravity(c.pos[None])[0] / c.scale
    body = world.nearest_body(c.pos)
    up = c.pos - body.pos
    height = math.hypot(*up)
    if world.altitude(c.pos, body) < (2.5 * body.radius if body.hole else 0) + world.low_height:
        change = up / height * 40.0        # too low: climb first

    dodging = dodge(world, c)
    if dodging is not None:
        change = dodging

    # lead the target, with an aim that wanders a little
    lead = way * dist + (theirs - own) * dist / BULLET_SPEED
    wander = 0.07 * math.sin(world.time * 1.3 + id(c.command) % 7)
    shot = math.atan2(lead[1], lead[0]) + wander
    push = math.hypot(*change)
    attack = not door and dist < GUN_REACH and world.time % 4.0 < 2.0   # take turns between shooting and flying
    moving = push > 2.0 and not attack or dodging is not None
    want = math.atan2(change[1], change[0]) if moving else shot

    nose = c.angle + math.pi / 2
    def off(angle):
        return (angle - nose + math.pi) % (2 * math.pi) - math.pi
    c.turn = max(-1.0, min(1.0, off(want) * 1.5))
    sweep = target.radius * 0.5 * np.array([math.sin(world.time * 2), math.cos(world.time * 3)])
    c.aim = target.pos + sweep
    for p in c.parts:
        if p.kind in ("thruster", "ion"):
            p.on = moving and abs(off(want)) < 0.35
        elif p.kind == "gun":
            p.on = attack
            c.aim = c.pos + dist * np.array([math.cos(shot), math.sin(shot)])
        elif p.kind == "laser":
            p.on = attack and dist < LASER_REACH
    defend(world, c)


def shortcut(world, c, target, dist):
    """The end of an open wormhole to fly into, if the player is closer that way."""
    hole = world.wormhole
    if not (hole and hole.open) or c.radius > hole.radius:
        return None
    for here, there in (hole.ends, hole.ends[::-1]):
        to = math.hypot(*(here.pos - c.pos))
        if there.body is None and to < LOSE_AT and to + math.hypot(*(target.pos - there.pos)) < 0.7 * dist:
            return here
    return None


def dodge(world, c):
    """The way to burn to get out of the path of a missile, or None if none is close."""
    for m in world.missiles:
        way, dist, theirs = world.toward(c.pos, m.pos, m.vel)
        speed = theirs - c.vel / c.scale
        if not m.hostile and dist < DODGE_AT and float(speed @ way) < -10:
            side = np.array([-way[1], way[0]])
            nose = np.array([-math.sin(c.angle), math.cos(c.angle)])
            return side * math.copysign(30.0, float(nose @ side))        # whichever side it is facing already
    return None


def defend(world, c):
    """Shoot at a missile that has come close."""
    threat = min((m for m in world.missiles if not m.hostile), key=lambda m: math.hypot(*(m.pos - c.pos)), default=None)
    gap = (threat.pos - c.pos) / c.scale if threat else np.zeros(2)
    for p in c.parts if threat else ():
        reach, error = DEFEND.get(p.kind, (0, 0))
        if math.hypot(*gap) < reach:
            lead = gap + (threat.vel - c.vel) / c.scale * math.hypot(*gap) / BULLET_SPEED if p.kind == "gun" else gap
            way = math.atan2(lead[1], lead[0]) + error * math.sin(world.time * 9 + id(threat) % 7)
            c.aim = c.pos + math.hypot(*lead) * np.array([math.cos(way), math.sin(way)])
            p.on = True
