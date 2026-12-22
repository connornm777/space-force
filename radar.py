"""Radar: a pulse spreads out from the ship, and each thing it meets sends an echo back.

Nothing shows on the minimap until its echo has made the trip home, so far
objects appear later, and a mark shows where the object was when it was hit.
Planets hide what is behind them. Black holes swallow the pulse and stay silent.

The pilot can only see a small area around the ship. Anything seen there or found
by radar becomes a contact: a guess that follows the orbit the thing was on when
last observed. Rocks keep to their orbits, but a ship that thrusts since then is
somewhere else, and only another look will tell.
"""
import copy
import math

import numpy as np

RANGE = 600.0
SPEED = 450.0
RECHARGE = 0.8
BLIP_LIFE = 5.0
SIGHT = (50.0, 31.0)       # half width and height of what the pilot can see directly
CONTACT_LIFE, CONTACT_RANGE = 90.0, 3000.0
SURFACE_STEP = 15.0        # spacing of echoes along a planet's surface


def hides(body, a, b):
    """True if the body sits on the straight line from a to b."""
    path, rel = b - a, body.pos - a
    t = max(0.0, min(1.0, float(rel @ path) / max(float(path @ path), 1e-9)))
    return math.hypot(*(rel - t * path)) < body.radius * 0.999


def token(thing):
    """Something that stays the same object when a ship loses parts and is rebuilt."""
    return (getattr(thing, "command", None) or thing.parts[0]) if hasattr(thing, "parts") else thing


class Contact:
    """Where we think something is, from its position and speed when last observed."""

    def __init__(self, thing):
        self.token = token(thing)
        self.pos, self.vel = thing.pos.copy(), thing.vel.copy()
        self.radius = thing.radius
        self.ship = bool(getattr(thing, "command", None))
        self.shape = getattr(thing, "shape", None)
        self.age = 0.0
        self.expires = CONTACT_LIFE

    def copy(self):
        twin = copy.copy(self)
        twin.pos, twin.vel = self.pos.copy(), self.vel.copy()
        return twin


class Radar:
    def __init__(self):
        self.pulses = []       # dicts: origin, radius, seen, surface
        self.echoes = []       # [position, size, distance travelled so far, contact or None for a planet]
        self.blips = []        # [position, size, age, is it a ship]
        self.contacts = {}     # by id of the token
        self.sight = SIGHT
        self.wait = 0.0

    def in_sight(self, world, pos, radius=0.0):
        if world.player is None:
            return True
        off = abs(pos - world.player.pos)
        return off[0] < self.sight[0] + radius and off[1] < self.sight[1] + radius

    def note(self, contact):
        self.contacts[id(contact.token)] = contact

    def track(self, world, dt):
        """Move every contact along its predicted orbit, then correct what the pilot can see."""
        for key, c in list(self.contacts.items()):
            world.coast(c, dt)
            c.age += dt
            body = world.nearest_body(c.pos)
            gone = c.age > c.expires or math.hypot(*(c.pos - body.pos)) < body.radius
            if gone or self.in_sight(world, c.pos) or math.hypot(*(c.pos - world.player.pos)) > CONTACT_RANGE:
                del self.contacts[key]
        for thing in world.asteroids + world.crafts:
            if thing is not world.player and self.in_sight(world, thing.pos, thing.radius):
                self.note(Contact(thing))

    def ping(self, world):
        if self.wait > 0 or world.player is None:
            return
        self.wait = RECHARGE
        origin = world.player.pos.copy()
        surface = []
        for b in world.bodies:
            rel = origin - b.pos
            dist = math.hypot(*rel)
            if b.hole or dist - b.radius > RANGE or dist <= b.radius:
                continue
            half = math.acos(b.radius / dist)      # the part of the surface in view
            n = int(half * b.radius / SURFACE_STEP)
            for k in range(-n, n + 1):
                a = math.atan2(rel[1], rel[0]) + k * SURFACE_STEP / b.radius
                p = b.pos + b.radius * np.array([math.cos(a), math.sin(a)])
                d = math.hypot(*(p - origin))
                if d < RANGE:
                    surface.append((d, p))
        surface.sort(key=lambda s: s[0])
        self.pulses.append({"origin": origin, "radius": 0.0, "age": 0.0, "seen": {}, "surface": surface})

    def update(self, world, dt):
        self.wait -= dt
        if world.player:
            self.track(world, dt)
        for pulse in self.pulses:
            pulse["radius"] += SPEED * dt
            pulse["age"] += dt
            while pulse["surface"] and pulse["surface"][0][0] <= pulse["radius"]:
                self.echoes.append([pulse["surface"].pop(0)[1], 0.0, 0.0, None])
            targets = [(a, a.radius) for a in world.asteroids]
            targets += [(c, c.radius) for c in world.crafts if c is not world.player]
            for thing, size in targets:
                if id(thing) in pulse["seen"]:
                    continue
                if math.hypot(*(thing.pos - pulse["origin"])) - size <= pulse["radius"]:
                    pulse["seen"][id(thing)] = thing
                    if not any(hides(b, pulse["origin"], thing.pos) for b in world.bodies):
                        self.echoes.append([thing.pos.copy(), size, 0.0, Contact(thing)])
            for c in self.contacts.values():
                if c.age <= pulse["age"]:      # observed since this pulse left
                    continue
                # the pulse went past where this should be: no echo by the time one is due means it isn't there
                dist = math.hypot(*(c.pos - pulse["origin"]))
                if dist <= pulse["radius"] and id(c) not in pulse["seen"]:
                    pulse["seen"][id(c)] = c
                    if not any(hides(b, pulse["origin"], c.pos) for b in world.bodies):
                        c.expires = min(c.expires, c.age + dist / SPEED + 0.5)
        self.pulses = [p for p in self.pulses if p["radius"] < RANGE]

        for blip in self.blips:
            blip[2] += dt
        self.blips = [b for b in self.blips if b[2] < BLIP_LIFE]
        if world.player is None:
            return
        travelling = []
        for echo in self.echoes:
            if echo[3] and echo[2] > 0:      # keep the news up to date while it travels
                world.coast(echo[3], dt)
                echo[3].age += dt
            echo[2] += SPEED * dt
            if echo[2] >= math.hypot(*(echo[0] - world.player.pos)):
                self.blips.append([echo[0], echo[1], 0.0, bool(echo[3] and echo[3].ship)])
                if echo[3]:
                    self.note(echo[3])
            else:
                travelling.append(echo)
        self.echoes = travelling
