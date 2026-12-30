"""The wormhole generator: a gun that shoots out the two ends of a wormhole.

Hold the mouse button and both ends fly off towards the mouse, one slow and one that gets faster and
faster. Let go and they stop there and open. After that they fall along an orbit like the ship did when it
fired. While the wormhole is open, whatever flies into one end leaves the other, in both directions: ships, rocks
and shots. It keeps its speed as seen from the end it went through.
The near end sucks in whatever is around it, and the far one pushes it away. When the wormhole closes, it
cuts away everything that is inside either end. Nothing else is harmed.
"""
import math

import numpy as np

from radar import token

POWER = 50.0                         # battery charge it takes to fire one
SLOW, FAST, GROWTH = 12.0, 300.0, 0.5       # speed of the slow end, and of the fast one, which grows by this rate per second
LONGEST = 9.0                        # seconds of flight after which they open by themselves
APART = 60.0                         # they do not open closer together than this
FORMING, OPEN_TIME = 0.5, 15.0       # seconds until things can pass, and until it closes
MOUTH, ROOM = 9.0, 3.0               # radius of the ends, and the least room they leave around the ship
PULL, REACH = 45.0, 100.0            # how hard the ends pull or push close by, and up to how far away
OWN_SHARE, OWN_REACH = 0.15, 30.0    # the ship that fired it feels less of that, and only close by, so that it can stay out
STANDING = 8.0                       # a ship slower than this is standing or hovering, so the ends stay put as well
HOP = 40.0                           # longest move of an end between looks at what is in its way


def drive(craft):
    return craft and next((p for p in craft.parts if p.kind == "wormhole"), None)


def mouth_radius(craft):
    return max(MOUTH, craft.radius + ROOM)


class End:
    """One end. `vel` is that of its orbit; while it is being shot out, `Wormhole.fly` moves it on top of that."""

    def __init__(self, pos, vel, fixed):
        self.pos, self.vel, self.fixed = pos, vel, fixed
        self.stopped = False         # it has run into the ground

    def drift(self, world, dt):
        if not self.fixed:
            world.coast(self, dt)

    def meet_ground(self, world, radius):
        """Stop on top of a planet. Returns the black hole it fell into, if any."""
        for b in world.bodies:
            rel = self.pos - b.pos
            dist = math.hypot(*rel)
            if b.hole and dist < b.radius + radius:
                return b
            if not b.hole and dist < b.radius + radius:
                self.pos = b.pos + rel / max(dist, 1e-6) * (b.radius + radius + 1)
                self.vel, self.fixed, self.stopped = np.zeros(2), True, True


class Wormhole:
    def __init__(self, craft, way):
        self.radius, self.way = mouth_radius(craft), way
        fixed = craft.landed or math.hypot(*craft.vel) < STANDING
        vel = np.zeros(2) if fixed else craft.vel
        start = craft.pos + way * (craft.radius + self.radius + 2)
        self.near, self.far = (End(start.copy(), vel.copy(), fixed) for _ in range(2))
        self.flying, self.flown = True, 0.0
        self.age = 0.0               # seconds since it opened
        self.passed = set()          # things that came through and are still in the end they came out of

    @property
    def ends(self):
        return self.near, self.far

    @property
    def open(self):
        return not self.flying and self.age >= FORMING

    @property
    def left(self):
        """Seconds until it closes."""
        return FORMING + OPEN_TIME - self.age

    def size(self):
        """Radius as drawn: small in flight, then it grows, and shivers more and more towards the end."""
        if self.flying:
            return 0.25 * self.radius
        fear = max(0.0, 1 - self.left / OPEN_TIME)
        return self.radius * min(1.0, 0.25 + self.age / FORMING) * (1 + 0.08 * fear ** 2 * math.sin(self.age * 30))

    def apart(self):
        return math.hypot(*(self.far.pos - self.near.pos))

    def fly(self, world, dt):
        """Move both ends on. Returns the black hole that swallowed one of them, if any."""
        self.flown += dt
        for end, speed in ((self.near, SLOW), (self.far, FAST * math.exp(GROWTH * self.flown))):
            if end.stopped:
                continue
            end.drift(world, dt)
            steps = math.ceil(speed * dt / HOP)
            for _ in range(steps):
                end.pos = end.pos + self.way * speed * dt / steps
                hole = end.meet_ground(world, self.radius)
                if hole or end.stopped:
                    break
            if hole:
                return hole


def problem(world):
    """Why no wormhole can be fired now, or None."""
    craft = world.player
    if world.wormhole:
        return "One wormhole at a time"
    if world.curved:
        return "Wormholes do not work in curved space"
    if not craft.batteries:
        return "The wormhole generator needs a battery"
    if craft.charge() < POWER:
        return f"A wormhole takes {POWER:.0f} battery charge, you have {craft.charge():.0f}"


