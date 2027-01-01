"""The warp drive: a bubble of bent space that carries the ship wherever the pilot clicks, for a few seconds.

It has to warm up first. In the bubble the ship flies towards the point that was clicked, and engines, weapons and gravity do
nothing, and no sunlight gets in to charge the batteries. The bubble carries the ship along straight lines, but the drive has to drag it round every turn, and the welds
feel that: too sharp for the speed, and they snap. It protects nobody either: whatever the bubble touches destroys
the ship, and is not harmed itself. When it bursts, the ship has the speed it had before.
"""
import math

import numpy as np

import harpoon
import rail

COST = 150.0                       # battery charge to blow the bubble
WARM_UP, LASTS = 1.2, 40.0         # seconds
ACCELERATION, BRAKES, TOP_SPEED = 2000.0, 5000.0, 2100.0          # close to planets, stars and black holes
DEEP_SPEED = 60000.0               # and far from all of them: it can cross the room around it ROOMY times per second
ROOMY = 4.0
CROWDED = 750.0                    # above this speed no new asteroids turn up, the pilot could not see them coming
GAIN = 3.0                         # each second it can also gain this share of the speed it already has
EAGER = 2.5                        # how hard it turns towards a point off its path
HURRY = 5.0                        # and how late it slows down for one ahead
NOSE_RATE = 5.0                    # radians per second
WHIP = 0.2                         # once one weld snaps, the jolt takes every other one that carried this much
FELT = 0.04                        # share of the pull in a turn that reaches the welds
GAP = 1.0                          # room between the ship and the edge of the bubble
LOOK = 1.5                         # seconds ahead that it warns of things in the way


def drive(craft):
    return craft and next((p for p in craft.parts if p.kind == "warpdrive"), None)


def problem(world):
    """Why the drive cannot be started now, or None."""
    craft = world.player
    if craft.landed:
        return "Take off before you warp"
    if not craft.batteries:
        return "The warp drive needs a battery"
    if craft.charge() < COST:
        return f"The warp drive needs {COST:.0f} battery charge, you have {craft.charge():.0f}"
    touching = next((name for name, seconds in look(world, craft) if seconds == 0), None)
    if touching:
        return f"Too close to {touching} to warp"


def top_speed(world, pos):
    """The emptier space is, the faster the bubble can go. It only goes that fast to places far away."""
    gap = min((math.hypot(*(pos - b.pos)) - b.radius for b in world.bodies), default=math.inf)
    return max(TOP_SPEED, min(DEEP_SPEED, ROOMY * gap))


def stop_short(world, body, start):
    """A place next to a planet, on the side that the ship comes from."""
    rel = start - body.pos
    return body.pos + rel / max(math.hypot(*rel), 1e-6) * (1.8 * body.radius + 300)


def refuse(world, why):
    world.events.append(why)
    world.noise("deny", world.player.pos)


def switch(world):
    """The drive's key went down: start warming up, or call it off, or burst the bubble early."""
    craft = world.player
    if world.warp:
        if world.warp.warming > 0:
            world.warp = world.course = None
            world.events.append("Warp called off")
        else:
            world.warp.end(world)
        return
    why = problem(world)
    if why:
        refuse(world, why)
        return
    harpoon.release(world)
    world.tractor = None
    rail.disarm(craft)
    world.warp, world.course, world.targeting = Warp(craft), None, None
    world.noise("warp-warm", craft.pos)


