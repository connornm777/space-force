"""Flying saucers: hostile ships that ignore inertia and carry a tractor beam. They grab asteroids and throw them
at the player, or pull the player in while their gun fires. Some leave the player alone and go for the cows
and people on the ground instead, see herd.py.

A saucer is not built from parts the way ships are, even though it has some inside. Nothing can be shot off it and its gun
fires in all directions. It cracks more and more, and then breaks all at once."""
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
LIFT_FROM, CRUISE = 26.0, 60.0       # height above the ground while abducting, and on the way there
ROOM, LIFT_WAIT = 3, 3.0             # how many fit in one saucer, and seconds between them
HULL = 2.7                           # damage that breaks one, in ordinary parts: about 19 bullets
TORN, WORST, SPARE = 0.9, 2.0, 0.25  # what an impact costs for each part that it would tear off a ship, the most at once, and seconds before the next
AWAY = 450.0                         # a full saucer has got away at this height


class Pilot:
    """What a saucer is up to. It sits on the saucer's command module."""

    def __init__(self, rustler=False):
        self.rustler = rustler       # whether it is after cows and people
        self.angle, self.way = random.uniform(0, 2 * math.pi), random.choice((-1, 1))
        self.turn_in, self.wait = random.uniform(1, 3), FIRST_GRAB
        self.beam, self.time = None, 0.0


class Shell:
    """The health of one saucer. It owns the craft: all damage comes here, see World.hurt and World.break_up."""
    whole = True                     # a hit counts the same wherever it lands, and only once however many parts it touches

    def __init__(self):
        self.health, self.hit_at = HULL, -math.inf

    @property
    def hurt(self):
        return 1 - max(0.0, self.health) / HULL

    def wear(self, world, craft, amount, torn=False):
        """With `torn`, the amount is how many parts an impact would have torn off. That can go on for several steps."""
        if torn:
            if world.time - self.hit_at < SPARE:
                return
            self.hit_at, amount = world.time, min(WORST, TORN * amount)
        self.health -= amount
        if self.health > 0:
            return
        craft.owner = None
        for p in craft.world_parts():
            world.blasts.append([p, random.uniform(0, 0.15)])
            world.burst(p, craft.vel, 12)
        world.break_up(craft, range(len(craft.parts)), ())


def board(craft, pilot, owner):
    """Make a saucer out of this craft."""
    craft.command.saucer, craft.owner = pilot, owner
    craft.solid[:] = True            # shots do not pass over any of it


def steer(world, c, target, dt):
    pilot = c.command.saucer
    for p in c.parts:
        p.charge, p.ammo = p.type.charge, p.type.ammo
    if pilot.rustler and (world.herd is None or not tractor.beams(c) or not world.herd.animals):
        pilot.rustler, pilot.beam = False, None
    if pilot.rustler:
        rustle(world, c, pilot, dt)
        if c not in world.crafts:
            return
    else:
        fly(world, c, pilot, target, dt)
    rel = target.pos - c.pos
    dist = max(math.hypot(*rel), 1e-6)
    lead = rel + (target.vel - c.vel) * dist / weapons.BULLET_SPEED
    way = math.atan2(lead[1], lead[0]) + 0.13 * math.sin(world.time * 1.7 + pilot.angle)
    c.aim = c.pos + dist * np.array([math.cos(way), math.sin(way)])
    for p in c.parts:
        reach, burst = (0.5 * GUN_REACH, 0.5) if pilot.rustler else (GUN_REACH, 1.2)
        p.on = p.kind == "gun" and dist < reach and world.time % 6.0 < burst and pilot.beam is None      # it would hit its own rock
    if not pilot.rustler:
        use_beam(world, c, pilot, target, dt)


def rustle(world, c, pilot, dt):
    """Fly low over somebody, lift them on board, and leave when full."""
    herd, planet = world.herd, world.herd.planet
    rel = c.pos - planet.pos
    r = math.hypot(*rel)
    up, height = rel / r, r - planet.radius
    side = np.array([-up[1], up[0]])
    pilot.wait -= dt
    load = herd.carried(c.command)
    lifting = next((a for a in load if a.lifted), None)
    prey = lifting or (herd.nearest(c.pos) if len(load) < ROOM else None)
    if prey is None:                              # full, or nobody left to take
        want = up * HURRY
        if height > AWAY:
            herd.carry_off(c.command)
            world.crafts.remove(c)
            world.events.append("A saucer got away with its catch" if load else "A saucer left")
            return
    else:
        gap = ((prey.angle - math.atan2(up[1], up[0]) + math.pi) % (2 * math.pi) - math.pi) * planet.radius
        goal = LIFT_FROM if abs(gap) < 40 else CRUISE
        want = side * np.clip(1.5 * gap, -HURRY, HURRY) + up * np.clip(1.5 * (goal - height), -SPEED, HURRY)
        if height > 3 * CRUISE:
            want = want + up * np.clip(goal - height, -HURRY, 0)
        if lifting is None and pilot.wait <= 0 and abs(gap) < 5 and height < LIFT_FROM + 8:
            prey.saucer, prey.fall = c.command, 0.0
            pilot.wait, lifting = 60.0, prey
            world.noise("field-on", c.pos)
            world.noise("moo" if prey.kind == "cow" else "help", prey.pos)
    if lifting is None:
        pilot.beam, pilot.wait = None, min(pilot.wait, LIFT_WAIT)
    else:
        if pilot.beam is None or pilot.beam.thing is not lifting:
            pilot.beam = tractor.Beam(lifting)
        pilot.beam.pos, pilot.beam.radius, pilot.beam.effort, pilot.beam.pulling = lifting.pos, 1.6, 1.0, True
    push_to(world, c, want, dt)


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
    push_to(world, c, want, dt)


def push_to(world, c, want, dt):
    """Change to this velocity as fast as a saucer can, and stay level: flat over the ground when it is low."""
    change = want - c.vel - world.gravity(c.pos[None])[0] * dt
    c.vel = c.vel + change * min(1.0, THRUST * dt / max(math.hypot(*change), 1e-6))
    body = world.nearest_body(c.pos)
    up = c.pos - body.pos
    flat = math.atan2(-up[0], up[1]) if world.altitude(c.pos, body) < 2 * CRUISE else 0.0
    level = (flat - c.angle + math.pi) % (2 * math.pi) - math.pi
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
    rocks = [a for a in world.asteroids if a.radius < BIGGEST and a not in taken and not a.whale
             and math.hypot(*(a.pos - c.pos)) < REACH]
    reachable = math.hypot(*(target.pos - c.pos)) < REACH and not target.droplet and not target.landed
    if rocks and (random.random() < ROCK_SHARE or not reachable):
        return min(rocks, key=lambda a: math.hypot(*(a.pos - c.pos)))
    return target.command if reachable else None
