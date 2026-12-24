"""Radar: tells the pilot which of the things around the ship are a danger.

The pilot can see everything, but a dot far away says little. A pulse goes out and its echoes
come back, and only two kinds of thing are flagged: enemy ships, and rocks or wreckage that will
hit the ship if both keep going as they are. Those are tracked: their trajectory is drawn, guns
are shown where to aim, and missiles can lock on to them. An enemy is lost again after a while.
A rock stays flagged until it is no longer going to hit.

Planets hide what is behind them. Black holes swallow the pulse and stay silent.
"""
import math

import numpy as np

RANGE = 600.0
SPEED = 450.0
RECHARGE = 0.8
BLIP_LIFE = 5.0
TRACK_TIME = 15.0          # seconds a ship stays tracked after its echo
LOOK_STEPS = 120           # how far ahead radar looks for collisions, in steps of World.look_step seconds
NEAR_MISS, CLEAR = 2.0, 5.0            # passing this close counts as a hit; a flagged rock has to stay this far off
CHECK = 0.4                # seconds between checks whether flagged rocks still are a danger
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
    """A guess at where something is, from its position and speed when last observed. Missiles steer by these."""

    def __init__(self, thing):
        self.token = token(thing)
        self.pos, self.vel, self.radius = thing.pos.copy(), thing.vel.copy(), thing.radius
        self.size = thing.size
        self.ship = bool(getattr(thing, "command", None))
        self.age = 0.0


class Track:
    """Something radar is following for now."""

    def __init__(self, thing):
        self.token, self.thing = token(thing), thing
        self.left = TRACK_TIME
        self.path, self.path_time = [], -1e9       # trajectory (a rock's is seen from the player), and when it was worked out
        self.impact = None                         # for rocks: seconds until it hits the player

    @property
    def ship(self):
        return bool(getattr(self.thing, "command", None))


def collisions(world, things, margin=NEAR_MISS):
    """Which of these will hit the player if nobody uses an engine: {id: (seconds from now, path until then)}.
    The path is as seen from the player, who moves too, so it ends at the ship."""
    player = world.player
    if player is None or not things:
        return {}
    everything = [player, *things]
    pos, vel = np.array([t.pos for t in everything]), np.array([t.vel for t in everything])
    reach = np.array([t.size for t in things]) + player.size + margin
    open_, steps, found = np.ones(len(things), bool), [pos], {}
    step = world.look_step
    for n in range(LOOK_STEPS):
        pull, clock, inside = world.fall_all(everything, pos, vel, n * step)
        if inside[0] and not player.landed:
            break
        open_ &= ~inside[1:]                       # it hit a planet first
        dt = (step * np.minimum(5.0, clock / clock[0]))[:, None]
        vel = vel + pull * dt
        if player.landed:
            vel[0] = 0
        new = pos + vel * dt
        rel = pos[1:] - pos[0]
        path = new[1:] - new[0] - rel              # how each moves in this step as seen from the player
        t = np.clip(-(rel * path).sum(1) / np.maximum((path ** 2).sum(1), 1e-9), 0, 1)
        near = np.sqrt(((rel + t[:, None] * path) ** 2).sum(1)) / world.scale(new[0])
        pos = new
        steps.append(pos)
        for k in np.flatnonzero(open_ & (near < reach)):
            found[id(things[k])] = (n + t[k]) * step, [p[k + 1] - p[0] for p in steps]
            open_[k] = False
        if not open_.any():
            break
    return found


class Radar:
    def __init__(self):
        self.pulses = []       # dicts: origin, radius, seen, surface
        self.echoes = []       # [position, size, distance travelled so far, track or None for a planet]
        self.blips = []        # [position, size, age, is it a ship]
        self.tracks = {}       # by id of the token
        self.wait = self.check = 0.0
        self.report = None     # seconds until the last echo of the last pulse could be back

    def pick(self, aim, reach):
        """The tracked thing nearest to a point, within reach of it. Ships come before rocks."""
        def off(t):
            return max(0.0, math.hypot(*(t.thing.pos - aim)) - t.thing.radius)
        near = [t for t in self.tracks.values() if off(t) < reach]
        return min(near, key=lambda t: (not t.ship, off(t)), default=None)

    def follow(self, world, dt):
        """Keep tracks attached to their things, and drop those that have gone or are no danger any more."""
        present = {id(token(thing)): thing for thing in world.asteroids + world.crafts}
        for key, t in list(self.tracks.items()):
            if key not in present:
                del self.tracks[key]
                continue
            t.thing = present[key]
            if t.ship:
                t.left -= dt
                if t.left <= 0:
                    del self.tracks[key]
        self.check -= dt
        rocks = [t for t in self.tracks.values() if not t.ship]
        if rocks and self.check <= 0:
            self.check = CHECK
            still = collisions(world, [t.thing for t in rocks], CLEAR)
            for t in rocks:
                if id(t.thing) in still:
                    t.impact, t.path = still[id(t.thing)]
                else:
                    del self.tracks[id(t.token)]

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
        near = [t for t in world.asteroids + world.crafts if t is not world.player and not getattr(t, "command", None)
                and world.distance(origin, t.pos) < RANGE + t.size]
        self.pulses.append({"origin": origin, "radius": 0.0, "seen": set(), "surface": surface,
                            "danger": collisions(world, near)})
        self.report = 2 * RANGE / SPEED

    def update(self, world, dt):
        self.wait -= dt
        self.follow(world, dt)
        for pulse in self.pulses:
            pulse["radius"] += SPEED * dt
            while pulse["surface"] and pulse["surface"][0][0] <= pulse["radius"]:
                self.echoes.append([pulse["surface"].pop(0)[1], 0.0, 0.0, None])
            for thing in world.asteroids + world.crafts:
                if thing is world.player or id(thing) in pulse["seen"]:
                    continue
                if world.distance(pulse["origin"], thing.pos) - thing.size <= pulse["radius"]:
                    pulse["seen"].add(id(thing))
                    track = Track(thing)
                    if not track.ship:
                        if id(thing) not in pulse["danger"]:
                            continue
                        track.impact, track.path = pulse["danger"][id(thing)]
                    if not any(hides(b, pulse["origin"], thing.pos) for b in world.bodies):
                        self.echoes.append([thing.pos.copy(), thing.size, 0.0, track])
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
                    self.flag(world, echo[3], 1 - 0.7 * min(1.0, echo[2] / RANGE))
            else:
                travelling.append(echo)
        self.echoes = travelling
        if self.report is not None:
            self.report -= dt
            if self.report <= 0:
                self.report = None
                if not self.tracks:
                    world.events.append("Radar: all clear")

    def flag(self, world, track, loud):
        """An echo of something dangerous is back."""
        world.noise("echo-ship" if track.ship else "echo", world.player.pos, loud)
        key = id(track.token)
        if key not in self.tracks:
            if track.ship:
                world.events.append("Enemy ship detected")
            elif all(t.ship for t in self.tracks.values()):
                world.events.append("Collision course")
                world.noise("alarm", world.player.pos)
        self.tracks[key] = track
