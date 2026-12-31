"""An enemy base on the ground, guarded by rail guns.

The buildings are ordinary parts bolted to the planet, see `Part.footing`. The guns work like the
player's own: they take seconds to arm, need a slug store, and fire the same slugs. They aim at where the
ship will be if it keeps going as it is, and stop following it shortly before they fire. So a pilot who
keeps changing course is hard to hit from far away. The planet blocks their view.
"""
import math
import random

import numpy as np

import rail
from craft import Craft, perp
from parts import ENEMY_DIR, Design
from radar import Contact

BUILDINGS = {"control": 0.0, "reactor": 0.042, "depot": -0.042}      # angle from the middle of the base
GUNS = (-0.17, 0.17, -0.85, 0.85)
WARNING_SHOT = 45.0                  # the very first shot is aimed this far off
SCATTER = 0.008                      # typical error of the others, in radians: a wide miss from far away, not up close
REACH = 2400.0                       # how far the guns shoot
FIRST_WAIT, RELOAD = 3.0, 8.0        # seconds before the first gun starts to arm, and between two shots of one gun
LOCK = 1.2                           # seconds before firing that a gun stops following its target
CLEARANCE = 9.0                      # guns do not shoot this close past their own buildings
LOOK = 0.25                          # seconds between corrections of the aim
STEP, STEPS = 0.2, 32                # how the paths of target and slug are worked out
BUILDING_SCORE, GUN_SCORE = 300, 150
NAMES = {"control": "Control centre", "reactor": "Reactor", "depot": "Fuel depot", "cannon": "Rail gun"}


def build(name, body, angle):
    """Stand a building on the surface. Its two lowest rows of parts are held by the ground."""
    parts = Design.load(name, ENEMY_DIR).flight_parts()
    low = min(p.y for p in parts)
    for p in parts:
        p.footing = p.y <= low + 1
    out = np.array([math.cos(angle), math.sin(angle)])
    craft = Craft(parts, (0, 0), angle - math.pi / 2)
    craft.anchor = craft.pos = body.pos + out * (body.radius + 0.5 - craft.r[:, 1].min())
    return craft


class Emplacement:
    """One building or gun, known by its command module, however many parts it loses."""

    def __init__(self, kind, craft, wait=0.0):
        self.kind, self.core, self.pos = kind, craft.command, craft.pos
        self.wait, self.look, self.locked, self.error = wait, 0.0, False, 0.0

    def craft(self, world):
        return next((c for c in world.crafts if c.command is self.core), None)


