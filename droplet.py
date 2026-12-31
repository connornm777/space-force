"""The droplet: a hidden ship. Name a ship "droplet" in the hangar to fly it.

It is a single mirror-smooth drop that nothing can harm. It needs no fuel, turns on the spot, and its course follows
its push almost at once instead of drifting on. Click a place and it flies through it. It has no weapons, because it goes straight through whatever it hits.
"""
import math
from typing import NamedTuple

import numpy as np

import archangel
from radar import token

ACCELERATION, TOP_SPEED = 600.0, 900.0
TURN_RATE = 9.0                    # radians per second
WIDTH = 0.9                        # how far to either side it cuts through things
PIERCE = 10.0                      # speed it needs for that
SWERVE = 2.0                       # it changes direction and brakes this much harder than it speeds up
ARRIVED = 3.0                      # speed at which it has come to rest
GAP = 0.8                          # height of its middle when it stands on the ground


class Make(NamedTuple):
    """What sets one hidden ship apart from the other. The names are explained above."""
    acceleration: float = ACCELERATION
    top_speed: float = TOP_SPEED
    turn_rate: float = TURN_RATE
    width: float = WIDTH
    gap: float = GAP


DROPLET = Make()
ANGEL = Make(400.0, 600.0, 3.0, archangel.RADIUS, archangel.RADIUS)

AWAY = ANGEL._replace(acceleration=1500.0, top_speed=1800.0)        # in another dimension, see dimension.py


def make(craft):
    return AWAY if craft.away else ANGEL if craft.angel else DROPLET


class Course:
    """Where the pilot clicked. It follows an asteroid or ship that was clicked on."""

    def __init__(self, pos, thing=None):
        self.pos, self.vel = np.array(pos, float), np.zeros(2)
        self.thing = token(thing) if thing else None
        self.passed = self.resting = False

    def follow(self, world):
        if self.thing is None:
            return
        found = next((t for t in [*world.asteroids, *world.crafts] if t is self.thing or self.thing in getattr(t, "parts", ())), None)
        if found is None:
            self.thing, self.vel = None, np.zeros(2)
        else:
            self.pos, self.vel = found.pos.copy(), found.vel.copy()


def seek(world, point):
    """Fly through this point, or through the asteroid or ship that is there."""
    track = world.radar.pick(point, world.pick_radius)
    world.course = Course(point, track.thing if track else None)


def steer(craft, world, course, dt):
    """Speeds up all the way to the point, then brakes and stays where it stops. Returns the new velocity."""
    still, scale, kind = world.still(craft.pos), craft.scale, make(craft)
    course.follow(world)
    if course.passed:
        rel = craft.vel - still
        speed = math.hypot(*rel) / scale
        course.resting = speed < ARRIVED
        return still + rel * max(0.0, 1 - SWERVE * kind.acceleration * dt / max(speed, 1e-6))
    way, dist, theirs = world.toward(craft.pos, course.pos, course.vel)
    rel = craft.vel / scale - theirs
    along = float(rel @ way)
    aside = rel - along * way
    drift = math.hypot(*aside)
    aside = aside * max(0.0, 1 - SWERVE * kind.acceleration * dt / max(drift, 1e-6))
    if along > 0 and along * drift / (SWERVE * kind.acceleration) > 0.5 * dist:      # it would be past before it is on line
        along -= SWERVE * kind.acceleration * dt
    else:
        along = max(along, min(along + kind.acceleration * (SWERVE if along < 0 else 1) * dt, kind.top_speed))
    if along * dt >= dist:
        course.passed, course.thing = True, None
    off = math.atan2(way[1], way[0]) - math.pi / 2 - craft.angle
    off = (off + math.pi) % (2 * math.pi) - math.pi
    craft.angle += max(-2 * kind.turn_rate * dt, min(2 * kind.turn_rate * dt, off))
    return (theirs + aside + way * along) * scale


def fly(craft, world, dt):
    """Moves it on by dt, in place of Craft.step."""
    pilot, kind = craft.command, make(craft)
    craft.age += dt
    craft.impact[:] = 0
    craft.stress[:] = 0
    course = world.course if craft is world.player else None
    craft.spin = 0.0 if course else (craft.turn or 0.0) * kind.turn_rate
    craft.angle += craft.spin * dt
    still, scale = world.still(craft.pos), craft.scale
    vel = craft.vel + (0 if craft.away else world.gravity(craft.pos[None])[0] * dt)
    push = np.array(craft.push if craft.push is not None else (0.0, 0.0), float) / craft.mass
    strength = math.hypot(*push)
    pilot.firing = min(1.0, strength / kind.acceleration)
    if course:
        vel = steer(craft, world, course, dt)
        pilot.firing, strength = 0.0 if course.resting else 1.0, 0.0
    elif strength > 1e-6:
        way = craft.rotation() @ push / strength
        gain = min(strength, kind.acceleration) * dt * scale
        rel = vel - still
        along = float(rel @ way)
        if strength > 0.9 * kind.acceleration:          # flown by hand: lose the speed in every other direction
            aside = rel - along * way
            rel = rel - aside * min(1.0, 2 * gain / max(math.hypot(*aside), 1e-6))
        if along < kind.top_speed * scale:
            rel = rel + way * min(gain, kind.top_speed * scale - along)
        vel = still + rel
    craft.vel, craft.pos = vel, craft.pos + vel * dt
    # any ground stops it, even a star or an event horizon
    craft.landed = False
    if craft.away:
        return np.zeros(0, int), np.zeros(0, int)
    body = world.nearest_body(craft.pos)
    rel = craft.pos - body.pos
    dist, reach = math.hypot(*rel), body.radius + kind.gap * scale
    if dist < reach:
        out = rel / max(dist, 1e-6)
        craft.pos = body.pos + out * reach
        craft.vel = craft.vel - out * min(0.0, float(craft.vel @ out))
        craft.landed = True
        if course and (course.pos - craft.pos) @ out < 0 and math.hypot(*(craft.vel - world.still(craft.pos))) < ARRIVED * scale:      # it cannot get any nearer
            world.course = None
        if strength < 1e-6:
            craft.vel = craft.vel * 0.9
    return np.zeros(0, int), np.zeros(0, int)


def pierce(world, craft, dt):
    """Destroy whatever lies on the way it came in this step."""
    path = craft.vel * dt
    start, length = craft.pos - path, max(float(path @ path), 1e-9)
    width = make(craft).width * craft.scale
    def off(points):
        """How far these points are from the way it came."""
        rel = points - start
        t = np.clip((rel @ path) / length, 0, 1)
        return np.sqrt(((rel - t[..., None] * path) ** 2).sum(-1))
    def fast(thing):
        return math.hypot(*(craft.vel - thing.vel)) > PIERCE * craft.scale
    for a in list(world.asteroids):
        if off(a.pos) < a.radius + width and fast(a):
            world.shatter(a, craft.vel)
    for c in list(world.crafts):
        if c is craft or off(c.pos) > c.radius + width or not fast(c):
            continue
        cut = np.flatnonzero(off(c.world_parts()) < 0.6 * c.scale + width)
        if len(cut):
            world.break_up(c, cut, ())
