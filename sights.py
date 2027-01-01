"""Smart targeting: where to point a weapon so that its shot meets what the pilot is aiming at.

The mark is worked out from where the ship and the target are and how fast they move now. A shot at the mark hits,
unless the target or the ship changes course before it gets there. The weapon itself still fires exactly at the mouse.
"""
import math

import rail
import weapons
from radar import token

EVERY = 0.08                         # seconds between calculations; the mark moves along with the target meanwhile
LIFE = {"gun": weapons.BULLET_LIFE, "rail": weapons.BULLET_LIFE, "plasma": weapons.PLASMA_LIFE}
SPEED = {"gun": weapons.BULLET_SPEED, "rail": rail.TOP_SPEED, "plasma": weapons.PLASMA_SPEED}
ORDER = ("rail", "gun", "plasma", "missile", "harpoon", "tractor", "laser")      # which one counts in a mixed group


def kind_of(kinds):
    """The weapon that a group of these kinds is aimed as."""
    return next((k for k in ORDER if k in kinds), None)


class Sight:
    def __init__(self):
        self.target, self.kind = None, None      # what is aimed at, as radar.token
        self.thing = None
        self.offset = None                       # from the target to the mark
        self.wait = 0.0

    @property
    def mark(self):
        return None if self.offset is None else self.thing.pos + self.offset

    def clear(self):
        self.target = self.thing = self.offset = None

    def update(self, world, kind, key, aim, reach, dt):
        """Aim weapons of this kind in the group `key`; the mouse is at `aim` and picks things within `reach` of it."""
        craft = world.player
        guns = [i for i, p in enumerate(craft.parts) if p.kind == kind and key in p.keys] if craft and kind in SPEED else []
        if kind == "rail":                       # only once it is fully armed
            guns = [i for i in guns if craft.parts[i].armed >= 1]
        if not guns:
            self.clear()
            return
        track = self.choose(world, aim, reach)
        if track is None:
            self.clear()
            return
        self.wait -= dt
        if track.token is not self.target or kind != self.kind or self.wait <= 0:
            self.wait = EVERY
            here = craft.world_parts()[guns[0]]
            spot = weapons.intercept(world, here, craft.velocity_at(here), track.thing, SPEED[kind] * craft.scale, LIFE[kind])
            self.offset = None if spot is None else spot - track.thing.pos
        self.target, self.thing, self.kind = track.token, track.thing, kind

    def choose(self, world, aim, reach):
        """What the mouse is near. Going from a target to its mark does not lose it."""
        now = world.radar.tracks.get(id(self.target)) if self.target is not None else None
        if now and self.offset is not None:
            along = max(0.0, min(1.0, float((aim - now.thing.pos) @ self.offset) / max(float(self.offset @ self.offset), 1e-9)))
            if along > 0.25 and math.hypot(*(aim - now.thing.pos - along * self.offset)) < 0.6 * reach:
                return now
        return world.radar.pick(aim, reach)
