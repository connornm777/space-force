"""A level filled with a thick fluid. Everything that moves drags it along and makes waves, and those push other things.

The fluid is worked out on a grid that follows the player. Each cell holds how fast the fluid moves there
(on top of a steady current around the planet) and how compressed it is. Squeezed fluid pushes outwards,
which makes waves, and viscosity smooths everything out. Whatever pushes on the fluid gets the same push back,
so no momentum is made or lost between them, except that part of the exhaust shoots far away. Off the grid only the steady current is left.
"""
import math
import random

import numpy as np

import weapons
from craft import perp
from rail import Slug
from world import DT, Asteroid, Body, World

COLUMNS, ROWS, CELL = 160, 112, 4.0
TICK = 2                             # game steps per step of the fluid
WAVE_SPEED, VISCOSITY, CALMING = 50.0, 8.0, 0.12
DENSITY = 0.03                       # mass per unit of area
FASTEST, DENSEST = 70.0, 0.8         # limits that keep the sums stable
EDGE = 12                            # cells at the rim that swallow waves instead of reflecting them
SHIFT = 6                            # cells the player may get from the middle before the grid moves along

PART_DRAG, ROCK_DRAG = 0.4, 4.0      # force per part and unit of speed; for rocks, slowing per second times radius
SHOT_DRAG, MISSILE_DRAG, SLUG_DRAG = 0.25, 0.25, 0.08
CURRENT, LEE, SHALLOWS = 6.0, 45.0, 60.0      # speed of the steady current; none this close to the ground, and full this much higher
EXHAUST = 0.5                        # share of an engine's push that the fluid close behind it takes up
ROCKS, ROCK_RANGE = 34, 600.0
TRACERS = 420                        # specks that show how the fluid moves