class Warp:
    def __init__(self, craft):
        self.warming, self.left = WARM_UP, LASTS
        self.before = None         # the velocity it had outside the bubble
        self.ahead = None          # the last clicked place that it was flying straight at
        self.heading, self.turning = 0.0, 0.0      # which way it flies, and how fast that changes
        self.safe = {1: math.pi, -1: math.pi}      # the widest turn to the left (1) and right (-1) that the welds survive
        self.torn = False          # whether a turn has broken anything yet
        self.danger = None         # (name, seconds from now) of what it is about to hit

    def strength(self):
        """How strongly space is bent, from 0 to 1."""
        if self.warming > 0:
            return 0.45 * (1 - self.warming / WARM_UP)
        return min(1.0, 0.45 + (LASTS - self.left) / 0.5, max(0.0, self.left) / 0.3)

    def end(self, world):
        world.warp = world.course = None
        world.player.vel = self.before
        world.noise("warp-end", world.player.pos)

    def warm(self, world, craft, dt):
        """The ship still flies as usual while the drive warms up, and the pilot can already click a place."""
        if not drive(craft):
            world.warp = world.course = None
            return
        self.warming -= dt
        if self.warming > 0:
            return
        why = problem(world)
        if why:
            world.warp = world.course = None
            refuse(world, why)
            return
        craft.draw_power(COST)
        rail.disarm(craft)
        for p in craft.parts:
            p.firing = 0.0
            p.on = False
        self.warming, self.before, craft.vel = 0.0, craft.vel.copy(), np.zeros(2)
        self.heading = self.bearing(craft, world.course.pos) if world.course else craft.angle + math.pi / 2
        world.noise("warp-go", craft.pos)

    def bearing(self, craft, place):
        rel = place - craft.pos
        return math.atan2(rel[1], rel[0])

    def off(self, craft, place):
        """How far it has to turn to fly to this place, left is positive."""
        return wrap(self.bearing(craft, place) - self.heading)

    def move(self, world, craft, dt):
        """Moves the player's ship on by dt, in place of Craft.step."""
        self.left -= dt
        if self.left <= 0 or not drive(craft):
            self.end(world)
            return
        craft.age += dt
        craft.spin, craft.landed = 0.0, False
        craft.impact[:] = 0
        self.steer(craft, world.course, dt, top_speed(world, craft.pos))
        snapped = self.strain(craft)
        self.danger = min(look(world, craft), key=lambda hit: hit[1], default=None)
        craft.pos = craft.pos + craft.vel * dt
        if self.danger and self.danger[1] <= dt:
            world.warp = world.course = None
            world.events.append(f"Hit {self.danger[0]} at warp speed")
            world.break_up(craft, range(len(craft.parts)), ())
        elif len(snapped):
            self.tear(world, craft, snapped)

    def tear(self, world, craft, snapped):
        """Welds gave way. The rest has to carry the load, so more can go while the turn lasts. What comes off
        falls out of the bubble."""
        if not self.torn:
            world.events.append("That turn was too sharp for the ship")
        self.torn = True
        world.noise("snap", craft.pos)
        for piece in world.break_up(craft, (), snapped):
            if piece is not world.player:
                piece.vel = self.before + np.random.uniform(-6, 6, 2)
        if world.player and not drive(world.player):
            self.end(world)

    def steer(self, craft, course, dt, top=TOP_SPEED):
        """Turns towards the place that was clicked, harder the further that is off its path. It flies
        slower to places close by."""
        speed, want, turn = math.hypot(*craft.vel), 0.0, 0.0
        if course:
            dist = math.hypot(*(course.pos - craft.pos))
            off = abs(self.off(craft, course.pos))
            self.ahead = course if off < 0.5 else self.ahead
            course.passed |= self.ahead is course and off > 1.5       # going too fast to stop there: no turning back
            want = min(top, HURRY * dist, max(0.9 * dist, min(TOP_SPEED, math.sqrt(1.6 * BRAKES * dist)))) if dist > 1 and not course.passed else 0.0
            if speed < 1 and dist > 1 and not course.passed:
                self.heading, self.turning = self.bearing(craft, course.pos), 0.0
            turn = EAGER * self.off(craft, course.pos) if dist > 3 and not course.passed else 0.0
        self.turning += (turn - self.turning) * min(1.0, dt / 0.12)
        self.heading += self.turning * dt
        speed = min(want, speed + (ACCELERATION + GAIN * speed) * dt) if want > speed else max(want, speed - (BRAKES + 2 * HURRY * speed) * dt)
        craft.vel = speed * np.array([math.cos(self.heading), math.sin(self.heading)])
        nose = wrap(self.heading - math.pi / 2 - craft.angle)
        craft.angle += max(-NOSE_RATE * dt, min(NOSE_RATE * dt, nose))

    def strain(self, craft):
        """Puts the load of the turn on the welds. Returns the ones that snap."""
        speed = math.hypot(*craft.vel)
        way = craft.rotation().T @ np.array([-math.sin(self.heading), math.cos(self.heading)])
        for side in (1, -1):
            self.safe[side] = min(math.pi, 1 / max(1e-6, EAGER * speed * turn_load(craft, side * way)))
        craft.stress = turn_loads(craft, way * speed * self.turning)
        if craft.stress.max(initial=0.0) <= 1:
            return ()
        return np.flatnonzero(craft.stress > WHIP)


def wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi


def turn_loads(craft, pull):
    """Load on each weld while the drive pulls the ship sideways with this acceleration (ship directions)."""
    force = np.zeros((len(craft.parts), 2))
    force[craft.parts.index(drive(craft))] = np.asarray(pull) * craft.mass * FELT
    return craft.weld_loads(force, np.zeros(len(craft.parts)))


def turn_load(craft, way):
    return float(turn_loads(craft, way).max(initial=0.0))


def safe_rate(craft):
    """The fastest turn that this ship survives at top speed near a planet, in degrees per second. For the hangar."""
    return math.degrees(1 / max(1e-6, TOP_SPEED * max(turn_load(craft, (1, 0)), turn_load(craft, (-1, 0)))))


def obstacles(world):
    """Everything the bubble can run into, as (thing, its name, its velocity, its radius)."""
    still = np.zeros(2)
    yield from ((b, b.name, still, b.radius) for b in world.bodies)
    yield from ((a, "an asteroid", a.vel, a.radius) for a in world.asteroids)
    yield from ((c, "a ship" if c.command else "wreckage", c.vel, c.radius) for c in world.crafts if c is not world.player)
    yield from ((m, "a missile", m.vel, 0.5) for m in world.missiles)
    yield from ((s, "a slug", s.vel, s.radius) for s in world.slugs)


def look(world, craft):
    """What is in the way if the ship keeps going like this: [(name, seconds until the bubble touches it)]."""
    things = list(obstacles(world))
    rel = np.array([t[0].pos for t in things]) - craft.pos
    path = np.array([t[2] for t in things]) - craft.vel
    reach = np.array([t[3] for t in things]) + craft.radius + GAP
    # the times when the distance equals the reach solve a quadratic
    a, b, c = (path ** 2).sum(1), (rel * path).sum(1), (rel ** 2).sum(1) - reach ** 2
    inside = b ** 2 - a * c
    when = np.where(c <= 0, 0.0, (-b - np.sqrt(np.maximum(inside, 0))) / np.maximum(a, 1e-9))
    hits = (c <= 0) | (inside > 0) & (b < 0) & (when < LOOK)
    return [(t[1], float(s)) for t, s, hit in zip(things, when, hits) if hit]
