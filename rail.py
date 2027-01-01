"""The rail gun: hold the mouse button to arm it, let go to fire a heavy slug.

There is no damage number here. A slug is a thing with mass and speed that falls along an orbit like
everything else. Whatever it meets has to take up its momentum: a ship's part pushes back until it is
crushed, and the push goes on into the welds behind it. A rock takes up the slug's energy, at the same
price as from bullets. The longer the gun was armed, the faster the slug, so a slow one can be put
into orbit around a planet. The barrel spreads the recoil over a moment, or it would crush the gun.
"""
import math

import numpy as np

from craft import CONTACT_TIME
from weapons import (MISSILE_SAFE, MISSILE_SIZE, PART_RADIUS, can_fire, closest)

SLUG_MASS, SLUG_SIZE = 0.7, 0.7
TOP_SPEED, ARM_TIME = 600.0, 4.0           # speed out of a fully armed gun, and seconds that takes
LEAST = 0.03                               # let go earlier than this share and nothing is fired
RECOIL_TIME, RELOAD = 0.6, 1.0
MOST, FORGET = 40, 6000.0                  # slugs kept, and how far from the player
STUCK = 6.0                                # slower than this inside a ship, it stays there
ROCK_DENSITY = 0.6                         # see Asteroid.mass
CHIP_PER_ENERGY = 7.5 / 220


class Slug:
    mass, size, hostile = SLUG_MASS, SLUG_SIZE, False
    windage = 0.00012

    def __init__(self, pos, vel, shooter=None):
        self.pos, self.vel, self.radius = pos, vel, SLUG_SIZE
        self.shooter = shooter             # the command module of the ship it is still leaving


def loaded(world, craft, i):
    """The slug that gun i would fire now, and the direction it goes."""
    here = craft.world_parts()[i]
    speed = TOP_SPEED * craft.parts[i].armed
    way = craft.aim - here
    way = way / max(math.hypot(*way), 1e-6)
    muzzle = here + way * 0.8 * craft.scale
    return Slug(muzzle, craft.velocity_at(here) + way * speed * craft.scale, craft.command), way


def disarm(craft):
    for p in craft.parts if craft else ():
        p.armed = 0.0


def fire(world, dt):
    """Arm the guns whose button is held, fire those that were let go, and pass on the recoil."""
    for craft in world.crafts:
        for i, p in enumerate(craft.parts):
            if p.kind != "rail":
                continue
            if p.recoil is not None:
                push, left = p.recoil
                craft.shove(i, push, dt)
                p.recoil = (push, left - dt) if left > dt else None
            if craft.aim is None:
                p.armed = 0.0
            elif p.on and p.cooldown <= 0:
                if craft.slug_count():
                    p.armed = min(1.0, p.armed + dt / ARM_TIME)
                elif not p.warned and craft is world.player:
                    world.events.append("No slugs. A slug store holds 10")
                    world.noise("deny", craft.pos)
                p.warned = True
            elif not p.on:
                p.warned = False
                if p.armed >= LEAST and not can_fire(craft, i):
                    if craft is world.player:
                        world.events.append("Your own ship is in the way of the rail gun")
                        world.noise("deny", craft.pos)
                elif p.armed >= LEAST and craft.take_slug():
                    slug, way = loaded(world, craft, i)
                    slug.hostile = craft is not world.player
                    world.slugs = world.slugs[1 - MOST:] + [slug]
                    world.noise("rail", slug.pos, 0.35 + 0.65 * p.armed)
                    p.recoil = -way * SLUG_MASS * TOP_SPEED * p.armed * craft.scale / RECOIL_TIME, RECOIL_TIME
                    p.cooldown = RELOAD
                p.armed = 0.0


def move(world, dt):
    here = world.player.pos if world.player else None
    for slug in list(world.slugs):
        before = slug.pos
        world.coast(slug, dt)
        slug.radius = slug.size * world.scale(slug.pos)
        body = world.nearest_body(slug.pos)
        if math.hypot(*(slug.pos - body.pos)) < body.radius:
            world.slugs.remove(slug)
            if body.hole:
                body.feed(slug.mass)
            else:
                world.burst(slug.pos, slug.vel * 0, 20)
                world.noise("rock-big", slug.pos)
        elif here is not None and world.distance(slug.pos, here) > FORGET or strike(world, slug, before, dt):
            world.slugs.remove(slug)


def strike(world, slug, before, dt):
    """Meet everything on this step's path, nearest first. Returns whether the slug got stuck."""
    path = slug.pos - before
    for m in world.missiles:
        if m.age > MISSILE_SAFE and closest(m.pos - before, path - m.vel * dt)[0] < slug.radius + MISSILE_SIZE * world.scale(m.pos):
            m.health = 0.0
    met = []
    for a in world.asteroids:
        near, t = closest(a.pos - a.vel * dt - before, path - a.vel * dt)
        if near < a.radius + slug.radius:
            met.append((float(t), a, near))
    for craft in world.crafts:
        gap = math.hypot(*(craft.pos - slug.pos))
        if craft.command is not None and craft.command is slug.shooter:
            if gap > craft.radius + 2 * craft.scale:
                slug.shooter = None                # from now on it can hit its own ship too
            continue
        if gap > craft.radius + math.hypot(*path) + slug.radius:
            continue
        near, t = closest(craft.world_parts() - craft.vel * dt - before, path - craft.vel * dt)
        met += [(float(t[i]), craft, int(i)) for i in np.flatnonzero((near < PART_RADIUS * craft.scale + slug.radius) & craft.solid)]
    for _, thing, detail in sorted(met, key=lambda hit: hit[0]):
        if hasattr(thing, "parts"):
            if through_part(world, slug, thing, detail):
                return True
        elif thing in world.asteroids:
            through_rock(world, slug, thing, detail)
    return False


def through_part(world, slug, craft, i):
    """The part pushes back until the slug moves along with it, or until it is crushed."""
    scale, spot = craft.scale, craft.world_parts()[i]
    rel = (slug.vel - craft.velocity_at(spot)) / scale
    speed = math.hypot(*rel)
    if speed < STUCK:
        return True
    to_stop = speed * slug.mass * craft.mass / (slug.mass + craft.mass)
    push = rel / speed * min(to_stop, 1.05 * craft.withstands(i, rel) * CONTACT_TIME)
    slug.vel = slug.vel - push / slug.mass * scale
    craft.hit(i, push * scale)
    world.burst(spot, craft.vel, 8)
    world.noise("clank", spot)
    return False


def through_rock(world, slug, rock, near):
    """The slug sweeps up the rock in front of it, and the energy that costs goes into breaking the rock."""
    scale = world.scale(rock.pos)
    rel = (slug.vel - rock.vel) / scale
    chord = 2 * math.sqrt(max(0.0, rock.radius ** 2 - min(near, rock.radius) ** 2)) / scale
    swept = min(rock.mass, ROCK_DENSITY * 2 * slug.size * chord)
    after = rel * slug.mass / (slug.mass + swept)
    lost = 0.5 * slug.mass * float(rel @ rel - after @ after)
    slug.vel = slug.vel - (rel - after) * scale
    rock.vel = rock.vel + (rel - after) * slug.mass / rock.mass * scale
    pulverise(world, rock, lost * CHIP_PER_ENERGY * rock.porous, rel)


def pulverise(world, rock, amount, push):
    """What is left over after breaking a rock goes on to break the pieces."""
    needed = (1 - rock.damage) * rock.toughness
    pieces = world.wear_down(rock, amount, push)
    for piece in pieces:
        pulverise(world, piece, (amount - needed) / len(pieces), push)
