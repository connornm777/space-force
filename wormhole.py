"""Wormholes, placed with two clicks: first the far end, then the near end.

Whatever flies into one end leaves the other, in both directions: ships, rocks and shots. It keeps its speed as seen
from the end it went through. The near end sucks in whatever is around it, and the far one pushes it away. An end placed
on a planet, star or black hole sits on its surface, and throws whatever comes out of it straight at it. Elsewhere an
end falls along an orbit. When the wormhole closes, it cuts away everything that is inside either end. Nothing else is harmed.
"""
import math

import numpy as np

from radar import token

POWER = 50.0                         # battery charge it takes to open one
APART = 60.0                         # the ends cannot be closer together than this
FORMING, OPEN_TIME = 0.5, 15.0       # seconds until things can pass, and until it closes
MOUTH, ROOM = 9.0, 3.0               # radius of the ends, and the least room they leave around the ship
PULL, REACH = 45.0, 100.0            # how hard the ends pull or push close by, and up to how far away
OWN_SHARE, OWN_REACH = 0.15, 30.0    # the ship that opened it feels less of that, and only close by, so that it can stay out
SLAM = 110.0                         # least speed at which things are thrown at a planet
STANDING = 8.0                       # a ship slower than this is standing or hovering, so ends close by stay put as well
SNAP = 90.0                          # a click this close to a hostile ship can mean that ship
CLOSE_BY = 800.0                     # ends up to this far from the ship move along with it


def generator(craft):
    return craft and next((p for p in craft.parts if p.kind == "wormhole"), None)


def mouth_radius(craft):
    return max(MOUTH, craft.radius + ROOM)


class End:
    """One end. It sits on a body, stays where it is, or falls along an orbit."""

    def __init__(self, world, pos, vel, radius):
        self.pos, self.radius, self.vel = np.array(pos, float), radius, vel       # no velocity: it stays put
        self.fixed = vel is None
        if self.fixed:
            self.vel = np.zeros(2)
        self.body, self.out = None, None
        self.settle(world)

    def settle(self, world):
        """Sit down on a body that it touches."""
        for b in world.bodies:
            rel = self.pos - b.pos
            dist = math.hypot(*rel)
            if dist < b.radius + self.radius + 1:
                if dist < 1:                       # its very middle: take the side facing the ship
                    rel = world.player.pos - b.pos if world.player else np.array([0.0, 1.0])
                self.body, self.out = b, rel / math.hypot(*rel)
                self.pos, self.vel = self.spot(), np.zeros(2)

    def spot(self):
        return self.body.pos + self.out * (self.body.radius + self.radius + 1)

    def drift(self, world, dt):
        if self.body:                              # black holes may move and grow
            new = self.spot()
            self.vel, self.pos = (new - self.pos) / dt, new
        elif not self.fixed:
            world.coast(self, dt)
            self.settle(world)


class Wormhole:
    def __init__(self, near, far):
        self.near, self.far, self.radius = near, far, near.radius
        self.age = 0.0               # seconds since it opened
        self.passed = set()          # things that came through and are still in the end they came out of

    @property
    def ends(self):
        return self.near, self.far

    @property
    def open(self):
        return self.age >= FORMING

    @property
    def left(self):
        """Seconds until it closes."""
        return FORMING + OPEN_TIME - self.age

    def size(self):
        """Radius as drawn: it grows at first, and shivers more and more towards the end."""
        fear = max(0.0, 1 - self.left / OPEN_TIME)
        return self.radius * min(1.0, 0.25 + self.age / FORMING) * (1 + 0.08 * fear ** 2 * math.sin(self.age * 30))


def problem(world):
    """Why no wormhole can be opened now, or None."""
    craft = world.player
    if world.wormhole:
        return "One wormhole at a time"
    if world.curved:
        return "Wormholes do not work in curved space"
    if not craft.batteries:
        return "The wormhole generator needs a battery"
    if craft.charge() < POWER:
        return f"A wormhole takes {POWER:.0f} battery charge, you have {craft.charge():.0f}"


def motion(world, pos):
    """The velocity of an end placed there, or None if it stays put."""
    craft = world.player
    if math.hypot(*(pos - craft.pos)) < CLOSE_BY:
        return None if craft.landed or math.hypot(*craft.vel) < STANDING else craft.vel.copy()
    return world.orbit_at(pos)


def click(world):
    """The pilot clicked with the generator selected."""
    craft = world.player
    radius, why = mouth_radius(craft), problem(world)
    if why is None and world.placing is None:
        world.placing = End(world, craft.aim, motion(world, craft.aim), radius)
        world.noise("lock", craft.pos)
        return
    if why is None:
        target = world.radar.pick(craft.aim, world.pick_radius)
        if target and target.ship and world.distance(target.thing.pos, craft.aim) < SNAP:        # on top of a ship, moving along with it
            near = End(world, target.thing.pos, target.thing.vel.copy(), radius)
        else:
            near = End(world, craft.aim, motion(world, craft.aim), radius)
        if math.hypot(*(near.pos - world.placing.pos)) < APART:
            why = "The ends have to be further apart"
    if why:
        world.events.append(why)
        world.noise("deny", craft.pos)
        return
    craft.draw_power(POWER)
    world.wormhole, world.placing = Wormhole(near, world.placing), None
    world.noise("hole-go", near.pos)
    world.seed_rocks(world.wormhole.far.pos)


def update(world, dt):
    gun = generator(world.player)
    if gun is None:
        world.placing = None
    elif gun.on and not gun.warned and world.player.aim is not None:
        gun.warned = True                          # once for each press
        click(world)
    elif not gun.on:
        gun.warned = False
    if world.placing:
        world.placing.drift(world, dt)
    hole = world.wormhole
    if hole is None:
        return
    hole.age += dt
    for end in hole.ends:
        end.drift(world, dt)
    if hole.left <= 0:
        world.wormhole = None
        close(world, hole)
    elif hole.open:
        blow(world, hole, dt)
        carry(world, hole)


def loose(world, hole):
    """Everything that can go through."""
    crafts = [c for c in world.crafts if c.anchor is None and c.radius <= hole.radius]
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
                if there.body:                     # it comes out facing the ground
                    speed = math.hypot(*vel)
                    vel = -there.out * (speed if thing is world.player else max(speed, SLAM))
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
    if craft.droplet:
        return []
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
