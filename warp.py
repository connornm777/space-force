"""The warp drive (beta): opens a wormhole that the ship has to fly through.

The pilot picks the far end, on the radar or the map, and then the near end, close to the ship. The near
end drifts along with the ship, so it only takes a short burn to reach it. Whoever flies into it comes out of the
far end with the velocity they had. But the wormhole is tied to the drive that made it: if the ship is not
through when it closes, it takes the ship with it. There is no calling it off.
"""
import math

import numpy as np

POWER = 50.0                         # battery charge it takes to open one
FORMING, OPEN_TIME = 1.0, 15.0       # seconds until it can be entered, and then until it collapses
SHORTEST = 100.0                     # least distance from the ship to the far end
REACH = 120.0                        # how far from the ship the near end can be put
MOUTH, ROOM = 9.0, 3.0               # its radius, and the least room it leaves around the ship
CLEAR = 5.0                          # gap needed to the ground at both ends, and to the ship at the near one
SLOW = 8.0                           # a ship slower than this is standing or hovering, so the near end stays put
FLING = 14.0                         # speed at which the pieces of a destroyed ship fly apart


def drive(craft):
    return craft and next((p for p in craft.parts if p.kind == "warp"), None)


def mouth_radius(craft):
    return max(MOUTH, craft.radius + ROOM)


class Wormhole:
    def __init__(self, craft, near, far):
        self.pos, self.vel = np.array(near, float), craft.vel.copy()       # the near end
        self.far = np.array(far, float)
        self.radius = mouth_radius(craft)
        self.fixed = craft.landed or math.hypot(*craft.vel) < SLOW
        self.age = 0.0

    @property
    def open(self):
        return self.age >= FORMING

    @property
    def left(self):
        """Seconds until it collapses."""
        return max(0.0, FORMING + OPEN_TIME - self.age)

    def size(self):
        """Radius as drawn: it grows, then shivers more and more towards the end."""
        fear = 1 - self.left / OPEN_TIME
        return self.radius * min(1.0, self.age / FORMING) * (1 + 0.08 * max(0.0, fear) ** 2 * math.sin(self.age * 30))


def problem(world):
    """Why no wormhole can be opened now, or None."""
    craft = world.player
    if world.warp:
        return "There is already a wormhole. Fly through it"
    if world.curved:
        return "The warp drive does not work in curved space"
    if not craft.batteries:
        return "The warp drive needs a battery"
    if craft.charge() < POWER:
        return f"A wormhole takes {POWER:.0f} battery charge, you have {craft.charge():.0f}"


def in_ground(world, place, radius):
    return next((f"Too close to {b.name}" for b in world.bodies
                 if math.hypot(*(place - b.pos)) < b.radius + radius + CLEAR), None)


def bad_exit(world, place):
    """Why the far end cannot be there, or None."""
    craft = world.player
    if math.hypot(*(place - craft.pos)) < SHORTEST:
        return "Too close, pick an exit further away"
    return in_ground(world, place, mouth_radius(craft))


def bad_entrance(world, place):
    craft = world.player
    gap = math.hypot(*(place - craft.pos))
    if gap < craft.radius + mouth_radius(craft) + CLEAR:
        return "Too close to the ship"
    if gap > REACH:
        return "Too far, put the entrance near the ship"
    return in_ground(world, place, mouth_radius(craft))


def start(world, near, far):
    """Open a wormhole. Returns whether that worked."""
    why = problem(world) or bad_exit(world, far) or bad_entrance(world, near)
    if why:
        world.events.append(why)
        world.noise("deny", world.player.pos)
        return False
    world.player.draw_power(POWER)
    world.warp = Wormhole(world.player, near, far)
    world.noise("warp-go", near)
    return True


def update(world, dt):
    hole, craft = world.warp, world.player
    if hole is None:
        return
    if craft is None:
        world.warp = None
        return
    hole.age += dt
    if not hole.fixed:
        world.coast(hole, dt)
        hole.fixed = in_ground(world, hole.pos, hole.radius) is not None      # it does not sink into a planet
    if hole.open and math.hypot(*(craft.pos - hole.pos)) < hole.radius:
        world.warp = None
        come_out(world, craft, hole.far)
    elif not hole.left:
        world.warp = None
        collapse(world, craft)


def come_out(world, craft, place):
    """The ship changes place. Loose things already there are pushed aside."""
    craft.pos, craft.landed = place.copy(), False
    for thing in [*world.asteroids, *(c for c in world.crafts if c is not craft)]:
        rel = thing.pos - craft.pos
        gap, room = math.hypot(*rel), thing.radius + craft.radius + 1
        if gap < room:
            thing.pos = craft.pos + (rel / gap if gap > 1e-6 else np.array([1.0, 0.0])) * room
    world.targeting = None
    world.noise("warp-out", craft.pos)
    world.events.append("Through the wormhole")


def collapse(world, craft):
    """Every weld goes at once, and the command module with them."""
    middle = craft.pos
    world.events.append("The wormhole collapsed and tore your ship apart")
    world.noise("warp-out", middle)
    world.blasts.append([middle, 0.0])
    for piece in world.break_up(craft, [craft.parts.index(craft.command)], range(len(craft.joints))):
        out = piece.pos - middle
        piece.vel = piece.vel + out / max(math.hypot(*out), 1e-6) * FLING