class Fluid(World):
    fluid = own_aim = True
    look_step = 0.08               # shorter, as things slow down so quickly
    map_zoom, radar_range = 0.8, 600.0
    clear_height, low_height, appear_at = 60.0, 30.0, 300.0

    def arrange(self, craft, start):
        self.home = None
        self.bodies = [Body("Atoll", np.zeros(2), 110, 3, math.inf, (120, 150, 110))]
        craft.pos = np.array([0.0, 300.0])
        self.u, self.v, self.h = (np.zeros((COLUMNS, ROWS), np.float32) for _ in range(3))
        rim = np.minimum(*np.meshgrid(*(np.minimum(np.arange(n), np.arange(n)[::-1]) for n in (COLUMNS, ROWS)), indexing="ij"))
        self.calm = (1 - 0.25 * np.clip(1 - rim / EDGE, 0, 1) ** 2).astype(np.float32) * (1 - CALMING * DT * TICK)
        self.tick = 0
        self.place_grid(np.round(craft.pos / CELL).astype(int) - (COLUMNS // 2, ROWS // 2))
        craft.vel = self.current(craft.pos[None])[0]
        self.tracers = self.corner_pos() + np.random.uniform(0, 1, (TRACERS, 2)) * (COLUMNS * CELL, ROWS * CELL)
        for _ in range(3 * ROCKS):
            self.add_rock(40.0)

    # ------------------------------------------------------------ the fluid itself

    def corner_pos(self):
        return self.corner * CELL

    def place_grid(self, corner):
        """Put the lower left cell here, and look up what never changes at each cell."""
        self.corner = corner
        x = (corner[0] + np.arange(COLUMNS) + 0.5) * CELL
        y = (corner[1] + np.arange(ROWS) + 0.5) * CELL
        cells = np.stack(np.meshgrid(x, y, indexing="ij"), -1)
        steady = self.current(cells.reshape(-1, 2)).reshape(COLUMNS, ROWS, 2).astype(np.float32)
        self.steady_u, self.steady_v = steady[..., 0], steady[..., 1]
        self.solid = np.hypot(cells[..., 0], cells[..., 1]) < self.bodies[0].radius

    def current(self, points):
        """The steady part of the flow: slowly round the planet, clockwise."""
        r = np.maximum(np.sqrt((points ** 2).sum(-1, keepdims=True)), 1e-6)
        speed = CURRENT * np.clip((r - self.bodies[0].radius - LEE) / SHALLOWS, 0, 1)
        return -perp(points / r) * speed

    def still(self, pos):
        return self.current(pos[None])[0]

    def spots(self, points):
        """The four cells around each point and how much each counts. Points off the grid count for nothing."""
        at = points / CELL - self.corner - 0.5
        low = np.floor(at).astype(int)
        part = at - low
        inside = ((low >= 0) & (low < (COLUMNS - 1, ROWS - 1))).all(-1)
        low = np.where(inside[:, None], low, 0)
        for dx in (0, 1):
            for dy in (0, 1):
                share = (part[:, 0] if dx else 1 - part[:, 0]) * (part[:, 1] if dy else 1 - part[:, 1])
                yield low[:, 0] + dx, low[:, 1] + dy, share * inside

    def flow(self, points):
        """How fast the fluid moves at each point."""
        total = self.current(points)
        for i, j, share in self.spots(points):
            total[:, 0] += self.u[i, j] * share
            total[:, 1] += self.v[i, j] * share
        return total

    def shove(self, points, impulses):
        """Give the fluid these pushes (mass times speed) at these points."""
        change = impulses / (DENSITY * CELL ** 2)
        for i, j, share in self.spots(points):
            np.add.at(self.u, (i, j), change[:, 0] * share)
            np.add.at(self.v, (i, j), change[:, 1] * share)

    def shock(self, pos, strength, radius):
        """Squeeze the fluid around a point. It springs back as a round wave."""
        x = (self.corner[0] + np.arange(COLUMNS) + 0.5) * CELL - pos[0]
        y = (self.corner[1] + np.arange(ROWS) + 0.5) * CELL - pos[1]
        self.h += strength * np.exp(-(x[:, None] ** 2 + y[None] ** 2) / radius ** 2).astype(np.float32)

    def move_fluid(self, dt):
        u, v, h = self.u, self.v, self.h
        k = dt / CELL
        # the flow carries itself along, which makes wakes curl up
        across, up = (u + self.steady_u)[1:-1, 1:-1] * k, (v + self.steady_v)[1:-1, 1:-1] * k
        east, west = np.minimum(across, 0), np.maximum(across, 0)
        north, south = np.minimum(up, 0), np.maximum(up, 0)
        thick = VISCOSITY * dt / CELL ** 2
        changes = []
        for f in (u, v):
            c = f[1:-1, 1:-1]
            right, left, above, below = f[2:, 1:-1] - c, c - f[:-2, 1:-1], f[1:-1, 2:] - c, c - f[1:-1, :-2]
            changes.append((thick - east) * right - (thick + west) * left + (thick - north) * above - (thick + south) * below)
        for f, change in zip((u, v), changes):
            f[1:-1, 1:-1] += change
        # squeezed fluid pushes outwards, and fluid that flows together is squeezed
        u[:-1] -= WAVE_SPEED ** 2 * k * (h[1:] - h[:-1])
        v[:, :-1] -= WAVE_SPEED ** 2 * k * (h[:, 1:] - h[:, :-1])
        u[self.solid] = v[self.solid] = 0
        np.clip(u, -FASTEST, FASTEST, out=u)
        np.clip(v, -FASTEST, FASTEST, out=v)
        h[1:] -= k * (u[1:] - u[:-1])
        h[:, 1:] -= k * (v[:, 1:] - v[:, :-1])
        np.clip(h, -DENSEST, DENSEST, out=h)
        for f in (u, v, h):
            f *= self.calm

    def follow_player(self):
        """Move the grid along in whole cells, so nothing in it changes."""
        if self.player is None:
            return
        want = np.round(self.player.pos / CELL).astype(int) - (COLUMNS // 2, ROWS // 2)
        step = want - self.corner
        if abs(step).max() < SHIFT:
            return
        for name in "uvh":
            old, new = getattr(self, name), np.zeros((COLUMNS, ROWS), np.float32)
            if abs(step[0]) < COLUMNS and abs(step[1]) < ROWS:
                here = tuple(slice(max(0, -s), n - max(0, s)) for s, n in zip(step, (COLUMNS, ROWS)))
                there = tuple(slice(max(0, s), n - max(0, -s)) for s, n in zip(step, (COLUMNS, ROWS)))
                new[here] = old[there]
            setattr(self, name, new)
        self.place_grid(want)

    def step(self):
        super().step()
        for pos, age in self.blasts:
            if age <= 1.5 * DT:              # it has just gone off
                self.shock(pos, 0.8, 20.0)
        self.tick += 1
        if self.tick % TICK == 0:
            self.follow_player()
            self.move_fluid(DT * TICK)
            size = np.array([COLUMNS, ROWS]) * CELL
            moved = self.tracers + self.flow(self.tracers) * DT * TICK - self.corner_pos()
            self.tracers = moved % size + self.corner_pos()          # out at one side, in at the other

    # ------------------------------------------------------------ things in the fluid

    def drag_on(self, craft, spots, engines, dt):
        """The force of the fluid on each part of a ship. What the parts and the exhaust do to the fluid is done here too."""
        speeds = craft.vel + craft.spin * perp(spots - craft.pos)
        force = PART_DRAG * (self.flow(spots) - speeds)
        firing = np.flatnonzero((engines ** 2).sum(1) > 0)
        points, pushes = spots, -force * dt
        if len(firing):
            thrust = engines[firing]
            behind = spots[firing] - 1.5 * thrust / np.sqrt((thrust ** 2).sum(1, keepdims=True))
            points, pushes = np.vstack([points, behind]), np.vstack([pushes, -EXHAUST * thrust * dt])
        self.shove(points, pushes)
        return force

    @staticmethod
    def slowing(thing):
        """How quickly something other than a real ship gives in to the flow, per second."""
        if hasattr(thing, "parts"):
            return PART_DRAG * len(thing.parts) / thing.mass
        if hasattr(thing, "fuel"):
            return MISSILE_DRAG
        if isinstance(thing, Slug):
            return SLUG_DRAG
        return 0.4 if getattr(thing, "ship", False) else ROCK_DRAG / thing.size

    def sinks(self, thing):
        """Ships and slugs feel the planet's gravity. Rocks and missiles float."""
        return isinstance(thing, Slug) or hasattr(thing, "parts") or getattr(thing, "ship", False)

    def coast(self, thing, dt):
        push = self.slowing(thing) * (self.flow(thing.pos[None])[0] - thing.vel)
        if self.sinks(thing):
            push = push + self.gravity(thing.pos[None])[0]
        thing.vel = thing.vel + push * dt
        thing.pos = thing.pos + thing.vel * dt
        return dt

    def move_asteroids(self, dt):
        rocks = self.asteroids
        if not rocks:
            return
        pos, vel = np.array([a.pos for a in rocks]), np.array([a.vel for a in rocks])
        size, mass = np.array([a.size for a in rocks]), np.array([a.mass for a in rocks])
        change = (ROCK_DRAG / size)[:, None] * (self.flow(pos) - vel) * dt
        pushes = -change * mass[:, None] / 4
        reach = 0.6 * size[:, None]
        for way in ((1, 0), (-1, 0), (0, 1), (0, -1)):            # spread over the whole rock
            self.shove(pos + reach * way, pushes)
        vel = vel + change
        for a, p, v in zip(rocks, pos + vel * dt, vel):
            a.pos, a.vel = p, v
            a.angle += a.spin * dt
            a.glow = max(0.0, a.glow - dt)
            self.land_asteroid(a, self.bodies[0])

    def move_bullets(self, dt):
        if self.bullets:
            vel = np.array([b.vel for b in self.bullets])
            pos = np.array([b.pos for b in self.bullets])
            change = SHOT_DRAG * dt * (self.flow(pos) - vel)
            self.shove(pos, -change * 40 * np.array([[b.mass] for b in self.bullets]))      # far more than their real wake, so that it shows
            for b, c in zip(self.bullets, change):
                b.vel = b.vel + c
        weapons.move_bullets(self, dt)

    def shatter(self, a, push, scores=True):
        pieces = super().shatter(a, push, scores)
        self.shock(a.pos, 0.06 * a.size, 2 + a.size)
        return pieces

    def predict(self, craft, steps=205, longest=20.0):
        """See World.predict. It knows the steady current but no waves, which come and go."""
        x, y = map(float, craft.pos)
        vx, vy = map(float, craft.vel)
        body, slow, sinks, points = self.bodies[0], self.slowing(craft), self.sinks(craft), []
        dt = min(longest, 0.15)
        for _ in range(steps):
            r = max(math.hypot(x, y), 1e-6)
            if r < body.radius:
                return points, body
            speed = CURRENT * max(0.0, min(1.0, (r - body.radius - LEE) / SHALLOWS)) / r
            g = body.mu / r ** 3 if sinks else 0.0
            vx += (slow * (speed * y - vx) - g * x) * dt
            vy += (slow * (-speed * x - vy) - g * y) * dt
            x, y = x + vx * dt, y + vy * dt
            points.append((x, y))
        return points, None

    def fall_all(self, things, pos, vel, ahead):
        body = self.bodies[0]
        r = np.maximum(np.sqrt((pos ** 2).sum(1, keepdims=True)), 1e-6)
        slow = np.array([self.slowing(t) for t in things])[:, None]
        sinks = np.array([self.sinks(t) for t in things])[:, None]
        pull = slow * (self.current(pos) - vel) - sinks * body.mu / r ** 3 * pos
        return pull, np.ones(len(pos)), r[:, 0] < body.radius

    def intercept(self, start, vel, thing, speed=weapons.BULLET_SPEED):
        """See weapons.intercept. Here bullets slow down on the way."""
        from radar import Contact
        ghost, step, t, before = Contact(thing), 0.1, 0.0, None
        while t < weapons.BULLET_LIFE:
            self.coast(ghost, step)
            t += step
            shot = (ghost.pos - start) * SHOT_DRAG / (1 - math.exp(-SHOT_DRAG * t)) - vel
            spare = math.hypot(*shot) - speed
            if spare <= 0:
                if before:
                    shot = before[0] + (shot - before[0]) * before[1] / (before[1] - spare)
                return start + shot / math.hypot(*shot) * math.hypot(*(ghost.pos - start))
            before = shot, spare
        return None

    def add_rock(self, least):
        if len(self.asteroids) >= ROCKS or self.player is None:
            return
        a, r = random.uniform(0, 2 * math.pi), ROCK_RANGE * math.sqrt(random.uniform(0, 1))
        pos = self.player.pos + r * np.array([math.cos(a), math.sin(a)])
        if r > least and self.altitude(pos, self.bodies[0]) > 15:
            self.asteroids.append(Asteroid(pos, self.current(pos[None])[0], random.uniform(1.5, 6)))

    def populate(self):
        if self.player is None:
            return
        here = self.player.pos
        self.asteroids = [a for a in self.asteroids if self.away(a.pos) < 1.1 * ROCK_RANGE]
        self.add_rock(0.75 * ROCK_RANGE)
