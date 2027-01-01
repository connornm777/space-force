"""The tractor beam: pulls an asteroid, ship or piece of wreckage in, or holds it where it is.

Holding the click pulls what the mouse is on up to the ship. After that the beam holds it in place beside the ship, so
the mouse is free for other weapons. A click somewhere else throws it there, and a right click lets it go. Unlike a chain the beam grips the whole thing, so it
strains no welds, and it can push as well as pull. The ship is pushed back just as hard: heavy things move it more
than it moves them.
"""
import math

import numpy as np

import weapons

REACH = 200.0                        # how far it can catch something; it loses its grip a little further out
GRIP = 1.15
BIGGEST, HEAVIEST = 7.5, 600.0        # size and mass of the most it can get hold of: any rock or small ship, no giant beasts
STRENGTH = 600.0                     # hardest push or pull of one beam
SPEED, BRAKE = 35.0, 1.5             # how fast things are pulled in, and how gently they are stopped at the ship
DT = 1 / 60
HUGE = "Far too big for the tractor beam"
ROOM = 2.0                           # gap left between the ship and what it has pulled in
THROW, IMPULSE, THROW_COST = 70.0, 800.0, 10.0       # speed of what it throws, the most push one beam gives it, and the charge
SWING = 2.5                          # how fast it is brought around to the side it is thrown from, in radians per second
STEADY = 2.0                         # how quickly something held is brought back to its place
PULL_POWER, HOLD_POWER = 12.0, 6.0   # battery use of one beam per second


class Beam:
    def __init__(self, thing):
        self.thing = thing           # an asteroid, or a part of a ship or wreck
        self.pos, self.radius = None, 0.0
        self.place = None            # where it is held, as seen from the ship; None while only pulled
        self.pulling = False
        self.target = None           # the point it is about to be thrown at
        self.effort = 0.0            # share of the beam's strength in use

    def body(self, world, owner=None):
        """The asteroid or ship it holds, or None if that is gone."""
        if self.thing in world.asteroids:
            return self.thing
        return next((c for c in world.crafts if self.thing in c.parts and c is not (owner or world.player) and c.anchor is None), None)


def beams(craft):
    return [p for p in craft.parts if p.kind == "tractor"] if craft else []


def too_big(body):
    return body.size > BIGGEST or body.mass > HEAVIEST


def pick(world, point, big=False):
    """What a beam aimed at this point would catch, or with `big` the thing there that is too big for it."""
    craft, best, found = world.player, 0.0, None
    things = [(a, a) for a in world.asteroids] + [(c, c.command or c.parts[0]) for c in world.crafts
                                                 if c is not craft and c.anchor is None and c.parts]
    for body, thing in things:
        off = math.hypot(*(body.pos - point)) - body.radius - world.pick_radius
        if off < best and too_big(body) == big and in_reach(world, craft, body, REACH):
            best, found = off, thing
    return found


def in_reach(world, craft, body, reach):
    middle = (craft.pos + body.pos) / 2
    return math.hypot(*(body.pos - craft.pos)) - body.radius < reach and world.altitude(middle, world.nearest_body(middle)) > 0


def refuse(world, why):
    world.events.append(why)
    world.noise("deny", world.player.pos)


def why_not(world):
    if world.player.charge() < 1:
        return "The tractor beam needs battery charge"


def hold(world, point):
    """The right button: let go of what is being held, or hold what the mouse is on where it is."""
    craft = world.player
    if not beams(craft):
        return
    if world.tractor:
        world.tractor = None
        world.noise("field-off", craft.pos)
        return
    why = why_not(world)
    thing = None if why else pick(world, point)
    if thing is None:
        refuse(world, why or (HUGE if pick(world, point, big=True) else f"Nothing there to hold within {REACH:.0f}"))
        return
    world.noise("field-on", craft.pos)
    world.tractor = beam = Beam(thing)
    beam.place = beam.body(world).pos - craft.pos


def push(beam, craft, body, want, most):
    """Give the body the velocity `want` as seen from the ship, as far as this much impulse can."""
    beam.pos, beam.radius = body.pos, body.radius
    impulse = (want - (body.vel - craft.vel)) / (1 / body.mass + 1 / craft.mass)
    size = math.hypot(*impulse)
    beam.effort = min(1.0, size / most)
    impulse = impulse * min(1.0, most / max(size, 1e-6))
    body.vel = body.vel + impulse / body.mass
    craft.vel = craft.vel - impulse / craft.mass


