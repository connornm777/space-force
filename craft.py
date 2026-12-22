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

from parts import ION_POWER

WHEEL_TORQUE, WHEEL_LIMIT = 90.0, 150.0   # the command module's reaction wheel: torque and momentum it can hold
TURN_SPEED = 2.0           # Left/Right will not spin the ship faster than this
MAX_TENSION, MAX_COMPRESSION, MAX_SHEAR, MAX_BEND = 800.0, 1200.0, 450.0, 320.0
CONTACT_TIME = 0.05        # seconds over which a collision is spread
SEPARATOR_KICK = 12.0      # impulse
GROUND_OMEGA = 8.0        # stiffness of ground contact
GROUND_FRICTION = 0.8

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


class Craft:
    def __init__(self, parts, pos, angle=0.0, vel=(0, 0), spin=0.0, joints=None):
        """`pos` and `vel` are those of the centre of mass."""
        self.parts = parts
        self.joints = adjacent_joints(parts) if joints is None else joints
        self.pos, self.vel = np.array(pos, float), np.array(vel, float)
        self.angle, self.spin = angle, spin
        # pilot input: +1 left, -1 right, 0 stop spinning, None leave the spin alone
        self.turn = None
        self.assist = {}       # side thrusters helping the turn: part index to throttle
        self.aim, self.trigger = None, False   # where lasers point, and the mouse button
        self.field_hits = None                 # see weapons.run_fields
        self.landed = False
        self.age = 0.0
        self.xy = np.array([(p.x, p.y) for p in parts], float)
        self.dry = np.array([p.type.mass for p in parts])
        self.crush = np.array([p.type.crush for p in parts])
        self.impact = np.zeros((len(parts), 2))
        self.com = None
        self.update_mass()
        self.rebuild()

    # ------------------------------------------------------------ shape

    @property
    def command(self):
        return next((p for p in self.parts if p.kind == "command"), None)

    def update_mass(self):
        self.mass_i = self.dry + [p.fuel for p in self.parts]
        self.mass = self.mass_i.sum()
        com = self.mass_i @ self.xy / self.mass
        if self.com is not None:   # burning fuel moves the balance point
            shift = self.rotation() @ (com - self.com)
            self.pos = self.pos + shift
            self.vel = self.vel + self.spin * perp(shift)
        self.com = com
        self.r = self.xy - com
        self.inertia = (self.mass_i * ((self.r ** 2).sum(1) + 1 / 6)).sum()

    def rebuild(self):
        """Recompute everything that depends only on which parts are welded."""
        n = len(self.parts)
        self.radius = math.sqrt((self.r ** 2).sum(1).max()) + 0.75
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

    def rotation(self):
        c, s = math.cos(self.angle), math.sin(self.angle)
        return np.array([(c, -s), (s, c)])

    def world_parts(self):
        return self.pos + self.r @ self.rotation().T

    def velocity_at(self, points):
        return self.vel + self.spin * perp(points - self.pos)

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
            p.firing = False
            throttle = 1.0 if p.on else self.assist.get(i, 0.0)
            if not (throttle and p.type.thrust) or self.blocked[i]:
                continue
            if p.kind == "ion":
                share = self.draw_power(ION_POWER * dt)
                p.firing = share > 0
                F[i] = np.array(p.facing) * p.type.thrust * share
                continue
            need, share = throttle * p.type.thrust / p.type.exhaust * dt, 1.0
            tanks = [p] if p.kind == "booster" else self.tanks.get(self.fuel_group[i], [])
            have = sum(t.fuel for t in tanks)
            if have <= 1e-9:
                continue
            if need > 0:
                share = min(1.0, have / need)
                for t in tanks:
                    t.fuel = max(0.0, t.fuel - need * share * t.fuel / have)
            p.firing = True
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

    def steer_with_side_thrusters(self, dt):
        """Throttle up the side thrusters that push the way the pilot is turning."""
        self.assist = {}
        need = self.wanted_spin_change() * self.inertia / dt
        if abs(need) < 1e-6:
            return
        for i, p in enumerate(self.parts):
            if p.kind == "side" and not p.on and not self.blocked[i]:
                torque = float(cross(self.r[i], np.array(p.facing) * p.type.thrust))
                if torque * need > 0 and abs(torque) > 0.3 * p.type.thrust:
                    self.assist[i] = abs(torque)
        total = sum(self.assist.values())
        if total:
            self.assist = dict.fromkeys(self.assist, min(1.0, abs(need) / total))

    def wheel(self, thruster_torque, dt):
        """Torque from the reaction wheel. Whatever spin it gives the ship it takes on
        itself in the other direction, so the total never changes, and it can only hold
        so much. After that, only thrusters can turn the ship."""
        change = self.wanted_spin_change()
        if not change:
            return 0.0
        torque = change * self.inertia / dt - thruster_torque
        if torque * change <= 0:
            return 0.0
        torque = max(-WHEEL_TORQUE, min(WHEEL_TORQUE, torque))
        held = self.command.wheel
        after = max(-WHEEL_LIMIT, min(WHEEL_LIMIT, held - torque * dt))
        self.command.wheel = after
        return (held - after) / dt

    def ground_forces(self, body, R):
        """World force and torque on each part from resting on or hitting a planet."""
        n = len(self.parts)
        F, T = np.zeros((n, 2)), np.zeros(n)
        centres = self.world_parts()
        arms = CORNERS @ R.T
        points = centres[:, None] + arms
        rel = points - body.pos
        dist = np.sqrt((rel ** 2).sum(-1))
        depth = body.radius - dist
        touch = depth > 0
        count = touch.sum()
        self.landed = bool(count)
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
        grip = np.clip(grip, -GROUND_FRICTION * push, GROUND_FRICTION * push)
        f = push[..., None] * normal - grip[..., None] * tangent
        return f.sum(1), cross(np.broadcast_to(arms, f.shape), f).sum(1)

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
        arm = self.world_parts()[i] - self.pos
        self.vel = self.vel + impulse / self.mass
        self.spin += float(cross(arm, impulse)) / self.inertia
        self.impact[i] += impulse / CONTACT_TIME

    def step(self, world, dt):
        """Advance by dt. Returns (indices of crushed parts, indices of broken welds)."""
        self.age += dt
        self.update_mass()
        R = self.rotation()
        gravity = world.gravity(self.world_parts())   # per part, so tides are felt
        self.steer_with_side_thrusters(dt)
        F = self.engine_forces(dt)
        T = np.zeros(len(self.parts))
        if self.command is not None:
            T[self.parts.index(self.command)] = self.wheel(float(cross(self.r, F).sum()), dt)
        F = F + self.mass_i[:, None] * gravity @ R
        crush = np.sqrt((self.impact ** 2).sum(1))
        self.landed = False
        body = world.nearest_body(self.pos)
        if not body.deadly and np.hypot(*(self.pos - body.pos)) < body.radius + self.radius:
            ground, twist = self.ground_forces(body, R)
            F += ground @ R
            T += twist
            crush = np.maximum(crush, np.sqrt((ground ** 2).sum(1)))

        self.stress = self.weld_loads(F + self.impact @ R, T)
        self.impact[:] = 0

        self.vel = self.vel + R @ F.sum(0) / self.mass * dt
        self.spin += (cross(self.r, F).sum() + T.sum()) / self.inertia * dt
        self.pos = self.pos + self.vel * dt
        self.angle += self.spin * dt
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
            offset = R @ (m @ self.r[keep] / m.sum())
            piece = Craft([self.parts[i] for i in keep], self.pos + offset, self.angle,
                          self.vel + self.spin * perp(offset), self.spin,
                          [(new[a], new[b]) for a, b in joints if a in new])
            if piece.command is None:
                for p in piece.parts:   # nobody at the controls; lit boosters burn on
                    p.on = p.on and p.kind == "booster"
            out.append(piece)
        return out


def full_thrust_stress(parts):
    """Worst weld load when each key group fires on its own, for the editor."""
    craft = Craft(parts, (0, 0))
    worst = np.zeros(len(craft.joints))
    for key in {k for p in parts for k in p.keys}:
        for p in parts:
            p.on = key in p.keys
        worst = np.maximum(worst, craft.weld_loads(craft.engine_forces(0), np.zeros(len(parts))))
    return craft, worst
