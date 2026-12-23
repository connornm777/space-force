"""Radar and sight: what the pilot knows about the things around the ship.

The pilot sees everything inside a circle around the ship. Beyond it, a pulse
has to go out and its echo come back. The source is then tracked for a while: it
is shown where it really is, its trajectory is drawn, and guns are shown where
to aim. When a track runs out, or something leaves the circle, all that is left
is a contact: a guess that follows the orbit it was last seen on. Rocks keep to
their orbits, but a ship that has used its engines since is somewhere else.

Planets are always visible and hide what is behind them from radar. Black holes
swallow the pulse and stay silent.
"""
import math

import numpy as np

RANGE = 600.0
SPEED = 450.0
RECHARGE = 0.8
BLIP_LIFE = 5.0
TRACK_TIME = 15.0          # seconds a thing stays tracked after its echo
SIGHT = 59.0               # how far the pilot can see; the flight screen fits it to the window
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
    """A guess at where something is, from its position and speed when last observed."""

    def __init__(self, thing):
        self.token = token(thing)
        self.pos, self.vel, self.radius = thing.pos.copy(), thing.vel.copy(), thing.radius
        self.size = thing.size
        self.ship = bool(getattr(thing, "command", None))
        self.shape = getattr(thing, "shape", None)
        self.age, self.expires = 0.0, CONTACT_LIFE


class Track:
    """Something radar is following for now."""

    def __init__(self, thing):
        self.token, self.thing = token(thing), thing
        self.left = TRACK_TIME
        self.path, self.path_time = [], -1e9       # trajectory for drawing, and when it was worked out

    @property
    def ship(self):
        return bool(getattr(self.thing, "command", None))


class Radar:
    def __init__(self):
        self.pulses = []       # dicts: origin, radius, seen, surface
        self.echoes = []       # [position, size, distance travelled so far, track or None for a planet]
        self.blips = []        # [position, size, age, is it a ship]
        self.tracks = {}       # by id of the token
        self.contacts = {}     # the same; also holds everything in view
        self.sight = SIGHT
        self.wait = 0.0

    def pick(self, aim, reach):
        """The tracked thing nearest to a point, within reach of it. Ships come before rocks."""
        def off(t):
            return max(0.0, math.hypot(*(t.thing.pos - aim)) - t.thing.radius)
        near = [t for t in self.tracks.values() if off(t) < reach]
        return min(near, key=lambda t: (not t.ship, off(t)), default=None)

    def follow(self, world, dt):
        """Keep tracks attached to their things, and drop those that have run out or gone."""
        present = {id(token(thing)): thing for thing in world.asteroids + world.crafts}
        for key, t in list(self.tracks.items()):
            t.left -= dt
            if key not in present:         # the pilot sees it go
                del self.tracks[key]
                self.contacts.pop(key, None)
            elif t.left <= 0:
                del self.tracks[key]
            else:
                t.thing = present[key]

    def in_sight(self, world, pos, radius=0.0):
        if world.player is None:
            return True
        here = world.player.pos
        return math.hypot(pos[0] - here[0], pos[1] - here[1]) < self.sight + radius

    def seen(self, world, thing):
        """Whether the pilot knows where this really is, by eye or by radar."""
        return (thing is world.player or id(token(thing)) in self.tracks
                or self.in_sight(world, thing.pos, thing.radius))

    def remember(self, world, dt):
        """Move contacts along their predicted orbits, then correct those the pilot can see."""
        for key, c in list(self.contacts.items()):
            world.coast(c, dt)
            c.age += dt
            body = world.nearest_body(c.pos)
            if not c.ship:
                world.bounce(c, body)
            if (c.age > c.expires or math.hypot(*(c.pos - body.pos)) < body.radius
                    or self.in_sight(world, c.pos) or math.hypot(*(c.pos - world.player.pos)) > CONTACT_RANGE):
                del self.contacts[key]
        for thing in world.asteroids + world.crafts:
            if thing is not world.player and self.seen(world, thing):
                self.contacts[id(token(thing))] = Contact(thing)

    def ping(self, world):
        if self.wait > 0 or world.player is None:
            return
        self.wait = RECHARGE
        origin = world.player.pos.copy()
        world.noise("ping", origin)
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
                d = world.distance(origin, p)
                if d < RANGE:
                    surface.append((d, p))
        surface.sort(key=lambda s: s[0])
        self.pulses.append({"origin": origin, "radius": 0.0, "age": 0.0, "seen": {}, "surface": surface})

    def update(self, world, dt):
        self.wait -= dt
        self.follow(world, dt)
        if world.player:
            self.remember(world, dt)
        for pulse in self.pulses:
            pulse["radius"] += SPEED * dt
            pulse["age"] += dt
            while pulse["surface"] and pulse["surface"][0][0] <= pulse["radius"]:
                self.echoes.append([pulse["surface"].pop(0)[1], 0.0, 0.0, None])
            targets = [(a, a.size) for a in world.asteroids]
            targets += [(c, c.size) for c in world.crafts if c is not world.player]
            for thing, size in targets:
                if id(thing) in pulse["seen"]:
                    continue
                if world.distance(pulse["origin"], thing.pos) - size <= pulse["radius"]:
                    pulse["seen"][id(thing)] = thing
                    if not any(hides(b, pulse["origin"], thing.pos) for b in world.bodies):
                        self.echoes.append([thing.pos.copy(), size, 0.0, Track(thing)])
            for c in self.contacts.values():
                if c.age <= pulse["age"] or id(c) in pulse["seen"]:      # observed since this pulse left
                    continue
                # no echo by the time one is due from where this should be: it isn't there
                dist = world.distance(pulse["origin"], c.pos)
                if dist <= pulse["radius"]:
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
            echo[2] += SPEED * dt
            if echo[2] >= world.distance(world.player.pos, echo[0]):
                self.blips.append([echo[0], echo[1], 0.0, bool(echo[3] and echo[3].ship)])
                if echo[3]:
                    world.noise("echo-ship" if echo[3].ship else "echo", world.player.pos,
                                1 - 0.7 * min(1.0, echo[2] / RANGE))
                    self.tracks[id(echo[3].token)] = echo[3]
            else:
                travelling.append(echo)
        self.echoes = travelling
