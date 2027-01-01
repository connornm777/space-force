"""The flight computer: turns what the pilot wants into a push and a turn.

It only decides how the ship should move. Which engines fire for that is worked out
in Craft.steer_engines, so everything here works for any ship that has engines able to do it.
"""
import math

import numpy as np

from controls import NEEDS, Controls
from craft import TURN_SPEED, perp
from parts import PART_TYPES

SIDES = {"forward": (0, 1), "back": (0, -1), "left": (-1, 0), "right": (1, 0)}    # as seen on the ship
STOPPED = 0.6                        # speed that counts as standing still
LEAN = 0.45                          # most sideways push while hovering, as a share of the upward one,
NUDGE = 3.0                          # or this acceleration where gravity is weak
CLIMB, SLIDE = 8.0, 8.0              # speeds while hovering, with a key held
WHEELS_DOWN = 30.0                   # below this height, auto-balance keeps the wheels of a car pointing down
BESIDE, ORBIT, PASS = 12.0, 80.0, 60.0         # gaps kept to what it flies to, to a planet it flies to, and to planets on the way
LOW = 40.0                           # things below this height are met from above
FASTEST, BRAKING, FLIP = 150.0, 0.5, 2.5       # top speed on the way, share of the engines planned for braking, seconds to turn round
SWING = 6.0                          # most acceleration at the ends of the ship while it turns by itself; long ships break otherwise
REFRESH = 1.0                        # seconds between looks at what the ship can do


def wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi


def aboard(craft, maneuver):
    """Whether the ship has the flight computer for this. The hidden ships can do everything."""
    return craft.droplet or any(p.kind == NEEDS[maneuver] for p in craft.parts)


