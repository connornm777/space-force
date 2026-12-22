"""Bombs: pushed out gently, they burst into a cloud of particles a moment later.

Every particle carries momentum, so a cloud that washes over a ship both damages
and pushes it. Armor stands up to many bombs, which makes a plate at the back of
a ship and a supply of bombs into an engine, as in a nuclear pulse rocket.
"""
import math
import random

import numpy as np

from weapons import PART_RADIUS, Bullet, closest

EJECT_SPEED, BOMB_MASS, RELOAD = 6.0, 0.5, 0.5
FUSE = 1.5                         # seconds from release to explosion
PARTICLES, PARTICLE_SPEED, PARTICLE_LIFE = 220, 200.0, 0.9
PARTICLE_MASS, PARTICLE_DAMAGE = 0.036, 0.1
FLASH = 7.0                        # size of the drawn fireball


class Bomb:
    def __init__(self, pos, vel, owner):
        self.pos, self.vel, self.age = pos, vel, 0.0
        self.owner = owner         # the command module of the ship that dropped it


def drop(world, craft, key):
    """Release one bomb. Bays that share a key take turns."""
    bays = [i for i, p in enumerate(craft.parts) if p.kind == "bomb" and key in p.keys]
    loaded = [i for i in bays if craft.parts[i].bombs > 1 - 1e-6]
    ready = [i for i in loaded if craft.parts[i].cooldown <= 0]
    if not ready:
        world.events.append("Bomb bay reloading" if loaded else "Out of bombs")
        world.noise("deny", craft.pos)
        return
    i = min(ready, key=lambda i: (-craft.parts[i].bombs, craft.parts[i].cooldown))
    part = craft.parts[i]
    part.bombs, part.cooldown = max(0.0, part.bombs - 1), RELOAD
    way = craft.rotation() @ np.array(part.facing, float)
    pos = craft.world_parts()[i]
    world.bombs.append(Bomb(pos, craft.velocity_at(pos) + way * EJECT_SPEED, craft.command))
    craft.hit(i, -way * EJECT_SPEED * BOMB_MASS)
    world.noise("drop", pos)


def move(world, dt):
    for bomb in list(world.bombs):
        bomb.age += dt
        before = bomb.pos
        world.coast(bomb, dt)
        body = world.nearest_body(bomb.pos)
        inside = math.hypot(*(bomb.pos - body.pos)) < body.radius
        if inside and body.hole:
            world.bombs.remove(bomb)
        elif inside or bomb.age > FUSE or touches(world, bomb, before, dt):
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
