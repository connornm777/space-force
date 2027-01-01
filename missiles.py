"""Homing missiles. Hold the mouse on a target until it locks, let go to launch one.

Anything on the radar can be locked. After launch the missile follows its target for as
long as radar sees it, then the orbit it was last seen on, and its own seeker once it is
close. Missiles are slow enough to shoot down.
"""
import math

import numpy as np

from radar import Contact, token
from weapons import FIELD_BLAST, PART_RADIUS, can_fire, closest, may_hit

LOCK_TIME = 0.4                     # seconds of hovering
EJECT_SPEED, IGNITION_DELAY, RELOAD = 25.0, 0.25, 0.7
THRUST, BURN_TIME = 22.0, 9.0       # acceleration, and seconds of fuel at full thrust. Weak enough to dodge
CLOSING_SPEED = 75.0                # how fast it tries to approach
TURN_RATE = 1.1
HEALTH = 0.2                        # one gun shot, or a moment of laser
SEEKER_RANGE = 180.0
DRIFT_GAIN = 2.5                    # how much more it cares about aiming true than about speed
FUSE = 3.5                          # goes off when passing this close to its target
LIFE = 30.0
BLAST_RADIUS, BLAST_DAMAGE, BLAST_PUSH = 9.0, 3.0, 40.0
HOSTILE_BLAST = 0.3                 # hostile missiles do this much of the damage


class Missile:
    windage = 0.0006

    def __init__(self, pos, vel, angle, target, hostile=False):
        self.pos, self.vel, self.angle = pos, vel, angle
        self.target = target        # a Contact of its own, or None once it has lost it
        self.hostile = hostile
        self.fuel, self.age = BURN_TIME, 0.0
        self.burning, self.health = False, HEALTH


class Targeting:
    """What the pilot is doing while the mouse button is held."""

    def __init__(self, key):
        self.key, self.track, self.time = key, None, 0.0

    @property
    def locked(self):
        return self.track is not None and self.time >= LOCK_TIME

    def update(self, world, dt):
        aim = world.player.aim
        if aim is None:
            return
        best = world.radar.pick(aim, world.pick_radius)
        same = best and self.track and best.token is self.track.token
        locked = self.locked
        if best and not same:
            world.noise("lock", world.player.pos)
        self.time = self.time + dt if same else 0.0
        self.track = best
        if self.locked and not (locked and same):
            world.noise("locked", world.player.pos)


def release(world, targeting):
    """Launch one missile at the locked target. Without a lock nothing is fired."""
    craft = world.player
    if not targeting.locked:
        world.events.append("No lock, missile not fired")
        world.noise("deny", craft.pos)
        return
    clear = [i for i, p in enumerate(craft.parts) if p.kind == "missile" and targeting.key in p.keys and can_fire(craft, i)]
    if not clear:
        world.events.append("Your own ship is in the way of the missile launcher")
        world.noise("deny", craft.pos)
        return
    ready = [i for i in clear if craft.parts[i].cooldown <= 0]
    if not ready:
        world.events.append("Launcher reloading")
        world.noise("deny", craft.pos)
        return
    if not craft.take_missile():
        world.events.append("Out of missiles")
        world.noise("deny", craft.pos)
        return
    i = min(ready, key=lambda i: craft.parts[i].cooldown)      # take turns between launchers
    craft.parts[i].cooldown = RELOAD
    launch(world, craft, i, Contact(targeting.track.thing))


def launch(world, craft, i, target, hostile=False):
    """Send a missile out of launcher i."""
    part = craft.parts[i]
    aim = craft.rotation() @ np.array(part.facing, float)
    pos = craft.world_parts()[i] + aim * 0.8 * craft.scale
    world.noise("missile", pos)
    world.missiles.append(Missile(pos, craft.velocity_at(pos) + aim * EJECT_SPEED * craft.scale,
                                  math.atan2(aim[1], aim[0]), target, hostile))


def update_target(world, m, dt):
    """Follow the target's predicted orbit, corrected by anything that can see it."""
    world.coast(m.target, dt)
    m.target.age += dt
    tracked = m.hostile or id(m.target.token) in world.radar.tracks      # hostiles always know where you are
    for thing in world.asteroids + world.crafts:
        if token(thing) is m.target.token:
            if tracked or world.distance(m.pos, thing.pos) < SEEKER_RANGE:
                m.target = Contact(thing)
            return
    if world.distance(m.pos, m.target.pos) < SEEKER_RANGE:
        m.target = None             # close enough to see that it is gone