class Computer:
    def __init__(self, controls=None):
        self.controls = controls or Controls()     # holds the auto-balance switch
        self.mode = None             # "hover" or "follow"
        self.heading = None          # the angle being held
        self.caught = 0              # the turn key that is stopping a spin by hand, 1 for left and -1 for right
        self.goal = None             # what "follow" flies to: a planet, or radar.token of a ship or rock
        self.there = False           # whether it has got there
        self.known, self.looked = None, -1e9

    def able(self, world, craft):
        """What the ship can do now: force in each direction, and turning torque."""
        if self.known is None or self.craft is not craft or world.time - self.looked > REFRESH:
            self.known, self.craft, self.looked = craft.abilities(), craft, world.time
        return self.known

    def choose(self, world, name, goal=None):
        """A maneuver key was pressed: switch it on, or off if it was on. `goal` is what the mouse is on, for "follow"."""
        craft = world.player
        if craft is None:
            return
        if not aboard(craft, name):
            world.events.append(f"That needs a {PART_TYPES[NEEDS[name]].name.lower()} on the ship")
            return
        if name == "steady":
            self.controls.steady, self.heading = not self.controls.steady, None
            self.controls.save()
            world.events.append("Auto-balance on" if self.controls.steady else "Auto-balance off, the ship can spin freely")
            return
        self.mode, self.heading = None if self.mode == name else name, None
        if self.mode == "follow":
            self.goal, self.there = goal, False
            if goal is None or getattr(goal, "deadly", False):
                self.mode = None
                world.events.append("Put the mouse on something to fly to" if goal is None else f"Not into {goal.name}")
                return
        if self.mode in ("hover", "follow"):
            force = max(self.able(world, craft)[side] for side in SIDES)
            pull = math.hypot(*world.gravity(craft.pos[None])[0]) * craft.mass
            if name == "hover" and craft.rolling:
                pass                          # the wheels brake
            elif force == 0:
                self.mode = None
                world.events.append("No working automatic engine for that")
            elif force < pull:
                world.events.append("Engines too weak to hold the ship up here")

    def fly(self, world, stick):
        """The push (force in ship directions) and turn for this step.

        `stick` holds the names of the flight controls being held down.
        """
        craft = world.player
        if craft is None:
            return (0.0, 0.0), None
        self.able(world, craft)
        if self.mode and not aboard(craft, self.mode):           # it was shot off
            self.mode = None
        push = np.array([("right" in stick) - ("left" in stick), ("forward" in stick) - ("back" in stick)], float)
        turning = ("turn left" in stick) - ("turn right" in stick)
        craft.drive, craft.brake = int(push[0]), "back" in stick or self.mode == "hover" and not push[1] > 0
        if craft.rolling and self.mode != "follow" and not (self.mode == "hover" and push[1] > 0):           # it is a car now: the wheels do this, not the engines
            stick = set(stick) - {"left", "right", "back"}
            push = np.array([0.0, max(0.0, push[1])])
            if self.mode == "hover":
                if math.hypot(*craft.vel) > STOPPED and not craft.drive and not push[1] and not turning:
                    return (0.0, 0.0), None
                self.mode = None
        moving = push.any()
        if self.mode == "follow" and (turning or moving):
            self.mode = None                  # the pilot takes over
        if self.mode == "follow":
            return self.follow(world, craft)
        if self.mode == "hover":
            return self.hover(world, craft, push, turning)
        able = self.able(world, craft)
        force = sum((np.array(way) * able[side] for side, way in SIDES.items() if side in stick), np.zeros(2)) if moving else push
        return force, self.attitude(world, craft, turning)

    # ------------------------------------------------------------ pointing

    def attitude(self, world, craft, turning):
        steady = self.controls.steady and aboard(craft, "steady")
        if not turning:
            self.caught = 0
        else:
            self.heading = None
            if not steady:                     # by hand, turning against a spin stops it. Press again to turn the other way
                self.caught = turning if craft.spin * turning < -0.03 or self.caught == turning else 0
            return 0 if self.caught else turning
        if steady and craft.wheels.any():
            body = world.nearest_body(craft.pos)
            tilted = float(craft.rotation()[:, 1] @ (craft.pos - body.pos)) < 0.8 * math.hypot(*(craft.pos - body.pos))
            if (tilted or not craft.rolling) and world.altitude(craft.pos, body) < WHEELS_DOWN and not body.deadly:
                self.heading = None
                return self.point(craft, craft.pos - body.pos, (0, 1))      # a car lands on its wheels, and rolls back onto them
        if not steady or craft.landed:
            self.heading = None
            return None
        if self.heading is None:
            if abs(craft.spin) > 0.05:
                return 0.0
            self.heading = craft.angle
        return self.turn_to(craft, self.heading)

    def point(self, craft, way, axis):
        """Turn until the ship's `axis` points along `way`."""
        return self.turn_to(craft, math.atan2(way[1], way[0]) - math.atan2(axis[1], axis[0]))

    def turn_to(self, craft, angle):
        """Spin towards an angle, slowing down in time to stop there."""
        off = wrap(angle - craft.angle)
        torque = max(self.known["turn"] if self.known else 0.0, 0.3 * craft.wheel_torque)
        spin = min(0.95 * TURN_SPEED, math.sqrt(SWING / craft.radius), math.sqrt(0.8 * torque / craft.inertia * abs(off)), 2.5 * abs(off))
        return math.copysign(spin, off) / TURN_SPEED

    # ------------------------------------------------------------ holding a speed

    def follow(self, world, craft):
        """Fly to the goal, stop beside it and keep its speed from then on."""
        planet = hasattr(self.goal, "surface_gravity")
        thing = self.goal if planet else getattr(world.radar.tracks.get(id(self.goal)), "thing", None)
        if thing is None:
            self.mode = None
            world.events.append("Lost what you were flying to")
            return (0.0, 0.0), self.attitude(world, craft, 0)
        vel = np.zeros(2) if planet else thing.vel
        rel = craft.pos - thing.pos
        out = rel / max(math.hypot(*rel), 1e-6)
        body = world.nearest_body(thing.pos)
        up = thing.pos - body.pos
        low = not planet and math.hypot(*up) - body.radius < LOW
        if low:                               # on the ground or close to it: stay above it
            out = up / max(math.hypot(*up), 1e-6)
        place = thing.pos + out * (thing.radius + craft.radius + (ORBIT if planet else BESIDE + 0.3 * thing.radius))
        place = self.around(world, craft, place)
        way = place - craft.pos
        gap = math.hypot(*way)
        if gap < 6 and math.hypot(*(craft.vel - vel)) < 2 and not self.there:
            self.there = True
            world.events.append("There. Holding still over it" if planet else "There. Matching its speed")
            if planet:
                self.mode = "hover"
        able = self.able(world, craft)
        pull = world.gravity(craft.pos[None])[0]
        loose = not planet and not low and not getattr(thing, "whale", None)
        # Beside it both fall, so only the difference costs fuel. Further away the ship has to hold itself up
        fall = world.gravity(thing.pos[None])[0] * max(0.0, min(1.0, 2 - gap / 150)) if loose else np.zeros(2)
        power = max(0.2, BRAKING * (0.95 * max(able[s] for s in SIDES) / craft.mass - math.hypot(*(fall - pull))))
        speed = min(FASTEST, power * (math.sqrt(FLIP ** 2 + 2 * gap / power) - FLIP), 0.6 * gap)     # leaves time to turn round and brake
        wanted = vel + way / max(gap, 1e-6) * speed
        ground = world.nearest_body(craft.pos)
        rise = craft.pos - ground.pos
        high = math.hypot(*rise) - ground.radius - craft.radius
        rise = rise / max(math.hypot(*rise), 1e-6)
        least = CLIMB if craft.landed else -math.sqrt(2 * power * max(0.0, high - (5 if low else 25)))     # never into the ground
        wanted = wanted + rise * max(0.0, least - float(wanted @ rise))
        if float(craft.vel @ rise) < 1.1 * least - 1:          # falling too fast: everything else can wait
            wanted = craft.vel + rise * (CLIMB - float(craft.vel @ rise))
        return self.hold_speed(world, craft, wanted, fall)

    def around(self, world, craft, place):
        """The place itself or, with a planet in the way, a point beside that planet."""
        way = place - craft.pos
        for body in world.bodies:
            share = float((body.pos - craft.pos) @ way) / max(float(way @ way), 1e-9)
            if not 0 < share < 1:
                continue
            off = craft.pos + share * way - body.pos
            room = body.radius * (4 if body.hole else 1) + PASS
            safe = 0.98 * min(room, math.hypot(*(craft.pos - body.pos)), math.hypot(*(place - body.pos)))
            if math.hypot(*off) < safe:
                side = off / math.hypot(*off) if math.hypot(*off) > 1e-3 else perp(way) / math.hypot(*way)
                return body.pos + side * 1.3 * room
        return place

    def hover(self, world, craft, push, turning):
        body = world.nearest_body(craft.pos)
        up = craft.pos - body.pos
        r = math.hypot(*up)
        up = up / r
        if craft.landed and push[1] <= 0:
            if math.hypot(*craft.vel) < 0.5:
                self.mode = None
                world.events.append("Landed")
            return (0.0, 0.0), None
        height = max(0.0, r - body.radius - craft.radius)
        drift = abs(float(craft.vel @ perp(up)) + push[0] * SLIDE)
        if push[1] < 0 and height < 20 and drift > 1.5:
            push = push * (1, 0)              # lose the sideways speed before touching down
        climb = CLIMB if push[1] > 0 else -min(CLIMB, 1.0 + 0.25 * height) if push[1] < 0 else 0.0
        return self.hold_speed(world, craft, world.still(craft.pos) + up * climb - perp(up) * push[0] * SLIDE)

    def hold_speed(self, world, craft, wanted, fall=0.0):
        """Aim the strongest engines and burn until the ship moves at this speed, holding it up meanwhile,
        or letting it fall with this acceleration."""
        able = self.able(world, craft)
        side = max(SIDES, key=lambda s: able[s])
        axis = np.array(SIDES[side], float)
        most = 0.95 * able[side] / craft.mass
        lift = fall - world.gravity(craft.pos[None])[0]
        change = wanted - craft.vel
        share = 1.0                           # holding the ship up comes first, the rest goes to the change
        while share > 0.02 and math.hypot(*(lift + change * share)) > most:
            share *= 0.85
        need = lift + change * share
        weight = math.hypot(*lift)
        if weight > 0.3 and math.hypot(*change) < 15:      # small changes: do not lean over far
            rise = float(need @ lift) / weight
            across = need - lift * rise / weight
            if weight > NUDGE:
                rise = max(rise, 0.5 * weight)
            lean = max(LEAN * rise, 0.0 if weight > NUDGE else NUDGE)
            need = lift * rise / weight + across * min(1.0, lean / max(math.hypot(*across), 1e-6))

        weak = min(able[s] for s in SIDES if abs(np.dot(SIDES[s], axis)) < 0.5) / craft.mass
        if weight > 0.3:
            across = need - lift * float(need @ lift) / weight ** 2
            upright = math.hypot(*across) < 0.8 * weak or math.hypot(*change) < 0.15
            turn = self.point(craft, lift if upright else need, axis)
            self.heading = None
        elif math.hypot(*change) < 1.5:       # nearly there: no need to swing round for the last bit
            turn = self.point(craft, need, axis) if weak < 0.3 and math.hypot(*change) > STOPPED else 0.0
        else:
            turn = self.point(craft, need, axis)
        return need @ craft.rotation() * craft.mass, turn