def together(craft, body):
    """The velocity that the ship and what it holds have as a pair. Swinging it around does not change that."""
    return (craft.vel * craft.mass + body.vel * body.mass) / (craft.mass + body.mass)


def launch(world, craft, body, aim, speed, base, recoil=True):
    """Throw the body at a point, at this speed on top of the velocity `base`."""
    way = aim - body.pos
    before, body.vel = body.vel, base + way / max(math.hypot(*way), 1e-6) * speed
    if recoil:
        craft.vel = craft.vel - (body.vel - before) * body.mass / craft.mass
    world.noise("throw", body.pos)


def throw(world, craft, beam, body, count):
    """Throw what is held at the target point, once the ship is not in the way. Returns whether it is gone."""
    shared = 1 / (1 / body.mass + 1 / craft.mass)
    speed = min(THROW * shared, IMPULSE * count) / body.mass       # they fly apart, the lighter one faster
    track = world.radar.pick(beam.target, world.pick_radius)
    thing = track.thing if track and track.thing is not body and track.thing is not craft else None
    aim = weapons.intercept(world, body.pos, together(craft, body), thing, speed) if thing else None
    aim = beam.target if aim is None else aim
    way, rel = aim - body.pos, body.pos - craft.pos
    way = way / max(math.hypot(*way), 1e-6)
    ahead = -float(rel @ way)
    if ahead > 0 and math.hypot(*(rel + way * ahead)) < craft.radius + body.radius + 1:
        want = math.atan2(*(aim - craft.pos)[::-1])
        now = math.atan2(*beam.place[::-1])
        off = (want - now + math.pi) % (2 * math.pi) - math.pi
        now += max(-SWING * DT, min(SWING * DT, off))
        reach = max(math.hypot(*beam.place), craft.radius + body.radius + ROOM)
        beam.place = reach * np.array([math.cos(now), math.sin(now)])
        return False
    if craft.draw_power(THROW_COST) < 1:
        refuse(world, "Not enough charge to throw it")
        beam.target = None
        return False
    launch(world, craft, body, aim, speed, together(craft, body))
    return True


def update(world, dt):
    craft = world.player
    parts = beams(craft)
    if not parts:
        world.tractor = None
        return
    on = any(p.on for p in parts) and craft.aim is not None
    pressed = on and not parts[0].warned
    for p in parts:
        p.warned = on
    beam = world.tractor
    body = beam.body(world) if beam else None
    if pressed and body is not None and beam.place is not None:
        beam.pulling = math.hypot(*(craft.aim - body.pos)) < body.radius + world.pick_radius
        if not beam.pulling:
            beam.target = craft.aim
    if on and beam is None and (pressed or not world.threw):
        why = why_not(world)
        thing = None if why else pick(world, craft.aim)
        if thing is not None:
            beam = world.tractor = Beam(thing)
            beam.pulling, body = True, beam.body(world)
            world.noise("field-on", craft.pos)
        elif pressed and (why or pick(world, craft.aim, big=True)):
            refuse(world, why or HUGE)
    world.threw = world.threw and on
    if beam is None:
        return
    if body is None or not in_reach(world, craft, body, REACH * GRIP):
        world.tractor = None
        return
    beam.pulling = beam.pulling and on
    if craft.draw_power((PULL_POWER if beam.pulling else HOLD_POWER) * len(parts) * dt) < 1:
        world.tractor = None
        refuse(world, "Battery empty, the tractor beam let go")
        return
    rel = body.pos - craft.pos
    if beam.pulling or beam.place is None:
        beam.place = rel             # it will be held wherever it has been pulled to
    if beam.target is not None and throw(world, craft, beam, body, len(parts)):
        world.tractor, world.threw = None, True
        return
    if beam.pulling:
        dist = max(math.hypot(*rel), 1e-6)
        gap = dist - body.radius - craft.radius - ROOM
        want = -rel / dist * max(-SPEED, min(SPEED, BRAKE * gap))
    else:
        want = (STEADY if beam.target is None else 3 * STEADY) * (beam.place - rel)
        want = want * min(1.0, SPEED / max(math.hypot(*want), 1e-6))
    push(beam, craft, body, want, STRENGTH * len(parts) * dt)
