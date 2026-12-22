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
APPEAR_AT = 480.0
LOSE_AT = 1600.0                   # give up when the player gets this far away
CLOSE, FAR = 55.0, 110.0           # distance they like to keep
GUN_REACH, LASER_REACH = 260.0, 155.0
DEFEND = {"gun": (45.0, 0.2), "laser": (100.0, 0.02)}    # how close missiles get before they shoot, and how far they miss


def enemies(world):
    return [c for c in world.crafts if c is not world.player and c.command]


def spawn(world, name=None, pos=None, vel=None):
    """Bring in a hostile ship, matching the player's speed unless told otherwise.
    Returns it, or None if there is no room."""
    target = world.player
    if pos is None:
        a = random.uniform(0, 2 * math.pi)
        pos = target.pos + APPEAR_AT * np.array([math.cos(a), math.sin(a)])
    body = world.nearest_body(pos)
    if math.hypot(*(pos - body.pos)) < body.radius * (4 if body.hole else 1) + 120:
        return None
    parts = Design.load(name or random.choice(["raider", "raider", "gunboat"]), ENEMY_DIR).flight_parts()
    craft = Craft(parts, pos, random.uniform(0, 6.28), target.vel if vel is None else vel)
    world.crafts.append(craft)
    world.events.append("Hostile ship approaching")
    world.noise("alarm", target.pos)
    return craft


def update(world, dt):
    target = world.player
    if target is None:
        for c in enemies(world):
            idle(c)
        return
    world.hostile_wait -= dt
    body = world.nearest_body(target.pos)
    high = math.hypot(*(target.pos - body.pos)) > body.radius + 150
    if world.hostile_wait <= 0 and high and len(enemies(world)) < MOST:
        if spawn(world):
            world.hostile_wait = WAIT
    for c in enemies(world):
        if not (world.boss and c.command is world.boss.core):      # it looks after itself
            steer(world, c, target)


def idle(c):
    c.turn = None
    for p in c.parts:
        p.on = False


def steer(world, c, target):
    for p in c.parts:              # they never run dry, which keeps them simple
        p.fuel, p.charge, p.ammo = p.type.fuel, p.type.charge, p.type.ammo
    rel = target.pos - c.pos
    dist = max(math.hypot(*rel), 1e-6)
    way = rel / dist

    # the velocity it would like, and the change needed to get it
    speed = min(45.0, (dist - FAR) * 0.3) if dist > FAR else -12.0 if dist < CLOSE else 0.0
    change = target.vel + way * speed - c.vel - world.gravity(c.pos[None])[0]
    body = world.nearest_body(c.pos)
    up = c.pos - body.pos
    height = math.hypot(*up)
    if height < body.radius * (3.5 if body.hole else 1) + 60:
        change = up / height * 40.0        # too low: climb first

    # lead the target, with an aim that wanders a little
    lead = rel + (target.vel - c.vel) * dist / BULLET_SPEED
    wander = 0.07 * math.sin(world.time * 1.3 + id(c.command) % 7)
    shot = math.atan2(lead[1], lead[0]) + wander
    push = math.hypot(*change)
    attack = dist < GUN_REACH and world.time % 4.0 < 2.0   # take turns between shooting and flying
    moving = push > 2.0 and not attack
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


def defend(world, c):
    """Shoot at a missile that has come close."""
    threat = min((m for m in world.missiles if not m.hostile), key=lambda m: math.hypot(*(m.pos - c.pos)), default=None)
    gap = threat.pos - c.pos if threat else np.zeros(2)
    for p in c.parts if threat else ():
        reach, error = DEFEND.get(p.kind, (0, 0))
        if math.hypot(*gap) < reach:
            lead = gap + (threat.vel - c.vel) * math.hypot(*gap) / BULLET_SPEED if p.kind == "gun" else gap
            way = math.atan2(lead[1], lead[0]) + error * math.sin(world.time * 9 + id(threat) % 7)
            c.aim = c.pos + math.hypot(*lead) * np.array([math.cos(way), math.sin(way)])
            p.on = True
