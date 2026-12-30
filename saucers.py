"""Flying saucers: hostile ships that ignore inertia and carry a tractor beam. They grab asteroids and throw them
at the player, or pull the player in while their gun fires."""
import math
import random

import numpy as np

import tractor
import weapons

DISTANCE, REACH = 95.0, 130.0        # how far from the player they hover, and how far their beam reaches
SPEED, HURRY, THRUST = 40.0, 90.0, 45.0      # speed near the player and far away, and acceleration
FIRST_GRAB, GRAB_WAIT = 4.0, 6.5     # seconds before the first use of the beam, and between uses
ROCK_SHARE = 0.7                     # how often they take a rock when there is one
BIGGEST = 3.5                        # radius of the biggest rock they take
AIM_TIME, GIVE_UP = 1.8, 6.0         # they hold a rock at least this long, which is the warning, and give up after the second
PULL_TIME, PULL = 3.0, 330.0         # how long and how hard they pull on the player
THROW = 40.0
GUN_REACH = 230.0


class Pilot:
    """What a saucer is up to. It sits on the saucer's command module."""

    def __init__(self):
        self.angle, self.way = random.uniform(0, 2 * math.pi), random.choice((-1, 1))
        self.turn_in, self.wait = random.uniform(1, 3), FIRST_GRAB
        self.beam, self.time = None, 0.0


def steer(world, c, target, dt):
    pilot = c.command.saucer
    for p in c.parts:
        p.charge, p.ammo = p.type.charge, p.type.ammo
    fly(world, c, pilot, target, dt)
    rel = target.pos - c.pos
    dist = max(math.hypot(*rel), 1e-6)
    lead = rel + (target.vel - c.vel) * dist / weapons.BULLET_SPEED
    way = math.atan2(lead[1], lead[0]) + 0.13 * math.sin(world.time * 1.7 + pilot.angle)
    c.aim = c.pos + dist * np.array([math.cos(way), math.sin(way)])
    for p in c.parts:
        p.on = p.kind == "gun" and dist < GUN_REACH and world.time % 6.0 < 1.2 and pilot.beam is None      # it would hit its own rock
    use_beam(world, c, pilot, target, dt)


def fly(world, c, pilot, target, dt):
    """Hover around the player, changing direction without warning."""
    pilot.turn_in -= dt
    if pilot.turn_in <= 0:
        pilot.turn_in, pilot.way = random.uniform(1.2, 3.5), -pilot.way
        pilot.angle += random.uniform(-0.8, 0.8)
    pilot.angle += 0.35 * pilot.way * dt
    goal = target.pos + DISTANCE * np.array([math.cos(pilot.angle), math.sin(pilot.angle)]) - c.pos
    far = math.hypot(*goal)
    want = target.vel + goal / max(far, 1e-6) * min(HURRY if far > 200 else SPEED, 0.9 * far)
    body = world.nearest_body(c.pos)
    if world.altitude(c.pos, body) < world.low_height:
        up = c.pos - body.pos
        want = target.vel * 0.5 + up / math.hypot(*up) * SPEED
    change = want - c.vel - world.gravity(c.pos[None])[0] * dt
    c.vel = c.vel + change * min(1.0, THRUST * dt / max(math.hypot(*change), 1e-6))
    level = (-c.angle + math.pi) % (2 * math.pi) - math.pi
    c.spin += (3.0 * level - c.spin) * min(1.0, 4 * dt)


def use_beam(world, c, pilot, target, dt):
    if not tractor.beams(c):
        pilot.beam = None
        return
    pilot.wait -= dt
    if pilot.beam is None:
        if pilot.wait <= 0:
            thing = choose(world, c, target)
            if thing is not None:
                pilot.beam, pilot.time = tractor.Beam(thing), 0.0
                world.noise("field-on", c.pos)
        return
    beam, pilot.time = pilot.beam, pilot.time + dt
    body = beam.body(world, c)
    done = body is None or math.hypot(*(body.pos - c.pos)) > 1.3 * REACH + body.radius or world.warp is not None and body is target
    if not done and body is target:
        gap = c.pos - body.pos
        far = max(math.hypot(*gap), 1e-6)
        beam.pos, beam.radius, beam.effort = body.pos, body.radius, 1.0
        if float((body.vel - c.vel) @ gap) / far < min(25.0, far - c.radius - body.radius - 12):
            body.vel = body.vel + gap / far * PULL / body.mass * dt
        beam.pulling, done = True, pilot.time > PULL_TIME
    elif not done:
        toward = target.pos - c.pos
        toward = toward / max(math.hypot(*toward), 1e-6)
        rel = body.pos - c.pos
        place = toward * (c.radius + body.radius + 4)
        tractor.push(beam, c, body, np.clip(3 * (place - rel), -40, 40), 1200.0 * dt)
        beam.pulling = math.hypot(*(place - rel)) > 8
        if pilot.time > AIM_TIME and not beam.pulling:
            aim = weapons.intercept(world, body.pos, c.vel, target, THROW)
            if aim is not None:
                tractor.launch(world, c, body, aim, THROW, c.vel, recoil=False)      # saucers do not care about inertia
                done = True
        done = done or pilot.time > GIVE_UP
    if done:
        pilot.beam, pilot.wait = None, GRAB_WAIT * random.uniform(0.7, 1.3)


def choose(world, c, target):
    """A rock to throw, or the player."""
    taken = [p.saucer.beam.thing for o in world.crafts for p in o.parts if p.saucer and p.saucer.beam]
    if world.tractor:
        taken.append(world.tractor.thing)
    rocks = [a for a in world.asteroids if a.radius < BIGGEST and a not in taken and not a.squid
             and math.hypot(*(a.pos - c.pos)) < REACH]
    reachable = math.hypot(*(target.pos - c.pos)) < REACH and not target.droplet and not target.landed
    if rocks and (random.random() < ROCK_SHARE or not reachable):
        return min(rocks, key=lambda a: math.hypot(*(a.pos - c.pos)))
    return target.command if reachable else None