class Fort:
    def __init__(self, world, body, angle):
        self.body = body
        def add(kind, a, wait=0.0):
            craft = build(kind, body, angle + a)
            world.crafts.append(craft)
            return Emplacement(kind, craft, wait)
        self.buildings = [add(kind, a) for kind, a in BUILDINGS.items()]
        # each gun starts a little later than the one before, so they do not all fire at once
        self.guns = [add("cannon", a, FIRST_WAIT + k * (rail.ARM_TIME + RELOAD) / len(GUNS)) for k, a in enumerate(GUNS)]
        self.warned = self.fired = False

    def update(self, world, dt):
        for group in (self.buildings, self.guns):
            for e in list(group):
                craft = e.craft(world)
                if craft and group is self.guns and not any(p.kind == "rail" for p in craft.parts):
                    e.core.used, craft = True, None            # nothing left to shoot with
                if craft is None:
                    group.remove(e)
                    self.lose(world, e)
        for e in self.guns:
            self.run_gun(world, e, e.craft(world), dt)

    def raze(self, world):
        """Take the buildings away, as if they had been destroyed earlier."""
        cores = [e.core for e in self.buildings]
        world.crafts = [c for c in world.crafts if c.command not in cores]
        self.buildings = []

    def lose(self, world, e):
        world.kills += 1
        world.score += GUN_SCORE if e.kind == "cannon" else BUILDING_SCORE
        world.events.append(f"{NAMES[e.kind]} destroyed")
        world.noise("boom", e.pos)
        if not self.buildings and e.kind != "cannon":
            world.events.append("The base is gone and its guns fall silent")

    def run_gun(self, world, e, craft, dt):
        i = next(k for k, p in enumerate(craft.parts) if p.kind == "rail")
        gun, target = craft.parts[i], world.player
        muzzle = craft.world_parts()[i]
        if target is None or not self.buildings or not craft.slug_count() \
                or not self.sees(muzzle, target.pos) or not self.clear(craft, muzzle, target.pos):
            gun.on, gun.armed, e.locked = False, 0.0, False
            e.wait = max(e.wait, 1.0)
            return
        e.wait -= dt
        if e.wait > 0:
            return
        if gun.armed >= 1:                                     # let go
            gun.on, e.wait, e.locked = False, RELOAD, False
            self.fired = True
            world.noise("incoming", target.pos)
            return
        if not gun.on:
            gun.on, e.error = True, random.gauss(0, SCATTER)
        e.look -= dt
        if not e.locked and (e.look <= 0 or craft.aim is None):
            e.look = LOOK
            left = (1 - gun.armed) * rail.ARM_TIME
            craft.aim = self.lead(world, muzzle, target, left)
            craft.aim = craft.aim + perp(craft.aim - muzzle) * e.error
            if not self.fired:
                way = craft.aim - muzzle
                craft.aim = craft.aim + perp(way / math.hypot(*way)) * WARNING_SHOT
            e.locked = left <= LOCK
        if not self.warned:
            self.warned = True
            world.events.append("Rail guns are aiming at you. Keep changing course")

    def sees(self, muzzle, place):
        """In reach, and not behind the planet."""
        path, rel = place - muzzle, self.body.pos - muzzle
        dist = math.hypot(*path)
        t = max(0.0, min(1.0, float(rel @ path) / max(dist, 1e-6) ** 2))
        return dist < REACH and math.hypot(*(rel - t * path)) > self.body.radius

    def clear(self, craft, muzzle, place):
        """Whether none of the other buildings and guns is in the line of fire."""
        path = place - muzzle
        for e in self.buildings + self.guns:
            if e.core is not craft.command:
                rel = e.pos - muzzle
                t = max(0.0, min(1.0, float(rel @ path) / max(float(path @ path), 1e-6)))
                if math.hypot(*(rel - t * path)) < CLEARANCE:
                    return False
        return True

    def lead(self, world, muzzle, target, wait):
        """Where to aim so that a slug fired in `wait` seconds meets the target, if that uses no engines."""
        ghost = Contact(target)
        if not target.landed:
            for _ in range(int(wait / STEP)):
                world.coast(ghost, STEP)
        path = [ghost.pos]
        for _ in range(STEPS):
            if not target.landed:
                world.coast(ghost, STEP)
            path.append(ghost.pos)
        path = np.array(path)
        aim = path[0]
        for _ in range(4):                                     # shoot, see how far off it passes, correct
            way = aim - muzzle
            slug = rail.Slug(muzzle, way / math.hypot(*way) * rail.TOP_SPEED)
            for k in range(STEPS):
                before = slug.pos
                world.coast(slug, STEP)
                gap, move = path[k] - before, (slug.pos - before) - (path[k + 1] - path[k])
                t = float(gap @ move) / max(float(move @ move), 1e-9)
                if t < 1:                                      # closest here
                    break
            miss = gap - max(t, 0.0) * move
            aim = aim + miss * math.hypot(*way) / max(math.hypot(*(slug.pos - muzzle)), 1.0)
            if math.hypot(*miss) < 0.5:
                break
        return aim

    def sights(self, world):
        """For the screen: (muzzle, aim, how far armed, whether the aim is fixed) of each gun that is arming."""
        out = []
        for e in self.guns:
            craft = e.craft(world)
            for spot, p in zip(craft.world_parts(), craft.parts) if craft and craft.aim is not None else ():
                if p.kind == "rail" and p.armed:
                    out.append((spot, craft.aim, p.armed, e.locked))
        return out

    def nearest(self, world):
        """The building closest to the player, to point the pilot to."""
        here = world.player.pos if world.player else self.body.pos
        return min((e.pos for e in self.buildings), key=lambda p: math.hypot(*(p - here)), default=None)
