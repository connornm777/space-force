"""Atmospheres. The air is thickest at the ground, gone at TOP, and slows down whatever moves through it."""
import math

import numpy as np

TOP, THINNING = 150.0, 45.0        # height where space begins; height over which the air gets about 3 times thinner
PART_DRAG = 0.022                  # force on a part for each unit of speed squared, at the ground
SHELTERED = 0.12                   # share of that for a part right behind another one
BURN_SPEED, BURN = 55.0, 3e-5      # speed from which rocks burn up, and how quickly
VACUUM = math.exp(-TOP / THINNING)


def density(body, height):
    """1 at the ground of a planet like Home, 0 in space."""
    if not body.air or height >= TOP:
        return 0.0
    return body.air * (math.exp(-max(0.0, height) / THINNING) - VACUUM) / (1 - VACUUM)


def around(world, pos):
    body = world.nearest_body(pos)
    return density(body, math.hypot(pos[0] - body.pos[0], pos[1] - body.pos[1]) - body.radius) if body and body.air else 0.0


def exposure(spots, way):
    """How much of the wind each part gets when moving in direction `way`. The ones in front shelter those behind."""
    along = spots @ way
    aside = spots @ np.array([-way[1], way[0]])
    ahead = along[None] - along[:, None] > 0.4
    in_line = np.abs(aside[None] - aside[:, None]) < 0.6
    return np.where((ahead & in_line).any(1), SHELTERED, 1.0)


def drag(craft, spots, thick):
    """The force of the air on each part."""
    speed = math.hypot(*craft.vel)
    craft.wind = thick * speed ** 2          # for the glow and the sound
    if speed < 0.5:
        return np.zeros_like(spots)
    craft.exposed = exposure(spots, craft.vel / speed)
    arms = spots - craft.pos
    moving = craft.vel + craft.spin * np.stack([-arms[:, 1], arms[:, 0]], -1)
    pace = np.sqrt((moving ** 2).sum(1, keepdims=True))
    return -PART_DRAG * thick * craft.exposed[:, None] * pace * moving


def windage(thing):
    """Deceleration for each unit of speed squared, at the ground, of anything that coasts."""
    if getattr(thing, "exposed", None) is not None:
        return PART_DRAG * float(thing.exposed.sum()) / thing.mass
    return getattr(thing, "windage", 0.0)


def slow(world, thing, dt):
    """Slow down something without engines. Returns how thick the air is there."""
    much = windage(thing)
    thick = around(world, thing.pos) if much else 0.0
    if thick:
        thing.vel = thing.vel / (1 + much * thick * math.hypot(*thing.vel) * dt)
    return thick


def burn(world, rock, dt):
    """Small rocks that come in fast are shooting stars. Returns whether this one is gone."""
    speed = math.hypot(*rock.vel)
    if rock.crumb and around(world, rock.pos) > 0.05:
        world.burst(rock.pos, rock.vel * 0.4, 14)
        return True
    thick = around(world, rock.pos) if speed > BURN_SPEED else 0.0
    if thick * speed < 6 or rock.ice:             # a comet is too big to burn up
        return False
    rock.glow = min(1.0, rock.glow + 5 * dt)
    rock.damage += BURN * thick * speed ** 3 / rock.size * dt
    if world.time * 60 % 3 < 1:
        world.burst(rock.pos, rock.vel * 0.3, 1)
    if rock.damage < 1:
        return False
    world.burst(rock.pos, rock.vel * 0.4, 14)
    return True
