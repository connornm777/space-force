"""The warp drive (beta): wraps the ship in a bubble of bent space that races off the way the nose points.

It takes a few seconds to charge, and gets faster the longer it runs. In the bubble the engines, weapons and gravity do nothing: the
pilot can only bend the course a little, and that takes a moment to have any effect. Shutting it down takes a while
too, and the ship keeps going meanwhile. Afterwards it has the speed it had before. Whatever the bubble
touches destroys the ship, and is not harmed itself.
"""
import math

import numpy as np

CHARGE_TIME, CHARGE_COST = 3.0, 30.0        # seconds before it goes, and the battery charge that takes
DRAIN = 8.0                                 # battery charge per second while it runs
SLOWEST, START, FASTEST, SPEED_UP = 60.0, 300.0, 900.0, 40.0       # speeds, and how much it gains per second
SPOOL = 1.0                                 # seconds from SLOWEST to START
STOP_TIME = 2.5                             # seconds it takes to shut down
TURN, LAG = 0.21, 0.9                       # most radians per second it can turn, and seconds until a turn takes hold
GAP = 1.0                                   # room between the ship and the edge of the bubble
LOOK = 4.0                                  # seconds ahead that it warns of things in the way


def drive(craft):
    return craft and next((p for p in craft.parts if p.kind == "drive"), None)


def problem(world):
    """Why the drive cannot be started now, or None."""
    craft = world.player
    if world.curved:
        return "The warp drive does not work in curved space"
    if craft.landed:
        return "Take off before you warp"
    if not craft.batteries:
        return "The warp drive needs a battery"
    if craft.charge() < CHARGE_COST + DRAIN:
        return f"The warp drive needs {CHARGE_COST + DRAIN:.0f} battery charge, you have {craft.charge():.0f}"


def switch(world):
    """The drive's key went down: start it, call it off, or shut it down."""
    craft, warp = world.player, world.warp
    if warp is None:
        why = problem(world)
        if why:
            world.events.append(why)
            world.noise("deny", craft.pos)
        else:
            world.warp = Warp()
    elif not warp.running:
        world.warp = None
        world.events.append("Warp called off")
    else:
        warp.stop(world)


class Warp:
    def __init__(self):
        self.charged = 0.0            # seconds of charging done
        self.running = False
        self.speed, self.way, self.bend = 0.0, None, 0.0     # bend: how fast the course turns now
        self.before = None            # the ship's velocity when it started
        self.stopping = None          # seconds until it has shut down
        self.threats, self.names = {}, {}     # what it is about to hit: {id: seconds from now}

    @property
    def danger(self):
        """Seconds until it hits something, or None."""
        return min(self.threats.values(), default=None)

    def strength(self):
        """How strongly space is bent, from 0 to 1."""
        if not self.running:
            return 0.5 * (self.charged / CHARGE_TIME) ** 2
        return 1.0 if self.stopping is None else 0.3 + 0.7 * self.stopping / STOP_TIME

    def stop(self, world):
        if self.stopping is None:
            self.stopping, self.top = STOP_TIME, self.speed
            world.events.append("Shutting the warp drive down")

    def begin(self, world):
        craft = world.player
        self.running, self.speed, self.before = True, SLOWEST, craft.vel.copy()
        self.way = np.array([-math.sin(craft.angle), math.cos(craft.angle)])
        world.targeting = None
        for p in craft.parts:
            p.firing, p.armed = 0.0, 0.0
            if p.kind == "field":
                p.on = False
        world.noise("warp-go", craft.pos)

    def end(self, world):
        craft = world.player
        craft.vel, craft.spin, world.warp = self.before, 0.0, None
        world.noise("warp-end", craft.pos)
        world.events.append("Out of warp")

    def update(self, world, dt):
        craft = world.player
        if craft is None:
            world.warp = None
        elif not self.running:
            self.charged += dt
            if not drive(craft) or craft.landed or craft.draw_power(CHARGE_COST / CHARGE_TIME * dt) < 0.99:
                world.warp = None
                world.events.append("The warp drive went out")
                world.noise("deny", craft.pos)
            elif self.charged >= CHARGE_TIME:
                self.begin(world)
        else:
            self.move(world, craft, dt)

    def move(self, world, craft, dt):
        if not drive(craft) or craft.draw_power(DRAIN * dt) < 0.99:
            self.stop(world)
        if self.stopping is None:
            gain = (START - SLOWEST) / SPOOL if self.speed < START else SPEED_UP
            self.speed = min(FASTEST, self.speed + gain * dt)
        else:
            self.stopping -= dt
            self.speed = SLOWEST + (self.top - SLOWEST) * max(0.0, self.stopping / STOP_TIME)
        self.bend += (world.steer * TURN - self.bend) * dt / LAG
        c, s = math.cos(self.bend * dt), math.sin(self.bend * dt)
        self.way = np.array([c * self.way[0] - s * self.way[1], s * self.way[0] + c * self.way[1]])
        craft.angle, craft.spin = math.atan2(self.way[1], self.way[0]) - math.pi / 2, self.bend
        craft.vel = self.way * self.speed          # radar and hostile ships go by this
        self.threats = self.look(world, craft)
        nearest = min(self.threats, key=self.threats.get, default=None)
        hit = self.names[nearest] if nearest and self.threats[nearest] <= dt else None
        craft.pos = craft.pos + craft.vel * dt
        if hit:
            world.warp = None
            world.events.append(f"Hit {hit} at warp speed")
            world.break_up(craft, range(len(craft.parts)), ())
        elif self.stopping is not None and self.stopping <= 0:
            self.end(world)

    def obstacles(self, world):
        """Everything it can run into, as (thing, its name, its velocity, its radius)."""
        still = np.zeros(2)
        yield from ((b, b.name, still, b.radius) for b in world.bodies)
        yield from ((a, "an asteroid", a.vel, a.radius) for a in world.asteroids)
        yield from ((c, "a ship" if c.command else "wreckage", c.vel, c.radius) for c in world.crafts if c is not world.player)
        yield from ((m, "a missile", m.vel, 0.5) for m in world.missiles)
        yield from ((s, "a slug", s.vel, s.radius) for s in world.slugs)

    def look(self, world, craft):
        """What is in the way if it holds this course: {id: seconds until the bubble touches it}."""
        things = list(self.obstacles(world))
        rel = np.array([t[0].pos for t in things]) - craft.pos
        path = np.array([t[2] for t in things]) - craft.vel
        reach = np.array([t[3] for t in things]) + craft.radius + GAP
        # the times when the distance equals the reach solve a quadratic
        a, b, c = (path ** 2).sum(1), (rel * path).sum(1), (rel ** 2).sum(1) - reach ** 2
        inside = b ** 2 - a * c
        when = np.where(c <= 0, 0.0, (-b - np.sqrt(np.maximum(inside, 0))) / np.maximum(a, 1e-9))
        hits = (c <= 0) | (inside > 0) & (b < 0) & (when < LOOK)
        self.names = {id(t[0]): t[1] for t, hit in zip(things, hits) if hit}
        return {id(t[0]): float(s) for t, s, hit in zip(things, when, hits) if hit}
