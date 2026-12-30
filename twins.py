"""Two black holes circling each other. Both pull on everything at once, and both bend light."""
import math
import random

import numpy as np

import weapons
from craft import perp
from world import DT, MAX_CLOCK_RATIO, MIN_CLOCK, Asteroid, Body, World

APART = 800.0                       # distance between the two
HORIZON, SURFACE_GRAVITY = 32.0, 1406.0      # gives the same speed of light as the single hole has
START = 1500.0                      # the player's first orbit, around both
ROCKS, ROCK_DELAY = 24, 2.0
FORGET = 3500.0


class Twins(World):
    own_light = True
    map_zoom = 0.16
    radar_range = 2000.0           # to see both holes while still far out

    def arrange(self, craft, start):
        self.home = None
        self.bodies = [Body(name, np.zeros(2), HORIZON, SURFACE_GRAVITY, math.inf, (0, 0, 0), deadly=True, hole=True)
                       for name in ("Castor", "Pollux")]
        self.phase = math.radians(25)
        self.threaded, self.side = 0, None       # times the player went between them, and which side they are on
        self.meeting = []                        # where the holes will be when the player gets closest to the middle
        self.place_holes()
        craft.pos = np.array([0.0, START])
        craft.vel = np.array([self.orbit_speed(START), 0.0])
        for _ in range(ROCKS // 2):
            self.add_rock()

    # ------------------------------------------------------------ the dance

    @property
    def rate(self):
        """How fast they go round, from their masses. Clockwise, like everything else."""
        return -math.sqrt(sum(b.mu for b in self.bodies) / APART ** 3)

    def holes_at(self, phase):
        """Their positions, as plain numbers. The heavier one stays closer to the middle, which never moves."""
        a, b = self.bodies
        share = b.mu / (a.mu + b.mu)
        x, y = APART * math.cos(phase), APART * math.sin(phase)
        return (-share * x, -share * y), ((1 - share) * x, (1 - share) * y)

    def place_holes(self):
        for b, pos in zip(self.bodies, self.holes_at(self.phase)):
            b.pos = np.array(pos)

    def step(self):
        self.phase += self.rate * DT
        self.place_holes()
        super().step()
        self.watch_gap()

    def watch_gap(self):
        """Count every time the player crosses the line between the two holes."""
        if self.player is None:
            return
        a, b = self.bodies
        line = (b.pos - a.pos) / APART
        rel = self.player.pos - a.pos
        side = float(line[0] * rel[1] - line[1] * rel[0]) > 0
        if self.side is not None and side != self.side and a.radius < rel @ line < APART - b.radius:
            self.threaded += 1
        self.side = side

    def orbit_speed(self, r):
        """For an orbit around both, from far enough away to see them as one."""
        return math.sqrt(sum(b.mu for b in self.bodies) / r)

    def orbit_at(self, pos):
        r = max(math.hypot(*pos), 1e-6)
        return -perp(pos / r) * self.orbit_speed(r)

    # ------------------------------------------------------------ gravity, clocks and light

    def nearest_body(self, pos):
        return min(self.bodies, key=lambda b: math.hypot(pos[0] - b.pos[0], pos[1] - b.pos[1]) - b.radius)

    def gravity(self, points):
        total = np.zeros_like(points, dtype=float)
        for b in self.bodies:
            rel = points - b.pos
            r = np.maximum(np.sqrt((rel ** 2).sum(-1, keepdims=True)), 1e-6)
            total -= b.pull(r) * rel / r
        return total

    def pull_at(self, x, y, holes):
        """The same for a single point, with the holes at the given places."""
        ax = ay = 0.0
        for b, (bx, by) in zip(self.bodies, holes):
            dx, dy = x - bx, y - by
            r = max(math.hypot(dx, dy), 1e-6)
            g = b.mu / max(r - b.radius, 0.05 * b.radius) ** 2 / r
            ax, ay = ax - g * dx, ay - g * dy
        return ax, ay

    def clock_at(self, pos):
        slow = sum(b.radius / max(math.hypot(*(pos - b.pos)), b.radius) for b in self.bodies)
        return max(MIN_CLOCK, math.sqrt(max(0.0, 1 - slow)))

    def clock_ratio(self, pos):
        if self.player is None:
            return 1.0
        return min(MAX_CLOCK_RATIO, self.clock_at(pos) / self.clock_at(self.player.pos))

    def coast(self, thing, dt):
        local = dt * self.clock_ratio(thing.pos)
        thing.vel = thing.vel + np.array(self.pull_at(*thing.pos.tolist(), [b.pos.tolist() for b in self.bodies])) * local
        self.limit_speed(thing)
        thing.pos = thing.pos + thing.vel * local
        return local

    def fall_all(self, things, pos, vel, ahead):
        pull, slow, inside = np.zeros_like(pos), np.zeros(len(pos)), np.zeros(len(pos), bool)
        for b, hole in zip(self.bodies, self.holes_at(self.phase + self.rate * ahead)):
            rel = pos - hole
            r = np.maximum(np.sqrt((rel ** 2).sum(1)), 1e-6)
            pull -= (b.pull(r) / r)[:, None] * rel
            slow += b.radius / np.maximum(r, b.radius)
            inside |= r < b.radius
        return pull, np.maximum(MIN_CLOCK, np.sqrt(np.maximum(0.0, 1 - slow))), inside

    def predict(self, craft, steps=205, longest=20.0):
        """See World.predict. The holes move on while the ship does."""
        x, y = map(float, craft.pos)
        vx, vy = map(float, craft.vel)
        rate, phase, points = self.rate, self.phase, []
        closest, meeting = math.hypot(x, y), []
        for _ in range(steps):
            holes = self.holes_at(phase)
            near = math.inf
            for b, (bx, by) in zip(self.bodies, holes):
                r = math.hypot(x - bx, y - by)
                if r < b.radius:
                    if craft is self.player:
                        self.meeting = holes
                    return points, b
                near = min(near, r)
            dt = min(longest, 0.5, max(0.02, 0.03 * near / max(math.hypot(vx, vy), 1.0)))
            ax, ay = self.pull_at(x, y, holes)
            vx, vy = vx + ax * dt, vy + ay * dt
            x, y = x + vx * dt, y + vy * dt
            phase += rate * dt
            points.append((x, y))
            if math.hypot(x, y) < closest:
                closest, meeting = math.hypot(x, y), self.holes_at(phase)
        if craft is self.player:
            self.meeting = meeting if closest < 1.2 * APART else []
        return points, None

    def light_path(self, start, ray):
        """The bending by one hole is exact, see weapons.light_path. Here the two are added up."""
        x, y, vx, vy = map(float, (*start, *ray))
        points, travelled = [(x, y)], 0.0
        while travelled < weapons.LASER_RANGE:
            near, ax, ay = math.inf, 0.0, 0.0
            for b in self.bodies:
                dx, dy = x - b.pos[0], y - b.pos[1]
                r = math.hypot(dx, dy)
                near = min(near, r - 0.95 * b.radius)
                pull = -1.5 * b.radius * (dx * vy - dy * vx) ** 2 / r ** 5
                ax, ay = ax + pull * dx, ay + pull * dy
            if near < 0:
                break
            length = min(15.0, 0.05 * (near + HORIZON))
            step = length / math.hypot(vx, vy)
            vx, vy = vx + ax * step, vy + ay * step
            x, y = x + vx * step, y + vy * step
            points.append((x, y))
            travelled += length
        return np.array(points)

    # ------------------------------------------------------------ rocks

    def add_rock(self):
        """A rock from outside, too slow to stay in orbit around the pair."""
        a, r = random.uniform(0, 2 * math.pi), random.uniform(1400, 2200)
        out = np.array([math.cos(a), math.sin(a)])
        if self.distance(out * r, self.player.pos if self.player else np.zeros(2)) > 200:
            speed = self.orbit_speed(r) * random.uniform(0.3, 0.9)
            self.asteroids.append(Asteroid(out * r, -perp(out) * speed, random.uniform(1.5, 6)))

    def populate(self):
        self.asteroids = [a for a in self.asteroids if math.hypot(*a.pos) < FORGET]
        self.spawn_wait -= DT
        if self.spawn_wait <= 0 and len(self.asteroids) < ROCKS:
            self.spawn_wait = ROCK_DELAY
            self.add_rock()