def trigger(world):
    """Fire when the button goes down, and stop the two ends when it is let go."""
    craft, hole = world.player, world.wormhole
    gun = drive(craft)
    if gun and gun.on and not gun.warned and craft.aim is not None:
        gun.warned = True                          # once for each press
        why = problem(world)
        if why:
            world.events.append(why)
            world.noise("deny", craft.pos)
            return
        craft.draw_power(POWER)
        rel = craft.aim - craft.pos
        world.wormhole = Wormhole(craft, rel / max(math.hypot(*rel), 1e-6))
        world.noise("hole-go", craft.pos)
    elif hole and hole.flying and hole.apart() >= APART and \
            (not (gun and gun.on) or hole.far.stopped or hole.flown >= LONGEST):
        hole.flying = False
        world.noise("hole-out", hole.near.pos)
        world.seed_rocks(hole.far.pos)
    if gun and not gun.on:
        gun.warned = False


def update(world, dt):
    if world.player:
        trigger(world)
    elif world.wormhole and world.wormhole.flying:
        world.wormhole = None
    hole = world.wormhole
    if hole is None:
        return
    if hole.flying:
        swallowed = hole.fly(world, dt)
    else:
        hole.age += dt
        for end in hole.ends:
            end.drift(world, dt)
        swallowed = next(filter(None, [end.meet_ground(world, hole.radius) for end in hole.ends]), None)
    if swallowed:
        world.wormhole = None
        world.events.append(f"{swallowed.name} swallowed the wormhole")
    elif hole.left <= 0:
        world.wormhole = None
        close(world, hole)
    elif hole.open:
        blow(world, hole, dt)
        carry(world, hole)


def loose(world, hole):
    """Everything that can go through. A ship in warp is not really there."""
    crafts = [c for c in world.crafts if c.anchor is None and c.radius <= hole.radius and
              not (c is world.player and world.warping)]
    return crafts + world.asteroids + world.missiles + world.slugs + world.bullets


def blow(world, hole, dt):
    """The near end sucks things in and the far end pushes them out, less and less with distance."""
    things = loose(world, hole)
    if not things:
        return
    pos = np.array([t.pos for t in things])
    own = np.array([t is world.player for t in things])
    push = np.zeros_like(pos)
    for end, sign in ((hole.near, -1), (hole.far, 1)):
        rel = pos - end.pos
        dist = np.maximum(np.sqrt((rel ** 2).sum(1)), 1e-6)[:, None]
        push += sign * np.where(own[:, None], OWN_SHARE * (dist < OWN_REACH), 1) * PULL * np.maximum(0, 1 - dist / REACH) ** 2 * np.minimum(1, dist / hole.radius * 2) * rel / dist
    for thing, a in zip(things, push):
        if a.any():
            thing.vel = thing.vel + a * dt


def carry(world, hole):
    """Whatever has come as near to the middle of one end as it will get goes on from the middle of the other."""
    things = loose(world, hole)
    inside = set()
    for thing in things:
        key = id(token(thing)) if hasattr(thing, "parts") else id(thing)
        for here, there in (hole.ends, hole.ends[::-1]):
            rel, vel = thing.pos - here.pos, thing.vel - here.vel
            if rel @ rel >= hole.radius ** 2:
                continue
            inside.add(key)
            if key not in hole.passed and rel @ vel >= 0:
                hole.passed.add(key)
                thing.pos, thing.vel = there.pos + rel, there.vel + vel
                if hasattr(thing, "parts"):
                    come_out(world, thing)
            break
    hole.passed &= inside


def come_out(world, craft):
    """Push aside loose things that are already where a ship appears."""
    craft.landed = False
    for thing in [*world.asteroids, *(c for c in world.crafts if c is not craft and c.anchor is None)]:
        rel = thing.pos - craft.pos
        gap, room = math.hypot(*rel), thing.radius + craft.radius + 1
        if gap < room:
            thing.pos = craft.pos + (rel / gap if gap > 1e-6 else np.array([1.0, 0.0])) * room
    world.noise("hole-out", craft.pos)
    if craft is world.player:
        world.targeting = None
        world.events.append("Through the wormhole")


def caught(craft, hole):
    """The parts of a ship that are inside either end."""
    spots = craft.world_parts()
    return [i for i, p in enumerate(spots) if any(math.hypot(*(p - end.pos)) < hole.radius for end in hole.ends)]


def close(world, hole):
    for end in hole.ends:
        world.noise("hole-out", end.pos)
    for craft in list(world.crafts):
        if min(math.hypot(*(craft.pos - end.pos)) for end in hole.ends) > hole.radius + craft.radius:
            continue
        cut = caught(craft, hole)
        if cut:
            if craft is world.player:
                world.events.append("The wormhole closed on your ship")
            world.break_up(craft, cut, ())
    for a in list(world.asteroids):
        if any(math.hypot(*(a.pos - end.pos)) < hole.radius for end in hole.ends):
            world.shatter(a, a.vel, scores=False)
