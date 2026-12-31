"""A flying ship (or a broken-off piece of one): a rigid body made of welded parts.

How the stress check works: the ship moves as one rigid body, so whatever
force a part feels beyond what it needs to follow that motion has to pass
through its welds. The welds are treated as stiff little beams, and the matrix
that turns those leftover forces into weld loads depends only on the ship's
shape. It is worked out once per shape, so each physics step costs a single
matrix product, even for ships with loops and braces.
"""
import math

import numpy as np

import air
import archangel
import droplet
from parts import EXHAUST_SPEED, ION_POWER

TURN_SPEED = 2.0           # Left/Right will not spin the ship faster than this
MAX_TENSION, MAX_COMPRESSION, MAX_SHEAR, MAX_BEND = 800.0, 1200.0, 450.0, 320.0
CONTACT_TIME = 0.05        # seconds over which a collision is spread
SEPARATOR_KICK = 12.0      # impulse
GROUND_OMEGA = 8.0        # stiffness of ground contact
GROUND_FRICTION = 0.8
WHEEL = 0.65                # radius: a little more than half a cell, so it holds the parts beside it off the ground
TIRE_GRIP, MOTOR, DRIVE_SPEED = 1.0, 60.0, 38.0     # of wheels: friction, most force each, and top speed
ROLLING = 0.02             # friction of a wheel that rolls freely

CORNERS = np.array([(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)])


def perp(v):
    return np.stack([-v[..., 1], v[..., 0]], axis=-1)


def cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def adjacent_joints(parts):
    index = {(p.x, p.y): i for i, p in enumerate(parts)}
    return [(i, index[p.x + dx, p.y + dy]) for i, p in enumerate(parts)
            for dx, dy in ((1, 0), (0, 1)) if (p.x + dx, p.y + dy) in index]


def components(n, joints, skip=()):
    """Label each of n nodes with a group number, not passing through `skip`."""
    links = [[] for _ in range(n)]
    for a, b in joints:
        if a not in skip and b not in skip:
            links[a].append(b)
            links[b].append(a)
    label = [-1] * n
    count = 0
    for start in range(n):
        if label[start] >= 0:
            continue
        label[start], todo = count, [start]
        while todo:
            for j in links[todo.pop()]:
                if label[j] < 0:
                    label[j] = count
                    todo.append(j)
        count += 1
    return label, count


def within_limits(curve, slope, least, limit):
    """The x between least and limit that makes x @ curve @ x / 2 - slope @ x smallest.

    Starts with everything held at a limit nearest zero. Then it lets go of whichever value gains
    most by moving, solves for the free ones, and holds any that run into a limit.
    """
    x = np.clip(0.0, least, limit)
    free = np.zeros(len(x), bool)
    for _ in range(6 * len(x)):
        pull = slope - curve @ x
        gain = np.where(free, 0.0, np.maximum(np.where(x < limit, pull, 0.0), np.where(x > least, -pull, 0.0)))
        best = int(gain.argmax())
        if gain[best] < 1e-7:
            break
        free[best] = True
        while free.any():
            step = np.zeros(len(x))
            step[free] = np.linalg.solve(curve[np.ix_(free, free)], pull[free])
            with np.errstate(divide="ignore", invalid="ignore"):
                room = np.where(step > 0, (limit - x) / step, np.where(step < 0, (least - x) / step, np.inf))
            tight = int(room.argmin())
            x = np.clip(x + min(1.0, room[tight]) * step, least, limit)
            if room[tight] >= 1.0:
                break
            free[tight] = False
            pull = slope - curve @ x
    return x


ION_RESERVE = 0.25     # share of the battery the flight computer leaves for weapons and force fields


