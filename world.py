"""The solar system, asteroids, bullets, and everything that happens between them."""
import math
import random
from dataclasses import dataclass

import numpy as np

from craft import GUN_DELAY, GUN_KICK, SEPARATOR_KICK, Craft, cross, perp

DT = 1 / 60
PART_RADIUS = 0.45
BULLET_SPEED, BULLET_LIFE = 120.0, 3.0
ASTEROID_RANGE, ASTEROID_MAX = 600.0, 36
REFUEL_RATE = 0.8          # per tank per second while landed


@dataclass
class Body:
    name: str
    pos: np.ndarray
    radius: float
    surface_gravity: float
    reach: float               # inside this distance only this body pulls on you
    color: tuple
    deadly: bool = False
    belt: tuple = None         # (inner, outer) radius of an asteroid belt

    @property
    def mu(self):
        return self.surface_gravity * self.radius ** 2


def make_bodies():
    b = lambda name, x, y, *rest, **kw: Body(name, np.array([x, y], float), *rest, **kw)
    bodies = [
        b("Sun", 0, 0, 2500, 15, math.inf, (255, 215, 120), deadly=True, belt=(17000, 21000)),
        b("Home", 26000, 0, 600, 6, 6000, (70, 130, 190), belt=(1100, 1800)),
        b("Pebble", 28600, 1500, 180, 2, 700, (150, 150, 155)),
        b("Rust", -9000, 14000, 450, 4, 4000, (190, 95, 60)),
        b("Goliath", -22000, -24000, 1600, 10, 12000, (200, 165, 120), belt=(2500, 4500)),
        b("Maw", 38000, 30000, 120, 2100, 10000, (0, 0, 0), deadly=True),
    ]
    return sorted(bodies, key=lambda body: body.reach)


class Asteroid:
    def __init__(self, pos, vel, radius):
        self.pos, self.vel, self.radius = np.array(pos, float), np.array(vel, float), radius
        self.mass = 0.6 * math.pi * radius ** 2
        self.angle, self.spin = random.uniform(0, 6.28), random.uniform(-0.6, 0.6)
        self.shade = random.randint(95, 160)
        n = 11
        self.shape = [(2 * math.pi * k / n, random.uniform(0.82, 1.1)) for k in range(n)]


