"""Bombs. Pressing the key lights one, letting go pushes it out gently, and when the
fuse runs out it bursts into a cloud of particles, whether or not it was let go.

Every particle carries momentum, so a cloud that washes over a ship both damages
and pushes it. Armor stands up to many bombs, which makes a plate at the back of
a ship and a supply of bombs into an engine, as in a nuclear pulse rocket.
"""
import math
import random

import numpy as np

from weapons import PART_RADIUS, Bullet, closest

EJECT_SPEED, BOMB_MASS, RELOAD = 6.0, 0.5, 0.5
FUSE = 5.0                         # seconds from lighting to explosion
SLOW, FAST = 1.5, 14.0             # flashes per second when lit, and at the end
PARTICLES, PARTICLE_SPEED, PARTICLE_LIFE = 220, 200.0, 0.9
PARTICLE_MASS, PARTICLE_DAMAGE = 0.036, 0.1
FLASH = 7.0                        # size of the drawn fireball


class Bomb:
    """Lit, and burning down. It stays in its bay for as long as the key is held."""

    def __init__(self, craft, bay, key):
        self.bay, self.key = bay, key      # the part it sits in, and the key holding it there
        self.owner = craft.command         # the ship it came from, which it can pass through
        self.age = 0.0
        self.follow(craft)

    def follow(self, craft):
        self.pos = craft.world_parts()[craft.parts.index(self.bay)]
        self.vel = craft.velocity_at(self.pos)

    @property
    def flashes(self):
        """How many times it has flashed so far. The rate climbs from SLOW to FAST."""
        return SLOW * self.age + (FAST - SLOW) * self.age ** 3 / (3 * FUSE ** 2)


def light(world, craft, key, any_bay=False):
    """Light one bomb. Bays that share a key take turns."""
    bays = [p for p in craft.parts if p.kind == "bomb" and (any_bay or key in p.keys)]
    loaded = [p for p in bays if p.bombs > 1 - 1e-6]
    ready = [p for p in loaded if p.cooldown <= 0]
    if not ready:
        world.events.append("Bomb bay reloading" if loaded else "Out of bombs")
        world.noise("deny", craft.pos)
        return
    bay = min(ready, key=lambda p: (-p.bombs, p.cooldown))
    bay.bombs, bay.cooldown = max(0.0, bay.bombs - 1), RELOAD
    world.bombs.append(Bomb(craft, bay, key))
    world.noise("tick", craft.pos)


def release(world, key=None):
    """Let go of the bombs held by this key, or of all of them."""
    for bomb in world.bombs:
        craft = carrier(world, bomb)
        if craft and key in (None, bomb.key):
            way = craft.rotation() @ np.array(bomb.bay.facing, float)
            bomb.follow(craft)
            bomb.vel = bomb.vel + way * EJECT_SPEED
            craft.hit(craft.parts.index(bomb.bay), -way * EJECT_SPEED * BOMB_MASS)
            bomb.bay = None
            world.noise("drop", bomb.pos)


def carrier(world, bomb):
    """The ship, or piece of one, still holding the bomb."""
    return bomb.bay and next((c for c in world.crafts if bomb.bay in c.parts), None)


def move(world, dt):
    for bomb in list(world.bombs):
        flashes = int(bomb.flashes)
        bomb.age += dt
        if int(bomb.flashes) > flashes:
            world.noise("tick", bomb.pos)
        before, inside = bomb.pos, False
        craft = carrier(world, bomb)
        if craft:
            bomb.follow(craft)
        else:
            bomb.bay = None                # its bay is gone, so it floats free
            world.coast(bomb, dt)
            body = world.nearest_body(bomb.pos)
            inside = math.hypot(*(bomb.pos - body.pos)) < body.radius
            if inside and body.hole:
                world.bombs.remove(bomb)
                continue
        if inside or bomb.age > FUSE or not craft and touches(world, bomb, before, dt):
            world.bombs.remove(bomb)
            explode(world, before if inside else bomb.pos, bomb.vel)


def touches(world, bomb, before, dt):
    """Whether it met a rock or another ship. It passes through the ship that dropped it."""
    path = bomb.pos - before
    for a in world.asteroids:
        if closest(a.pos - before, path - a.vel * dt)[0] < a.radius + 0.3:
            return True
    for craft in world.crafts:
        if craft.command is bomb.owner or math.hypot(*(craft.pos - before)) > craft.radius + 5:
            continue
        if (closest(craft.world_parts() - before, path - craft.vel * dt)[0] < PART_RADIUS + 0.3).any():
            return True
    return False


def explode(world, pos, vel):
    world.blasts.append([pos, 0.0])
    world.noise("boom", pos)
    turn = random.uniform(0, 2 * math.pi)
    for k in range(PARTICLES):
        a = turn + 2 * math.pi * k / PARTICLES
        speed = PARTICLE_SPEED * random.uniform(0.6, 1.4)
        world.bullets.append(Bullet(pos, vel + speed * np.array([math.cos(a), math.sin(a)]), None,
                                    PARTICLE_LIFE * random.uniform(0.5, 1), PARTICLE_DAMAGE, PARTICLE_MASS,
                                    PARTICLE_SPEED))
