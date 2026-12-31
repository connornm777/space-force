"""Radar: always on, and sees much further than the pilot does.

It follows every asteroid, ship and piece of wreckage in range, and planets do not get in its way. Guns
are told where to aim at what it follows, and missiles can lock on to it. It also works out which
rocks are going to hit the ship if both keep going as they are, and in how many seconds.
"""
import math

import numpy as np

LOOK_STEPS = 120           # how far ahead radar looks for collisions, in steps of World.look_step seconds
LOOK_RANGE = 600.0         # and for things up to this far away
NEAR_MISS = 2.0            # passing this close counts as a hit
CHECK = 0.5                # seconds between looks


def token(thing):
    """Something that stays the same object when a ship loses parts and is rebuilt."""
    return (getattr(thing, "command", None) or thing.parts[0]) if hasattr(thing, "parts") else thing


class Contact:
    """A guess at where something is, from its position and speed when last observed. Missiles steer by these."""

    def __init__(self, thing):
        self.token = token(thing)
        self.pos, self.vel, self.radius = thing.pos.copy(), thing.vel.copy(), thing.radius
        self.size = thing.size
        self.anchored = getattr(thing, "anchor", None) is not None
        self.ship = bool(getattr(thing, "command", None))
        self.age = 0.0


class Track:
    """Something radar is following."""

    def __init__(self, thing):
        self.token, self.thing = token(thing), thing
        self.impact = None                         # seconds until it hits the player, if it is going to
        self.way = []                              # and how it comes in, as places relative to the player

    @property
    def ship(self):
        return bool(getattr(self.thing, "command", None))


def collisions(world, things, margin=NEAR_MISS, ways=None):
    """Which of these will hit the player if nobody uses an engine: {id: seconds from now}.
    The way each of those comes in, as seen from the player, goes into `ways`."""
    player = world.player
    if player is None or not things:
        return {}
    everything = [player, *things]
    pos, vel = np.array([t.pos for t in everything]), np.array([t.vel for t in everything])
    reach = np.array([t.size for t in things]) + player.size + margin
    open_, found = np.ones(len(things), bool), {}
    step, seen = world.look_step, [pos[1:] - pos[0]]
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
        seen.append(pos[1:] - pos[0])
        for k in np.flatnonzero(open_ & (near < reach)):
            found[id(things[k])] = (n + t[k]) * step
            open_[k] = False
            if ways is not None:
                ways[id(things[k])] = [s[k] for s in seen]
        if not open_.any():
            break
    return found


class Radar:
    def __init__(self):
        self.tracks = {}       # by id of the token
        self.slugs = []        # (slug, seconds, way) of those that are going to hit
        self.check = 0.0

    def pick(self, aim, reach):
        """The tracked thing nearest to a point, within reach of it. Ships come before rocks."""
        def off(t):
            return max(0.0, math.hypot(*(t.thing.pos - aim)) - t.thing.radius)
        near = [t for t in self.tracks.values() if off(t) < reach]
        return min(near, key=lambda t: (not t.ship, off(t)), default=None)

    def update(self, world, dt):
        """Follow everything in range, also ships that were rebuilt because they lost parts."""
        if world.player is None:
            self.tracks, self.slugs = {}, []
            return
        here, tracks = world.player.pos, {}
        for thing in world.asteroids + world.crafts:
            if thing is world.player or world.distance(here, thing.pos) > world.radar_range:
                continue
            key = id(token(thing))
            track = tracks[key] = self.tracks.get(key) or Track(thing)
            track.thing = thing
            if track.ship and key not in self.tracks:
                world.noise("contact", here)
        self.tracks = tracks
        self.check -= dt
        if self.check <= 0:
            self.check = CHECK
            loose = [t for t in tracks.values() if not t.ship and world.distance(here, t.thing.pos) < LOOK_RANGE
                     and not getattr(t.thing, "whale", None)]
            slugs = [s for s in world.slugs if s.shooter is not world.player.command]
            ways = {}
            found = collisions(world, [t.thing for t in loose] + slugs, ways=ways)
            for t in tracks.values():
                t.impact, t.way = found.get(id(t.thing)), ways.get(id(t.thing), [])
            self.slugs = [(s, found[id(s)], ways[id(s)]) for s in slugs if id(s) in found]
        self.slugs = [entry for entry in self.slugs if entry[0] in world.slugs]