class World:
    def __init__(self, parts, start="pad"):
        self.bodies = make_bodies()
        self.home = next(b for b in self.bodies if b.name == "Home")
        self.asteroids, self.bullets, self.sparks = [], [], []
        self.score, self.time, self.events = 0, 0.0, []
        craft = Craft(parts, (0, 0))
        if start == "pad":
            low = craft.r[:, 1].min() - 0.5
            craft.pos = self.home.pos + (0, self.home.radius - low)
        else:
            r = self.home.radius + 250
            craft.pos = self.home.pos + (0, r)
            craft.vel = np.array([math.sqrt(self.home.mu / r), 0.0])
        self.player, self.crafts = craft, [craft]

    # ------------------------------------------------------------ gravity

    def nearest_body(self, pos):
        """The body whose pull applies here (smallest reach that contains pos)."""
        for b in self.bodies:
            if math.hypot(pos[0] - b.pos[0], pos[1] - b.pos[1]) < b.reach:
                return b

    def gravity(self, points):
        """Acceleration at each point; all points must be close together."""
        b = self.nearest_body(points[0])
        rel = points - b.pos
        r2 = np.maximum((rel ** 2).sum(-1, keepdims=True), 1.0)
        return -b.mu * rel / (r2 * np.sqrt(r2))

    def predict(self, craft, steps=205):
        """Points along the unpowered path ahead, and the body it hits, if any."""
        x, y = map(float, craft.pos)
        vx, vy = map(float, craft.vel)
        points = []
        for _ in range(steps):
            b = self.nearest_body((x, y))
            dx, dy = x - b.pos[0], y - b.pos[1]
            r = math.hypot(dx, dy)
            if r < b.radius:
                return points, b
            dt = min(20.0, max(0.05, 0.03 * r / max(math.hypot(vx, vy), math.sqrt(b.mu / r))))
            g = -b.mu / r ** 3
            vx, vy = vx + g * dx * dt, vy + g * dy * dt
            x, y = x + vx * dt, y + vy * dt
            points.append((x, y))
        return points, None

    # ------------------------------------------------------------ pilot input

    def press(self, key):
        """A key went down: toggles, one-shot parts."""
        craft = self.player
        if craft is None:
            return
        fired = []
        for i, p in enumerate(craft.parts):
            if key not in p.keys:
                continue
            if p.kind == "booster":
                p.on = True
            elif p.kind == "separator":
                if not p.used:
                    fired.append(i)
            elif p.toggle:
                p.on = not p.on
        if fired:
            self.separate(craft, fired)

    def hold(self, keys, turn):
        """Keys currently held down."""
        if self.player is None:
            return
        self.player.turn = turn
        for p in self.player.parts:
            if not p.toggle and p.kind not in ("booster", "separator"):
                p.on = any(k in keys for k in p.keys)

    def separate(self, craft, fired):
        cut, kicks = set(), []
        for i in fired:
            p = craft.parts[i]
            p.used = True
            ahead = (p.x + p.facing[0], p.y + p.facing[1])
            for k, (a, b) in enumerate(craft.joints):
                other = b if a == i else a if b == i else None
                if other is not None and (craft.parts[other].x, craft.parts[other].y) == ahead:
                    cut.add(k)
                    kicks.append((p, craft.parts[other]))
        R = craft.rotation()
        pieces = self.break_up(craft, (), cut)
        owner = {id(p): (c, i) for c in pieces for i, p in enumerate(c.parts)}
        for near, far in kicks:
            (c1, i1), (c2, i2) = owner[id(near)], owner[id(far)]
            if c1 is not c2:
                push = R @ np.array(near.facing, float) * SEPARATOR_KICK
                c1.hit(i1, -push)
                c2.hit(i2, push)
        self.events.append("Stage separated" if len(pieces) > 1 else "Separator fired, but the stage is still held")

    # ------------------------------------------------------------ simulation

    def step(self):
        dt = DT
        self.time += dt
        for craft in list(self.crafts):
            crushed, broken = craft.step(self, dt)
            self.fire_guns(craft, dt)
            if craft.landed and craft is self.player and np.hypot(*craft.vel) < 1:
                for p in craft.parts:
                    if p.kind == "tank":
                        p.fuel = min(p.type.fuel, p.fuel + REFUEL_RATE * dt)
            body = self.nearest_body(craft.pos)
            if body.deadly and np.hypot(*(craft.pos - body.pos)) < body.radius + craft.radius:
                crushed = np.flatnonzero(np.hypot(*(craft.world_parts() - body.pos).T) < body.radius)
            if len(crushed) or len(broken):
                if craft is self.player:
                    self.events.append(f"Lost {len(crushed)} part(s)" if len(crushed) else "A weld snapped!")
                self.break_up(craft, crushed, broken)
        self.move_asteroids(dt)
        self.move_bullets(dt)
        self.collide()
        self.populate()
        for s in self.sparks:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            s[4] -= dt
        self.sparks = [s for s in self.sparks[-300:] if s[4] > 0]
        if self.player:
            self.crafts = [c for c in self.crafts if c is self.player or
                           (c.age < 120 and np.hypot(*(c.pos - self.player.pos)) < 3000)][-40:]
            if self.player not in self.crafts:
                self.crafts.append(self.player)

    def break_up(self, craft, dead_parts, dead_joints):
        world = craft.world_parts()
        for i in dead_parts:
            self.burst(world[i], craft.vel, 14)
        for k in dead_joints:
            self.burst(world[list(craft.joints[k])].mean(0), craft.vel, 4)
        pieces = craft.pieces(dead_parts, dead_joints)
        at = self.crafts.index(craft)
        self.crafts[at:at + 1] = pieces
        if craft is self.player:
            self.player = next((c for c in pieces if c.command), None)
            if self.player:
                self.player.turn = craft.turn
            else:
                self.events.append("Command module destroyed")
        return pieces

    def burst(self, pos, vel, n):
        for _ in range(n):
            a, s = random.uniform(0, 6.28), random.uniform(1, 9)
            self.sparks.append([pos[0], pos[1], vel[0] + s * math.cos(a), vel[1] + s * math.sin(a),
                                random.uniform(0.3, 1.0)])

    def fire_guns(self, craft, dt):
        for i, p in enumerate(craft.parts):
            if p.kind != "gun":
                continue
            p.cooldown -= dt
            if p.on and p.cooldown <= 0:
                p.cooldown = GUN_DELAY
                aim = craft.rotation() @ np.array(p.facing, float)
                muzzle = craft.world_parts()[i] + aim * 0.6
                vel = craft.velocity_at(muzzle) + aim * BULLET_SPEED
                self.bullets.append([muzzle, vel, BULLET_LIFE])
                craft.hit(i, -aim * GUN_KICK)

    def move_bullets(self, dt):
        alive = []
        for b in self.bullets:
            pos, vel, life = b
            new = pos + vel * dt
            target = self.first_hit(pos, vel, dt)
            body = self.nearest_body(new)
            b[0], b[2] = new, life - dt
            if target:
                self.shatter(target, vel)
            elif b[2] > 0 and np.hypot(*(new - body.pos)) > body.radius:
                alive.append(b)
        self.bullets = alive

    def first_hit(self, pos, vel, dt):
        """The asteroid a bullet passes through this step (in the asteroid's own frame)."""
        for a in self.asteroids:
            path, rel = (vel - a.vel) * dt, a.pos - pos
            t = max(0.0, min(1.0, float(rel @ path) / max(float(path @ path), 1e-9)))
            if np.hypot(*(rel - t * path)) < a.radius:
                return a

    def shatter(self, a, push):
        self.asteroids.remove(a)
        self.burst(a.pos, a.vel, 10)
        self.score += 10
        if a.radius > 2.2:
            side = perp(push / max(np.hypot(*push), 1e-9))
            for s in (-1, 1):
                self.asteroids.append(Asteroid(a.pos + side * s * a.radius * 0.6,
                                               a.vel + side * s * random.uniform(2, 6), a.radius * 0.62))

    def move_asteroids(self, dt):
        for a in self.asteroids:
            a.vel += self.gravity(a.pos[None])[0] * dt
            a.pos += a.vel * dt
            a.angle += a.spin * dt

    def populate(self):
        """Keep asteroids around the player: thick in belts, thin in open space."""
        if self.player is None:
            return
        here = self.player.pos
        def keep(a):
            b = self.nearest_body(a.pos)
            return (np.hypot(*(a.pos - here)) < ASTEROID_RANGE * 1.1
                    and np.hypot(*(a.pos - b.pos)) > b.radius + a.radius)
        self.asteroids = [a for a in self.asteroids if keep(a)]
        body = self.nearest_body(here)
        r = np.hypot(*(here - body.pos))
        if r < body.radius + 200:
            return
        belt = body.belt and body.belt[0] < r < body.belt[1]
        if len(self.asteroids) >= (ASTEROID_MAX if belt else ASTEROID_MAX // 4):
            return
        a = random.uniform(0, 2 * math.pi)
        pos = here + random.uniform(0.7, 1.0) * ASTEROID_RANGE * np.array([math.cos(a), math.sin(a)])
        body = self.nearest_body(pos)
        rel = pos - body.pos
        r = np.hypot(*rel)
        if r < body.radius + 150:
            return
        orbit = -perp(rel / r) * math.sqrt(body.mu / r)   # clockwise, like the orbit start
        self.asteroids.append(Asteroid(pos, orbit + np.random.uniform(-4, 4, 2), random.uniform(1.2, 7)))

    # ------------------------------------------------------------ collisions

    def collide(self):
        for c in self.crafts:
            for a in self.asteroids:
                gap = a.pos - c.pos
                if math.hypot(gap[0], gap[1]) > c.radius + a.radius:
                    continue
                centres = c.world_parts()
                rel = a.pos - centres
                dist = np.hypot(*rel.T)
                i = int(dist.argmin())
                depth = a.radius + PART_RADIUS - dist[i]
                if depth <= 0:
                    continue
                n = rel[i] / max(dist[i], 1e-6)
                point = centres[i] + n * PART_RADIUS
                j = self.impulse(c, point, n, a.vel, 1 / a.mass)
                if j:
                    c.hit(i, -n * j)
                    a.vel = a.vel + n * j / a.mass
                share = a.mass / (a.mass + c.mass)
                c.pos = c.pos - n * depth * share
                a.pos = a.pos + n * depth * (1 - share)
        for k, c in enumerate(self.crafts):
            for d in self.crafts[k + 1:]:
                gap = d.pos - c.pos
                if math.hypot(gap[0], gap[1]) > c.radius + d.radius:
                    continue
                pc, pd = c.world_parts(), d.world_parts()
                rel = pd[None] - pc[:, None]
                dist = np.sqrt((rel ** 2).sum(-1))
                i, m = np.unravel_index(dist.argmin(), dist.shape)
                depth = 2 * PART_RADIUS - dist[i, m]
                if depth <= 0:
                    continue
                n = rel[i, m] / max(dist[i, m], 1e-6)
                point = pc[i] + n * PART_RADIUS
                arm = float(cross(point - d.pos, n))
                j = self.impulse(c, point, n, d.velocity_at(point), 1 / d.mass + arm ** 2 / d.inertia)
                if j:
                    c.hit(i, -n * j)
                    d.hit(m, n * j)
                share = d.mass / (c.mass + d.mass)
                c.pos = c.pos - n * depth * share
                d.pos = d.pos + n * depth * (1 - share)

    @staticmethod
    def impulse(c, point, n, other_vel, other_inv_mass):
        closing = float((c.velocity_at(point) - other_vel) @ n)
        if closing <= 0:
            return 0.0
        arm = float(cross(point - c.pos, n))
        return 1.2 * closing / (1 / c.mass + arm ** 2 / c.inertia + other_inv_mass)
