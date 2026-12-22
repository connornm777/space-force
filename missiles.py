"""Guided missiles. One key does it all: press to launch, then hold to burn towards the mouse.

Guidance lasts a set time and the motor has a set amount of fuel. When neither
is in use the missile coasts, falling along the same orbits as everything else.
"""
import math

import numpy as np

from weapons import PART_RADIUS, closest, may_hit

EJECT_SPEED = 25.0
THRUST, BURN_TIME = 140.0, 4.0      # acceleration, and seconds of fuel
TURN_RATE = 4.0
GUIDE_TIME, LIFE = 10.0, 30.0
ROUNDS = 20                         # ammunition one missile costs
BLAST_RADIUS, BLAST_DAMAGE, BLAST_PUSH = 9.0, 2.5, 40.0


class Missile:
    def __init__(self, launcher, pos, vel, angle):
        self.launcher = launcher    # the part that fired it and now guides it
        self.pos, self.vel, self.angle = pos, vel, angle
        self.guide, self.fuel, self.life = GUIDE_TIME, BURN_TIME, LIFE
        self.burning = False


def launch(world, craft, i):
    """Fire launcher i, unless it is still guiding its last missile."""
    part = craft.parts[i]
    if any(m.launcher is part and m.guide > 0 for m in world.missiles):
        return
    if not craft.use_ammo(ROUNDS):
        world.events.append("Not enough ammo for a missile")
        return
    aim = craft.rotation() @ np.array(part.facing, float)
    pos = craft.world_parts()[i] + aim * 0.8
    world.missiles.append(Missile(part, pos, craft.velocity_at(pos) + aim * EJECT_SPEED, math.atan2(aim[1], aim[0])))


def move(world, dt):
    pilot = world.player
    for m in list(world.missiles):
        m.guide -= dt
        m.life -= dt
        if pilot is None or m.launcher not in pilot.parts:
            m.guide = 0.0
        m.burning = m.guide > 0 and m.fuel > 0 and m.launcher.on
        if m.guide > 0 and pilot.aim is not None:
            to = pilot.aim - m.pos
            off = (math.atan2(to[1], to[0]) - m.angle + math.pi) % (2 * math.pi) - math.pi
            m.angle += max(-TURN_RATE * dt, min(TURN_RATE * dt, off))
        if m.burning:
            m.fuel -= dt
            m.vel = m.vel + THRUST * dt * np.array([math.cos(m.angle), math.sin(m.angle)])
        before = m.pos
        world.coast(m, dt)
        body = world.nearest_body(m.pos)
        inside = math.hypot(*(m.pos - body.pos)) < body.radius
        if inside and body.hole:
            world.missiles.remove(m)
        elif inside or m.life <= 0 or struck(world, m, before, dt):
            world.missiles.remove(m)
            blast(world, m.pos, m.vel)


def struck(world, m, before, dt):
    """Whether the missile met anything this step. If so it is moved to where that happened."""
    path = m.pos - before
    if world.asteroids:
        rel = np.array([a.pos - a.vel * dt for a in world.asteroids]) - before
        near, t = closest(rel, path - np.array([a.vel for a in world.asteroids]) * dt)
        hits = near < np.array([a.radius for a in world.asteroids]) + 0.3
        if hits.any():
            m.pos = before + path * t[hits].min()
            return True
    for craft in world.crafts:
        if not may_hit(craft, world, False) or math.hypot(*(craft.pos - before)) > craft.radius + 20:
            continue
        near, t = closest(craft.world_parts() - before, path - craft.vel * dt)
        hits = near < PART_RADIUS + 0.4
        if hits.any():
            m.pos = before + path * t[hits].min()
            return True
    return False


def blast(world, pos, vel):
    """An explosion hurts and pushes everything close by, including the ship that fired it."""
    world.blasts.append([pos, 0.0])
    world.burst(pos, vel * 0.2, 25)
    for a in list(world.asteroids):
        away = a.pos - pos
        if math.hypot(*away) < BLAST_RADIUS + a.radius:
            world.shatter(a, np.array([away[1], -away[0]]))
    wounded = []
    for craft in world.crafts:
        if math.hypot(*(craft.pos - pos)) > craft.radius + BLAST_RADIUS:
            continue
        for i, centre in enumerate(craft.world_parts()):
            away = centre - pos
            dist = math.hypot(*away)
            if dist < BLAST_RADIUS:
                force = 1 - dist / BLAST_RADIUS
                craft.hit(i, away / max(dist, 0.1) * BLAST_PUSH * force / len(craft.parts))
                wounded.append((craft.parts[i], BLAST_DAMAGE * force))
    for part, amount in wounded:       # ships may come apart as we go
        for craft in world.crafts:
            if part in craft.parts:
                world.hurt(craft, craft.parts.index(part), amount)
                break
