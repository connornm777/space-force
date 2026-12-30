"""The tractor beam: pulls an asteroid, ship or piece of wreckage in, or holds it where it is.

Holding the click pulls what the mouse is on up to the ship. A right click holds it in place beside the ship until
the next right click, so the mouse is free for other weapons. Unlike a chain the beam grips the whole thing, so it
strains no welds, and it can push as well as pull. The ship is pushed back just as hard: heavy things move it more
than it moves them.
"""
import math

import numpy as np

REACH = 200.0                        # how far it can catch something; it loses its grip a little further out
GRIP = 1.15
STRENGTH = 600.0                     # hardest push or pull of one beam
SPEED, BRAKE = 35.0, 1.5             # how fast things are pulled in, and how gently they are stopped at the ship
ROOM = 2.0                           # gap left between the ship and what it has pulled in
STEADY = 2.0                         # how quickly something held is brought back to its place
PULL_POWER, HOLD_POWER = 12.0, 6.0   # battery use of one beam per second


class Beam:
    def __init__(self, thing):
        self.thing = thing           # an asteroid, or a part of a ship or wreck
        self.pos, self.radius = None, 0.0
        self.place = None            # where it is held, as seen from the ship; None while only pulled
        self.pulling = False
        self.effort = 0.0            # share of the beam's strength in use

    def body(self, world):
        """The asteroid or ship it holds, or None if that is gone."""
        if self.thing in world.asteroids:
            return self.thing
        return next((c for c in world.crafts if self.thing in c.parts and c is not world.player and c.anchor is None), None)


def beams(craft):
    return [p for p in craft.parts if p.kind == "tractor"] if craft else []


def pick(world, point):
    """What a beam aimed at this point would catch."""
    craft, best, found = world.player, 0.0, None
    things = [(a, a) for a in world.asteroids] + [(c, c.command or c.parts[0]) for c in world.crafts
                                                 if c is not craft and c.anchor is None and c.parts]
    for body, thing in things:
        off = math.hypot(*(body.pos - point)) - body.radius - world.pick_radius
        if off < best and in_reach(world, craft, body, REACH):
            best, found = off, thing
    return found


def in_reach(world, craft, body, reach):
    middle = (craft.pos + body.pos) / 2
    return math.hypot(*(body.pos - craft.pos)) - body.radius < reach and world.altitude(middle, world.nearest_body(middle)) > 0


def refuse(world, why):
    world.events.append(why)
    world.noise("deny", world.player.pos)


def why_not(world):
    if world.curved:
        return "The tractor beam does not work in curved space"
    if world.player.charge() < 1:
        return "The tractor beam needs battery charge"


def hold(world, point):
    """The right button: hold what the mouse is on in place, or let go of what is being held."""
    craft, beam = world.player, world.tractor
    if not beams(craft):
        return
    if beam and beam.place is not None:
        world.tractor = None
        world.noise("field-off", craft.pos)
        return
    why = why_not(world)
    thing = beam.thing if beam else None if why else pick(world, point)
    if thing is None:
        refuse(world, why or f"Nothing there to hold within {REACH:.0f}")
        return
    if beam is None:
        world.noise("field-on", craft.pos)
    world.tractor = beam = beam or Beam(thing)
    beam.place = beam.body(world).pos - craft.pos


def update(world, dt):
    craft = world.player
    parts = beams(craft)
    if not parts:
        world.tractor = None
        return
    on = any(p.on for p in parts) and craft.aim is not None
    beam = world.tractor
    if on and beam is None:
        why = why_not(world)
        thing = None if why else pick(world, craft.aim)
        if thing is not None:
            beam = world.tractor = Beam(thing)
            world.noise("field-on", craft.pos)
        elif why and not parts[0].warned:
            refuse(world, why)
    for p in parts:
        p.warned = on                # one message for each press
    if beam is None:
        return
    body = beam.body(world)
    if body is None or not on and beam.place is None or not in_reach(world, craft, body, REACH * GRIP):
        world.tractor = None
        return
    if craft.draw_power((PULL_POWER if on else HOLD_POWER) * len(parts) * dt) < 1:
        world.tractor = None
        refuse(world, "Battery empty, the tractor beam let go")
        return
    rel = body.pos - craft.pos
    dist = max(math.hypot(*rel), 1e-6)
    beam.pos, beam.radius, beam.pulling = body.pos, body.radius, on
    if on:
        gap = dist - body.radius - craft.radius - ROOM
        want = -rel / dist * max(-SPEED, min(SPEED, BRAKE * gap))
        if beam.place is not None:
            beam.place = rel         # it is held wherever it has been pulled to
    else:
        want = STEADY * (beam.place - rel)
        want = want * min(1.0, SPEED / max(math.hypot(*want), 1e-6))
    impulse = (want - (body.vel - craft.vel)) / (1 / body.mass + 1 / craft.mass)
    most = STRENGTH * len(parts) * dt
    size = math.hypot(*impulse)
    beam.effort = min(1.0, size / most)
    impulse = impulse * min(1.0, most / max(size, 1e-6))
    body.vel = body.vel + impulse / body.mass
    craft.vel = craft.vel - impulse / craft.mass
