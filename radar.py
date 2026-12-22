"""Radar: a pulse spreads out from the ship, and each thing it meets sends an echo back.

Nothing shows on the minimap until its echo has made the trip home, so far
objects appear later, and a mark shows where the object was when it was hit.
Planets hide what is behind them. Black holes swallow the pulse and stay silent.
"""
import math

import numpy as np

RANGE = 600.0
SPEED = 450.0
RECHARGE = 0.8
BLIP_LIFE = 5.0
SURFACE_STEP = 15.0        # spacing of echoes along a planet's surface


def hides(body, a, b):
    """True if the body sits on the straight line from a to b."""
    path, rel = b - a, body.pos - a
    t = max(0.0, min(1.0, float(rel @ path) / max(float(path @ path), 1e-9)))
    return math.hypot(*(rel - t * path)) < body.radius * 0.999


class Radar:
    def __init__(self):
        self.pulses = []       # dicts: origin, radius, seen, surface
        self.echoes = []       # [position, size, distance travelled so far, is it a ship]
        self.blips = []        # [position, size, age, is it a ship]
        self.wait = 0.0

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
        self.pulses.append({"origin": origin, "radius": 0.0, "seen": {}, "surface": surface})

    def update(self, world, dt):
        self.wait -= dt
        for pulse in self.pulses:
            pulse["radius"] += SPEED * dt
            while pulse["surface"] and pulse["surface"][0][0] <= pulse["radius"]:
                self.echoes.append([pulse["surface"].pop(0)[1], 0.0, 0.0, False])
            targets = [(a, a.radius) for a in world.asteroids]
            targets += [(c, c.radius) for c in world.crafts if c is not world.player]
            for thing, size in targets:
                if id(thing) in pulse["seen"]:
                    continue
                if math.hypot(*(thing.pos - pulse["origin"])) - size <= pulse["radius"]:
                    pulse["seen"][id(thing)] = thing
                    if not any(hides(b, pulse["origin"], thing.pos) for b in world.bodies):
                        self.echoes.append([thing.pos.copy(), size, 0.0, bool(getattr(thing, "command", None))])
        self.pulses = [p for p in self.pulses if p["radius"] < RANGE]

        for blip in self.blips:
            blip[2] += dt
        self.blips = [b for b in self.blips if b[2] < BLIP_LIFE]
        if world.player is None:
            return
        travelling = []
        for echo in self.echoes:
            echo[2] += SPEED * dt
            if echo[2] >= math.hypot(*(echo[0] - world.player.pos)):
                self.blips.append([echo[0], echo[1], 0.0, echo[3]])
            else:
                travelling.append(echo)
        self.echoes = travelling