class Craft:
    def __init__(self, parts, pos, angle=0.0, vel=(0, 0), spin=0.0, joints=None):
        """`pos` and `vel` are those of the centre of mass."""
        self.parts = parts
        self.joints = adjacent_joints(parts) if joints is None else joints
        self.pos, self.vel = np.array(pos, float), np.array(vel, float)
        self.angle, self.spin = angle, spin
        self.drag = np.zeros(2)       # how much a fluid is speeding it up or slowing it down, see fluid.py
        self.scale = 1.0       # size as drawn compared with real; only changes in hyperbolic space
        # pilot input: +1 left, -1 right, 0 stop spinning, None leave the spin alone
        self.turn = None
        self.push = None       # force wanted from the automatic engines, in ship directions; None leaves them off
        self.ions_rest = False # the battery is too low to spend on thrust
        self.assist = {}       # what they are doing: part index to throttle
        self.aim = None                        # where weapons point
        self.field_hits = None                 # see weapons.run_fields
        self.landed = False
        self.wheels = np.array([p.kind == "wheel" for p in parts])
        self.drive, self.brake = 0, False       # what the wheels should do: 1 to the ship's right, -1 to its left
        self.rolling = False                    # whether a wheel is on the ground
        self.anchor = self.pos if any(p.footing for p in parts) else None      # where it stands, if on foundations
        self.age = 0.0
        self.xy = np.array([(p.x, p.y) for p in parts], float)
        self.dry = np.array([p.type.mass for p in parts])
        self.crush = np.array([p.type.crush for p in parts])
        self.jolt = np.array([p.type.jolt for p in parts])
        self.springs = {(p.x, p.y): p for p in parts if p.type.cushion}      # its shock absorbers
        self.away = False                  # in another dimension, see dimension.py
        self.droplet, self.angel = any(p.droplet for p in parts), any(p.angel for p in parts)
        self.impact = np.zeros((len(parts), 2))
        self.com = None
        self.update_mass()
        self.rebuild()

    # ------------------------------------------------------------ shape

    @property
    def command(self):
        """The working command module, if there is one. A used one was given up, see hostiles.give_up."""
        return next((p for p in self.parts if p.kind == "command" and not p.used), None)

    def update_mass(self):
        self.mass_i = self.dry + [p.fuel for p in self.parts]
        self.mass = self.mass_i.sum()
        com = self.mass_i @ self.xy / self.mass
        if self.com is not None:   # burning fuel moves the balance point
            shift = self.rotation() @ (com - self.com) * self.scale
            self.pos = self.pos + shift
            self.vel = self.vel + self.spin * perp(shift)
        self.com = com
        self.r = self.xy - com
        self.inertia = (self.mass_i * ((self.r ** 2).sum(1) + 1 / 6)).sum()

    def rebuild(self):
        """Recompute everything that depends only on which parts are welded."""
        n = len(self.parts)
        self.size = math.sqrt((self.r ** 2).sum(1).max()) + 0.75
        cells = {(p.x, p.y) for p in self.parts}
        self.blocked = [(p.x - p.facing[0], p.y - p.facing[1]) in cells for p in self.parts]

        # fuel flows through everything except separators
        separators = {i for i, p in enumerate(self.parts) if p.kind == "separator"}
        self.fuel_group, _ = components(n, self.joints, separators)
        self.tanks = {}
        for i, p in enumerate(self.parts):
            if p.kind == "tank":
                self.tanks.setdefault(self.fuel_group[i], []).append(p)

        self.batteries = [p for p in self.parts if p.type.charge]
        self.magazines = [p for p in self.parts if p.type.ammo]

        # the command module's reaction wheel and all gyroscopes work as one, each filled to the same share
        room = np.array([p.type.spin_room for p in self.parts])
        self.wheel_torque, self.wheel_limit = sum(p.type.torque for p in self.parts) or 1.0, float(room.sum()) or 1.0
        self.wheel_share = room / self.wheel_limit

        m = len(self.joints)
        self.stress = np.zeros(m)
        if not m:
            return
        a, b = np.array(self.joints).T
        d = self.xy[b] - self.xy[a]
        p = perp(d)
        rows = np.arange(m)
        B = np.zeros((3, m, 3 * n))    # stretch, shear, bend of each weld
        for axis in (0, 1):
            B[0, rows, 3 * a + axis], B[0, rows, 3 * b + axis] = -d[:, axis], d[:, axis]
            B[1, rows, 3 * a + axis], B[1, rows, 3 * b + axis] = -p[:, axis], p[:, axis]
        B[1, rows, 3 * a + 2] = B[1, rows, 3 * b + 2] = -0.5
        B[2, rows, 3 * a + 2], B[2, rows, 3 * b + 2] = -1, 1
        B = B.reshape(3 * m, 3 * n)
        stiff = np.repeat([1.0, 0.5, 0.2], m)[:, None]
        K = B.T @ (stiff * B)
        # K alone is singular because the whole ship can move freely
        free = np.zeros((3 * n, 3))
        free[0::3, 0] = free[1::3, 1] = free[2::3, 2] = 1
        free[0::3, 2], free[1::3, 2] = -self.r[:, 1], self.r[:, 0]
        q, _ = np.linalg.qr(free)
        self.load_matrix = (stiff * B) @ np.linalg.inv(K + q @ q.T)
        strength = np.array([p.type.strength for p in self.parts])
        self.joint_strength = np.sqrt(strength[a] * strength[b])

    @property
    def radius(self):
        return (archangel.RADIUS if self.angel else self.size) * self.scale

    def rotation(self):
        c, s = math.cos(self.angle), math.sin(self.angle)
        return np.array([(c, -s), (s, c)])

    def world_parts(self):
        return self.pos + self.r @ self.rotation().T * self.scale

    def velocity_at(self, points):
        return self.vel + self.spin * perp(points - self.pos)

    def held_spin(self):
        """Angular momentum in the reaction wheel and the gyroscopes."""
        return sum(p.wheel for p in self.parts)

    # ------------------------------------------------------------ stores: ammunition and battery power

    def ammo(self):
        return sum(p.ammo for p in self.magazines)

    def use_ammo(self, rounds):
        """Take rounds from the fullest stores first. False, taking none, if there are too few."""
        if self.ammo() < rounds:
            return False
        for p in sorted(self.magazines, key=lambda p: -p.ammo):
            taken = min(p.ammo, rounds)
            p.ammo -= taken
            rounds -= taken
        return True

    def missile_count(self):
        return sum(int(p.missiles + 1e-6) for p in self.parts)

    def take_missile(self):
        """Use one missile, from the stores before the launchers. False if there are none."""
        for p in sorted(self.parts, key=lambda p: -p.type.missiles):
            if p.missiles > 1 - 1e-6:
                p.missiles = max(0.0, p.missiles - 1)
                return True
        return False

    def slug_count(self):
        return sum(int(p.slugs + 1e-6) for p in self.parts)

    def take_slug(self):
        """Use one slug. False if there are none."""
        store = next((p for p in self.parts if p.slugs > 1 - 1e-6), None)
        if store:
            store.slugs = max(0.0, store.slugs - 1)
        return store is not None

    def charge(self):
        return sum(p.charge for p in self.batteries)

    def draw_power(self, amount):
        """Use battery charge. Returns the share of the request that was available."""
        have = self.charge()
        if amount <= 0 or have <= 1e-6:
            return float(have > 1e-6)
        share = min(1.0, amount / have)
        for p in self.batteries:
            p.charge -= p.charge * share
        return min(1.0, have / amount)

    def recharge(self, amount):
        room = sum(p.type.charge - p.charge for p in self.batteries)
        if room > 0:
            share = min(1.0, amount / room)
            for p in self.batteries:
                p.charge += (p.type.charge - p.charge) * share

    # ------------------------------------------------------------ forces

    def engine_forces(self, dt):
        """Local thrust on each part. Burns fuel when dt > 0."""
        F = np.zeros((len(self.parts), 2))
        for i, p in enumerate(self.parts):
            p.firing = 0.0
            throttle = 1.0 if p.on else self.assist.get(i, 0.0)
            if not (throttle and p.type.thrust) or self.blocked[i]:
                continue
            if p.kind == "ion":
                share = self.draw_power(ION_POWER * throttle * dt)
                share *= throttle
                p.firing = share
                F[i] = np.array(p.facing) * p.type.thrust * share
                continue
            need, share = throttle * p.type.thrust / p.type.exhaust * dt, 1.0
            tanks = self.tanks.get(self.fuel_group[i], [])
            have = sum(t.fuel for t in tanks)
            if have <= 1e-9:
                continue
            if need > 0:
                share = min(1.0, have / need)
                for t in tanks:
                    t.fuel = max(0.0, t.fuel - need * share * t.fuel / have)
            p.firing = throttle
            F[i] = np.array(p.facing) * p.type.thrust * share * throttle
        return F

    def wanted_spin_change(self):
        if self.turn is None or self.command is None:
            return 0.0
        change = self.turn * TURN_SPEED - self.spin
        # turning only ever adds spin in its own direction; slowing down is what 0 is for
        if abs(self.turn) == 1 and change * self.turn < 0:
            return 0.0
        return change

    def save_battery(self):
        """Stop automatic ion thrusters on a low battery, sooner if weapons or a force field need it."""
        room = sum(p.type.charge for p in self.batteries)
        spare = any(p.type.needs_power and p.kind != "ion" for p in self.parts)
        lowest = ION_RESERVE if spare else 0.02
        self.ions_rest = self.charge() < (lowest + (0.1 if self.ions_rest else 0.0)) * room

    def supplied(self, i):
        """Whether an engine has something to burn."""
        if self.parts[i].kind == "ion":
            return self.charge() > 1 and not self.ions_rest
        return any(t.fuel > 1e-6 for t in self.tanks.get(self.fuel_group[i], ()))

    def burn_time(self):
        """Seconds the main thrusters that can fire now last at full thrust, before any stage is dropped."""
        running = [i for i, p in enumerate(self.parts) if p.kind == "thruster" and not self.blocked[i]]
        fuel = sum(t.fuel for g in {self.fuel_group[i] for i in running} for t in self.tanks.get(g, ()))
        return fuel / sum(self.parts[i].type.thrust / self.parts[i].type.exhaust for i in running) if running else 0.0

    def steer_engines(self, dt):
        """Set the throttle of every automatic engine for the push and turn wanted.
        Returns the torque of the reaction wheel."""
        self.assist = {}
        if self.command is None:
            return 0.0
        self.save_battery()
        low = high = 0.0
        held = self.held_spin()
        if self.turn is not None or self.push is not None and any(self.push):     # also evens out lopsided engines
            low = max(-self.wheel_torque, (held - self.wheel_limit) / dt)
            high = min(self.wheel_torque, (held + self.wheel_limit) / dt)
        engines = [] if self.push is None else [i for i, p in enumerate(self.parts)
                                                if p.automatic and not self.blocked[i] and self.supplied(i)]
        torque = self.wanted_spin_change() * self.inertia / dt
        relief = 0.3 * held if engines and abs(held) > self.wheel_limit / 3 else 0.0      # let engines empty a full wheel
        self.assist, wheel = self.share_out(engines, (0.0, 0.0) if self.push is None else self.push, torque, low, high, relief)
        return wheel

    def share_out(self, engines, push, torque, low, high, relief=0.0):
        """Find throttles for these engines, and a wheel torque between low and high, that together
        give this push and torque as nearly as possible.

        This is least squares with limits. Going off course or twisting counts for much more
        than pushing too little, so a lopsided ship flies straight and slowly instead of spinning.
        """
        most = max([self.parts[i].type.thrust for i in engines], default=1.0)       # keeps the numbers near 1
        size = math.sqrt(self.inertia / self.mass)
        want = math.hypot(*push)
        ahead = np.array(push) / want if want > 1e-9 else np.array([0.0, 1.0])
        along, across = (1.0, 4.0) if want > 1e-9 else (0.3, 0.3)
        twist = 15.0 / size
        thrust = np.array([np.array(self.parts[i].facing, float) * self.parts[i].type.thrust for i in engines]).reshape(-1, 2)
        turning = cross(self.r[engines], thrust) if engines else np.zeros(0)
        torque = max(low + turning[turning < 0].sum(), min(high + turning[turning > 0].sum(), torque))
        relief = max(low, min(high, relief))

        # one column per engine, and a last one for the wheel, whose share goes from -1 to 1
        columns = np.empty((3, len(engines) + 1))
        columns[0, :-1] = along * thrust @ ahead
        columns[1, :-1] = across * (thrust[:, 1] * ahead[0] - thrust[:, 0] * ahead[1])
        columns[2, :-1] = twist * turning
        columns[:, -1] = 0, 0, twist * self.wheel_torque
        columns /= most
        goal = np.array([along * want, 0.0, twist * torque]) / most
        curve = columns.T @ columns + np.diag([1e-4] * len(engines) + [1e-3])
        slope = columns.T @ goal
        for k, i in enumerate(engines):                      # do not burn fuel for next to nothing
            if self.parts[i].kind != "ion":
                slope[k] -= 0.02 * self.parts[i].type.thrust * EXHAUST_SPEED / self.parts[i].type.exhaust / most
        slope[-1] += 1e-3 * relief / self.wheel_torque
        least = np.array([0.0] * len(engines) + [low / self.wheel_torque])
        limit = np.array([1.0] * len(engines) + [high / self.wheel_torque])
        share = within_limits(curve, slope, least, limit)
        return {i: float(u) for i, u in zip(engines, share) if u > 0.01}, float(share[-1]) * self.wheel_torque

    def engines_for(self, way):
        """Throttles of the automatic engines when pushing as hard as possible one way."""
        engines = [i for i, p in enumerate(self.parts) if p.automatic and not self.blocked[i] and self.supplied(i)]
        most = sum(max(0.0, np.dot(self.parts[i].facing, way)) * self.parts[i].type.thrust for i in engines)
        if not most:
            return {}, 0.0
        used, _ = self.share_out(engines, (way[0] * most, way[1] * most), 0.0, -self.wheel_torque, self.wheel_torque)
        return used, sum(u * np.dot(self.parts[i].facing, way) * self.parts[i].type.thrust for i, u in used.items())

    def engines_for_turn(self, direction):
        """The same for turning on the spot: +1 left, -1 right. The torque includes the wheel's."""
        engines = [i for i, p in enumerate(self.parts) if p.automatic and not self.blocked[i] and self.supplied(i)]
        used, wheel = self.share_out(engines, (0.0, 0.0), direction * 1e9, -self.wheel_torque, self.wheel_torque)
        torque = sum(u * float(cross(self.r[i], np.array(self.parts[i].facing) * self.parts[i].type.thrust))
                     for i, u in used.items())
        return used, abs(torque + wheel)

    def abilities(self):
        """Force the flight computer can get in each direction, and the torque it can turn with."""
        if self.droplet:
            most = self.mass * droplet.make(self).acceleration
            return {"forward": most, "back": most, "left": most, "right": most, "turn": 100 * self.inertia}
        ways = {"forward": (0, 1), "back": (0, -1), "left": (-1, 0), "right": (1, 0)}
        able = {name: max(0.0, float(self.engines_for(way)[1])) for name, way in ways.items()}
        able["turn"] = float(min(self.engines_for_turn(1)[1], self.engines_for_turn(-1)[1]))
        return able

    def ground_forces(self, body, R):
        """World force and torque on each part from resting on or hitting a planet."""
        n = len(self.parts)
        F, T = np.zeros((n, 2)), np.zeros(n)
        centres = self.world_parts()
        arms = np.broadcast_to(CORNERS @ R.T, (n, 4, 2))
        if self.wheels.any():                      # round, so they touch at one point: straight below the middle
            arms, down = arms.copy(), body.pos - centres[self.wheels]
            arms[self.wheels] = 0.0
            arms[self.wheels, 0] = WHEEL * down / np.hypot(*down.T)[:, None]
        points = centres[:, None] + arms
        rel = points - body.pos
        dist = np.sqrt((rel ** 2).sum(-1))
        depth = body.radius - dist
        touch = depth > 0
        count = touch.sum()
        self.landed = bool(count)
        self.rolling = bool((self.wheels & touch[:, 0]).any())
        if not count:
            return F, T
        normal = rel / dist[..., None]
        v = self.velocity_at(points)
        vn = (v * normal).sum(-1)
        tangent = perp(normal)
        vt = (v * tangent).sum(-1)
        push = self.mass * GROUND_OMEGA / count * (GROUND_OMEGA * depth - vn)
        push = np.where(touch, np.maximum(push, 0), 0)
        grip = self.mass * GROUND_OMEGA / count * vt
        most = GROUND_FRICTION * push
        down = np.flatnonzero(self.wheels & touch[:, 0])
        light = push[down, 0].min() / push[down, 0].max() if len(down) > 1 and push[down, 0].any() else 0.0
        for i in down:
            grip[i, 0], most[i, 0] = self.roll(vt[i, 0], push[i, 0], float(R[:, 0] @ tangent[i, 0]), self.mass * GROUND_OMEGA / count)
            most[i, 0] *= min(1.0, 0.1 + 5 * light) if abs(vt[i, 0]) > 5 else 1.0      # ease off before it tips over
        grip = np.clip(grip, -most, most)
        f = push[..., None] * normal - grip[..., None] * tangent
        return f.sum(1), cross(arms, f).sum(1)

    def roll(self, speed, load, right, stiff):
        """Friction wanted from a wheel and the most it can have. `speed` is along the ground, and `right` says how much
        the ship's right side points the same way."""
        if self.drive and not self.brake:
            return stiff * (speed - math.copysign(DRIVE_SPEED, self.drive * right)), min(MOTOR, TIRE_GRIP * load)
        parked = self.brake or abs(speed) < 1.0
        return stiff * speed, (TIRE_GRIP if parked else ROLLING) * load

    def weld_loads(self, F, T):
        """Load on each weld as a fraction of what it can take (local forces)."""
        if not self.joints:
            return np.zeros(0)
        acc = F.sum(0) / self.mass
        turn = (cross(self.r, F).sum() + T.sum()) / self.inertia
        needed = acc + turn * perp(self.r) - self.spin ** 2 * self.r
        left = np.empty((len(self.parts), 3))
        left[:, :2] = F - self.mass_i[:, None] * needed
        left[:, 2] = T - self.mass_i / 6 * turn
        stretch, shear, bend = (self.load_matrix @ left.ravel()).reshape(3, -1)
        limit = np.where(stretch > 0, MAX_TENSION, MAX_COMPRESSION)
        return (abs(stretch) / limit + abs(shear) / MAX_SHEAR + abs(bend) / MAX_BEND) / self.joint_strength

    # ------------------------------------------------------------ motion

    def hit(self, i, impulse):
        """Apply a collision impulse (world) to part i."""
        if self.droplet:
            return
        arm = self.world_parts()[i] - self.pos
        self.vel = self.vel + impulse / self.mass
        self.spin += float(cross(arm, impulse)) / self.inertia / self.scale ** 2
        self.impact[i] += impulse / CONTACT_TIME / self.scale * self.jolt[i]

    def shove(self, i, force, dt):
        """Push part i with a steady force (world) for dt."""
        if self.droplet:
            return
        arm = self.world_parts()[i] - self.pos
        self.vel = self.vel + force * dt / self.mass
        self.spin += float(cross(arm, force)) * dt / self.inertia / self.scale ** 2
        self.impact[i] += force / self.scale

    def cushioned_by(self, i, force):
        """The shock absorbers that soften a force (ship directions) on part i: that part, and any right behind it."""
        x, y = self.parts[i].x, self.parts[i].y
        dx, dy = (int(math.copysign(1, force[0])), 0) if abs(force[0]) > abs(force[1]) else (0, int(math.copysign(1, force[1])))
        row = []
        while (x, y) in self.springs:
            row.append(self.springs[x, y])
            x, y = x + dx, y + dy
        return row

    def cushion(self, contact, dt):
        """What is left of the forces on each part from hits and the ground, once shock absorbers did their work."""
        for p in self.springs.values():
            p.squash = max(0.0, p.squash - 3 * dt)
        for i in np.flatnonzero(contact.any(1)) if self.springs else ():
            row, force = self.cushioned_by(i, contact[i]), math.hypot(*contact[i])
            if row:
                room = sum(p.type.cushion for p in row)
                for p in row:
                    p.squash = max(p.squash, min(1.0, force / room))
                contact[i] *= max(0.1, 1 - room / force)
        return contact

    def withstands(self, i, way):
        """How hard part i can be hit in this direction (world) before it is crushed."""
        return self.crush[i] + sum(p.type.cushion for p in self.cushioned_by(i, way @ self.rotation()))

    wind = 0.0                 # how hard the air rushes past
    exposed = None             # share of it that each part gets

    def step(self, world, dt):
        """Advance by dt. Returns (indices of crushed parts, indices of broken welds)."""
        if self.droplet:
            return droplet.fly(self, world, dt)
        self.age += dt
        self.update_mass()
        R = self.rotation()
        gravity = world.gravity(self.world_parts())   # per part, so tides are felt
        wheel = self.steer_engines(dt)
        F = self.engine_forces(dt)
        T = np.zeros(len(self.parts))
        if self.command is not None:
            T += wheel * self.wheel_share
            for p, share in zip(self.parts, self.wheel_share):       # they take on the opposite spin, so the total never changes
                p.wheel -= wheel * share * dt
        if world.fluid:
            drag = world.drag_on(self, self.world_parts(), F @ R.T, dt)
            self.drag = drag.sum(0) / self.mass
            F = F + drag @ R
        body = world.nearest_body(self.pos)
        self.wind = 0.0
        if body.air and self.anchor is None and not (self.command and self.command.saucer):      # saucers do not care about air either
            thick = air.density(body, math.hypot(*(self.pos - body.pos)) - body.radius)
            if self.rolling:                       # near the ground the air hardly moves past a car
                thick *= 0.25
            if thick:
                F = F + air.drag(self, self.world_parts(), thick) @ R
        F = F + self.mass_i[:, None] * gravity @ R / self.scale
        contact, ground = self.impact @ R, None        # what other things do to each part
        self.landed = self.rolling = False
        if self.anchor is None and not body.deadly and np.hypot(*(self.pos - body.pos)) < body.radius + self.radius:
            ground, twist = self.ground_forces(body, R)
            ground = ground @ R
            contact = contact + ground
        full = np.hypot(*contact.T)
        contact = self.cushion(contact, dt)
        crush = np.hypot(*contact.T)
        T_felt = T
        if ground is not None:
            T_felt = T + twist * np.divide(crush, full, out=np.ones(len(full)), where=full > 0)

        if self.anchor is not None:                    # the ground holds it still through its foundations
            footing = np.array([p.footing for p in self.parts])
            hold = -(F + contact).sum(0) / footing.sum()
            F = F + footing[:, None] * hold
            T_felt = T - footing * (cross(self.r, F + contact).sum() + T.sum()) / footing.sum()
        self.stress = self.weld_loads(F + contact, T_felt)
        self.impact[:] = 0

        if self.anchor is not None:
            self.pos, self.vel, self.spin = self.anchor, np.zeros(2), 0.0
            return np.flatnonzero(crush > self.crush), np.flatnonzero(self.stress > 1)
        if ground is not None:                         # absorbers spare the welds, but the ship is stopped all the same
            F, T = F + ground, T + twist
        self.vel = self.vel + R @ F.sum(0) / self.mass * dt * self.scale
        self.spin += (cross(self.r, F).sum() + T.sum()) / self.inertia * dt
        self.pos = self.pos + self.vel * dt
        self.angle += self.spin * dt
        if self.rolling:
            along = float(self.vel @ R[:, 0])
            for i in np.flatnonzero(self.wheels):
                self.parts[i].turned -= along * dt / WHEEL
        return np.flatnonzero(crush > self.crush), np.flatnonzero(self.stress > 1)

    # ------------------------------------------------------------ coming apart

    def pieces(self, dead_parts=(), dead_joints=()):
        """The separate craft left after losing these parts and welds."""
        dead_parts, dead_joints = set(dead_parts), set(dead_joints)
        joints = [j for k, j in enumerate(self.joints)
                  if k not in dead_joints and not dead_parts.intersection(j)]
        label, count = components(len(self.parts), joints)
        R, out = self.rotation(), []
        for g in range(count):
            keep = [i for i in range(len(self.parts)) if label[i] == g and i not in dead_parts]
            if not keep:
                continue
            new = {old: i for i, old in enumerate(keep)}
            m = self.mass_i[keep]
            offset = R @ (m @ self.r[keep] / m.sum()) * self.scale
            piece = Craft([self.parts[i] for i in keep], self.pos + offset, self.angle,
                          self.vel + self.spin * perp(offset), self.spin,
                          [(new[a], new[b]) for a, b in joints if a in new])
            piece.scale = self.scale
            if piece.command is None:
                for p in piece.parts:   # nobody at the controls
                    p.on = False
            out.append(piece)
        return out


def full_thrust_stress(parts):
    """Worst weld load over every way the ship can push or turn, and every key group. For the editor."""
    craft = Craft(parts, (0, 0))
    worst = np.zeros(len(craft.joints))
    def check():
        return np.maximum(worst, craft.weld_loads(craft.engine_forces(0), np.zeros(len(parts))))
    for used in [craft.engines_for(way)[0] for way in ((0, 1), (0, -1), (-1, 0), (1, 0))] + \
            [craft.engines_for_turn(d)[0] for d in (1, -1)]:
        craft.assist = used
        worst = check()
    craft.assist = {}
    for key in {k for p in parts for k in p.keys}:
        for p in parts:
            p.on = key in p.keys
        worst = check()
    for p in parts:
        p.on = False
    return craft, worst