def steer(world, m, dt):
    """Burn towards a collision course: straight at the target, with no sideways drift."""
    way, _, theirs = world.toward(m.pos, m.target.pos, m.target.vel)
    scale = world.scale(m.pos)
    speed = m.vel / scale - theirs
    closing = float(speed @ way)
    change = way * (CLOSING_SPEED - closing) - DRIFT_GAIN * (speed - closing * way)
    need = math.hypot(*change)
    if need < 1:
        return
    off = (math.atan2(change[1], change[0]) - m.angle + math.pi) % (2 * math.pi) - math.pi
    m.angle += max(-TURN_RATE * dt, min(TURN_RATE * dt, off))
    if abs(off) < 0.5:
        throttle = min(1.0, need / (THRUST * dt))
        m.burning = True
        m.fuel -= dt * throttle
        m.vel = m.vel + scale * THRUST * throttle * dt * np.array([math.cos(m.angle), math.sin(m.angle)])


def move(world, dt):
    if world.player is None:
        world.targeting = None
    elif world.targeting:
        world.targeting.update(world, dt)
    for m in list(world.missiles):
        m.age += dt
        m.burning = False
        if m.target:
            update_target(world, m, dt)
        if m.target and m.age > IGNITION_DELAY and m.fuel > 0:
            steer(world, m, dt)
        before = m.pos
        world.coast(m, dt)
        body = world.nearest_body(m.pos)
        inside = math.hypot(*(m.pos - body.pos)) < body.radius
        if inside and body.hole:
            world.missiles.remove(m)
        elif inside or m.age > LIFE or m.health <= 0 or struck(world, m, before, dt) or fused(world, m, before, dt):
            world.missiles.remove(m)
            blast(world, m.pos, m.vel, HOSTILE_BLAST if m.hostile else 1.0)


def fused(world, m, before, dt):
    """Whether the missile just made a near miss. If so it is moved to its closest point."""
    if m.target is None or m.target.age > 2 * dt:      # it has to actually see the target
        return False
    path = m.pos - before
    near, t = closest(m.target.pos - before, path - m.target.vel * dt)
    if near > FUSE * world.scale(m.pos) or t >= 1:                          # t = 1 means it is still getting closer
        return False
    m.pos = before + path * t
    return True


def struck(world, m, before, dt):
    """Whether the missile met anything this step. If so it is moved to where that happened."""
    path = m.pos - before
    if world.asteroids:
        rel = np.array([a.pos - a.vel * dt for a in world.asteroids]) - before
        near, t = closest(rel, path - np.array([a.vel for a in world.asteroids]) * dt)
        hits = near < np.array([a.radius for a in world.asteroids]) + 0.3 * world.scale(m.pos)
        if hits.any():
            m.pos = before + path * t[hits].min()
            return True
    for craft in world.crafts:
        if not may_hit(craft, world, m.hostile) or math.hypot(*(craft.pos - before)) > craft.radius + 20:
            continue
        near, t = closest(craft.world_parts() - before, path - craft.vel * dt)
        hits = (near < (PART_RADIUS + 0.4) * craft.scale) & craft.solid
        if hits.any():
            m.pos = before + path * t[hits].min()
            return True
    return False


def blast(world, pos, vel, power=1.0):
    """An explosion hurts and pushes everything close by, including the ship that fired it."""
    world.blasts.append([pos, 0.0])
    world.noise("boom", pos)
    world.burst(pos, vel * 0.2, 25)
    reach = BLAST_RADIUS * world.scale(pos)
    for a in list(world.asteroids):
        away = a.pos - pos
        if math.hypot(*away) < reach + a.radius:
            world.shatter(a, np.array([away[1], -away[0]]))
    wounded, strongest = [], {}                    # a hull that counts as one thing is hurt once, where the blast is strongest
    for craft in world.crafts:
        if math.hypot(*(craft.pos - pos)) > craft.radius + reach:
            continue
        for i, centre in enumerate(craft.world_parts()):
            away = centre - pos
            dist = math.hypot(*away)
            if dist < reach and craft.solid[i]:
                force = 1 - dist / reach
                craft.hit(i, away / max(dist, 0.1) * BLAST_PUSH * force / len(craft.parts))
                hit = (craft.parts[i], BLAST_DAMAGE * power * force * (1 if craft.field_hits is None else FIELD_BLAST))
                if craft.owner and craft.owner.whole:
                    strongest[id(craft)] = max(hit, strongest.get(id(craft), hit), key=lambda h: h[1])
                else:
                    wounded.append(hit)
    for part, amount in wounded + list(strongest.values()):       # ships may come apart as we go
        for craft in world.crafts:
            if part in craft.parts:
                world.hurt(craft, craft.parts.index(part), amount)
                break
