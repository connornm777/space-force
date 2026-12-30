"""The flight computer: turns what the pilot wants into a push and a turn.

It only decides how the ship should move. Which engines fire for that is worked out
in Craft.steer_engines, so everything here works for any ship that has engines able to do it.
"""
import math

import numpy as np

from controls import Controls
from craft import TURN_SPEED, perp

SIDES = {"forward": (0, 1), "back": (0, -1), "left": (-1, 0), "right": (1, 0)}    # as seen on the ship
STOPPED = 0.6                        # speed that counts as standing still
LEAN = 0.45                          # most sideways push while hovering, as a share of the upward one,
NUDGE = 3.0                          # or this acceleration where gravity is weak
CLIMB, SLIDE = 8.0, 8.0              # speeds while hovering, with a key held
WHEELS_DOWN = 30.0                   # below this height, auto-balance keeps the wheels of a car pointing down
REFRESH = 1.0                        # seconds between looks at what the ship can do


def wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi


class Computer:
    def __init__(self, controls=None):
        self.controls = controls or Controls()     # holds the auto-balance switch
        self.mode = None             # "stop", "along", "against" or "hover"
        self.heading = None          # the angle being held
        self.known, self.looked = None, -1e9

    def able(self, world, craft):
        """What the ship can do now: force in each direction, and turning torque."""
        if self.known is None or self.craft is not craft or world.time - self.looked > REFRESH:
            self.known, self.craft, self.looked = craft.abilities(), craft, world.time
        return self.known

    def choose(self, world, name):
        """A maneuver key was pressed: switch it on, or off if it was on."""
        craft = world.player
        if craft is None:
            return
        if name == "steady":
            self.controls.steady, self.heading = not self.controls.steady, None
            self.controls.save()
            world.events.append("Auto-balance on" if self.controls.steady else "Auto-balance off, the ship can spin freely")
            return
        self.mode, self.heading = None if self.mode == name else name, None
        if self.mode in ("stop", "hover"):
            force = max(self.able(world, craft)[side] for side in SIDES)
            pull = math.hypot(*world.gravity(craft.pos[None])[0]) * craft.mass
            if name == "stop" and craft.rolling:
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
        push = np.array([("right" in stick) - ("left" in stick), ("forward" in stick) - ("back" in stick)], float)
        turning = ("turn left" in stick) - ("turn right" in stick)
        craft.drive, craft.brake = int(push[0]), "back" in stick or self.mode == "stop"
        if craft.rolling and self.mode != "hover":           # it is a car now: the wheels do this, not the engines
            stick = set(stick) - {"left", "right", "back"}
            push = np.array([0.0, max(0.0, push[1])])
            if self.mode == "stop":
                if math.hypot(*craft.vel) > STOPPED and not craft.drive and not push[1] and not turning:
                    return (0.0, 0.0), None
                self.mode = None
        moving = push.any()
        if self.mode in ("along", "against") and turning or self.mode == "stop" and (turning or moving):
            self.mode = None                  # the pilot takes over
        if self.mode == "stop":
            return self.stop(world, craft)
        if self.mode == "hover":
            return self.hover(world, craft, push, turning)
        able = self.able(world, craft)
        force = sum((np.array(way) * able[side] for side, way in SIDES.items() if side in stick), np.zeros(2)) if moving else push
        return force, self.attitude(world, craft, turning)

    # ------------------------------------------------------------ pointing

    def attitude(self, world, craft, turning):
        if turning:
            self.heading = None
            return turning
        speed = math.hypot(*craft.vel)
        if self.mode in ("along", "against") and speed > 1:
            way = craft.vel if self.mode == "along" else -craft.vel
            return self.point(craft, way, (0, 1))
        if self.controls.steady and craft.wheels.any():
            body = world.nearest_body(craft.pos)
            tilted = float(craft.rotation()[:, 1] @ (craft.pos - body.pos)) < 0.8 * math.hypot(*(craft.pos - body.pos))
            if (tilted or not craft.rolling) and world.altitude(craft.pos, body) < WHEELS_DOWN and not body.deadly and not world.curved:
                self.heading = None
                return self.point(craft, craft.pos - body.pos, (0, 1))      # a car lands on its wheels, and rolls back onto them
        if not self.controls.steady or craft.landed:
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
        spin = min(0.95 * TURN_SPEED, math.sqrt(0.8 * torque / craft.inertia * abs(off)), 2.5 * abs(off))
        return math.copysign(spin, off) / TURN_SPEED

    # ------------------------------------------------------------ holding a speed

    def stop(self, world, craft):
        still = world.still(craft.pos)
        if math.hypot(*(craft.vel - still)) < STOPPED:
            self.mode = None
            world.events.append("Stopped")
            return (0.0, 0.0), self.attitude(world, craft, 0)
        return self.hold_speed(world, craft, still)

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
        return self.hold_speed(world, craft, up * climb - perp(up) * push[0] * SLIDE)

    def hold_speed(self, world, craft, wanted):
        """Aim the strongest engines and burn until the ship moves at this speed, holding it up meanwhile."""
        able = self.able(world, craft)
        side = max(SIDES, key=lambda s: able[s])
        axis = np.array(SIDES[side], float)
        most = 0.95 * able[side] / craft.mass
        lift = -world.gravity(craft.pos[None])[0]
        if world.fluid:                       # hold up against its push as well, but only straight up or down
            up = lift / max(math.hypot(*lift), 1e-6)
            lift = lift + up * max(-float(craft.drag @ up), -0.8 * math.hypot(*lift))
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
