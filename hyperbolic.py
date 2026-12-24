"""A level in hyperbolic space, where parallel lines drift apart and there is always more room further out.

Everything is kept on the Poincare disk: a flat picture of the whole endless plane inside a circle
of radius DISK. The picture is always centred on the player, and moved along with them after every
step by an exact symmetry of the space. That has three useful effects:

- Close to the player the picture is as good as flat, so the ship flies and breaks as it always does.
- Straight lines through the player look straight. All others look like arcs of circles.
- A thing at distance d looks smaller by the factor `scale`, and that is all: angles are true.

Positions and velocities are therefore those in the picture, while masses, forces and ship designs
stay real. The rest of the game asks World.scale, distance and toward where that matters.
Points are complex numbers in here, because the symmetries are then short formulas.
"""
import math
import random
from dataclasses import dataclass

import numpy as np

import weapons
from world import DT, Asteroid, Body, World

CURVE = 60.0                 # radius of curvature: things get strange over about this distance
DISK = 2 * CURVE
PLANETS, PLANET_NEAR, PLANET_FAR, PLANET_LOST = 5, 200.0, 300.0, 600.0
PLANET_GAP = 170.0           # least distance between two planets
ROCKS, ROCK_RANGE = 38, 230.0
LOST = 480.0                 # bullets, missiles and ships further away than this are forgotten
NAMES = ["Escher", "Bolyai", "Lobachevsky", "Beltrami", "Poincare", "Klein", "Coxeter", "Gauss", "Thurston", "Riemann"]
COLORS = [(190, 120, 90), (110, 150, 120), (150, 130, 190), (190, 170, 110), (90, 140, 180)]


def z(p):
    return complex(p[0], p[1])


def xy(w):
    return np.array([w.real, w.imag])


def picture(d):
    """How far from the centre of the disk something at distance d is drawn."""
    return DISK * math.tanh(d / DISK)


def real(r):
    """The distance of something drawn at r from the centre."""
    return DISK * math.atanh(min(r / DISK, 1 - 1e-15))


def away(d, angle):
    return picture(d) * complex(math.cos(angle), math.sin(angle))


@dataclass
class Planet(Body):
    size: float = 0.0             # its real radius
    heart: complex = 0j           # its real middle, which is not the middle of the circle in the picture

    def redraw(self):
        """Circles stay circles in the picture, but their middle shifts outwards."""
        r = abs(self.heart)
        d, way = real(r), self.heart / r if r > 1e-9 else 1
        near, far = picture(d - self.size), picture(d + self.size)
        self.pos, self.radius = xy(way * (near + far) / 2), (far - near) / 2
        self.x, self.y = float(self.pos[0]), float(self.pos[1])          # quicker to read than an array

    def pull(self, d):
        """Gravity spreads out over circles that grow like sinh, so it fades far faster than in flat space."""
        d = np.clip(d, self.size * 0.5, 20 * CURVE)
        return self.mu / np.sinh(d / CURVE) ** 2

    @property
    def mu(self):
        return self.surface_gravity * math.sinh(self.size / CURVE) ** 2

    def orbit_speed(self, d):
        return math.sqrt(self.pull(d) * CURVE * math.tanh(d / CURVE))


class Hyperbolic(World):
    curved = own_light = own_aim = True
    start_zoom = 7.0              # far enough out to see that something is off
    clear_height = 70.0           # hostile ships come once the player is this far above a planet
    low_height = 25.0             # and climb when they are below this themselves
    appear_at = 240.0

    def arrange(self, craft, start):
        self.home = None
        self.frame, self.flipped = (1 + 0j, 0j), False      # where the floor tiles are, see floor_tiles
        self.names = random.sample(NAMES, len(NAMES))
        first = self.planet(away(95.0, -math.pi / 2), 60.0)
        first.surface_gravity = 5.0
        self.bodies = [first]
        craft.vel = np.array([first.orbit_speed(95.0), 0.0])
        while len(self.bodies) < PLANETS:
            self.add_planet()
        for _ in range(ROCKS):
            self.add_rock(self.random_distance(75.0, ROCK_RANGE), random.uniform(0, 2 * math.pi), math.pi)
        self.rescale()

    def planet(self, heart, size):
        name = self.names.pop(0)
        self.names.append(name)
        p = Planet(name, np.zeros(2), size, random.uniform(3, 6), math.inf, random.choice(COLORS), size=size, heart=heart)
        p.redraw()
        return p

    # ------------------------------------------------------------ geometry

    def scale(self, pos):
        return 1 - (pos[0] ** 2 + pos[1] ** 2) / DISK ** 2

    def toward(self, a, b, vel=None):
        """Direction of the straight line from a to b as it leaves a, and its length. With `vel`, also
        the real velocity of something at b, carried back along that line to compare with one at a."""
        a, b = z(a), z(b)
        under = 1 - a.conjugate() * b / DISK ** 2
        w = (b - a) / under
        r = abs(w)
        way = xy(w / r) if r > 1e-12 else np.array([1.0, 0.0])
        if vel is None:
            return way, real(r)
        turn = under.conjugate() / under
        return way, real(r), xy(z(vel) * turn) / self.scale((b.real, b.imag))

    def along(self, a, way, lengths):
        """Points at these distances from a, on the straight line that leaves it in direction `way`."""
        a = z(a)
        w = DISK * np.tanh(np.asarray(lengths) / DISK) * z(way)
        p = (w + a) / (1 + a.conjugate() * w / DISK ** 2)
        return np.stack([p.real, p.imag], -1)

    def circle(self, centre, radius):
        """Where to draw a circle, given its real middle and radius."""
        p = Planet("", centre, radius, 0, 0, (), size=radius, heart=z(centre))
        p.redraw()
        return p.pos, p.radius

    def altitude(self, pos, body):
        return self.toward(pos, xy(body.heart))[1] - body.size

    @staticmethod
    def straighten(x, y, vx, vy):
        """The acceleration seen in the picture of something that really keeps going straight."""
        k = 2 / (DISK ** 2 - x * x - y * y)
        along, speed2 = x * vx + y * vy, vx * vx + vy * vy
        return k * (speed2 * x - 2 * along * vx), k * (speed2 * y - 2 * along * vy)

    # ------------------------------------------------------------ gravity and flight

    def nearest_body(self, pos):
        x, y = pos[0], pos[1]
        best, least = None, math.inf
        for b in self.bodies:
            gap = math.hypot(x - b.x, y - b.y) - b.radius
            if gap < least:
                best, least = b, gap
        return best

    def gravity(self, points):
        """In the picture, like every velocity: the real pull times the scale."""
        b = self.nearest_body(points[0])
        p = points[:, 0] + 1j * points[:, 1]
        w = (b.heart - p) / (1 - p.conj() * b.heart / DISK ** 2)
        r = np.maximum(abs(w), 1e-9)
        d = DISK * np.arctanh(np.minimum(r / DISK, 1 - 1e-15))
        g = w / r * b.pull(d) * (1 - abs(p) ** 2 / DISK ** 2)
        return np.stack([g.real, g.imag], -1)

    def limit_speed(self, thing):
        pass

    def clock_ratio(self, pos):
        return 1.0

    def coast(self, thing, dt):
        x, y = thing.pos.tolist()
        vx, vy = thing.vel.tolist()
        ax, ay = self.fall(self.nearest_body((x, y)), x, y, vx, vy)
        vx, vy = vx + ax * dt, vy + ay * dt
        thing.vel, thing.pos = np.array([vx, vy]), np.array([x + vx * dt, y + vy * dt])
        return dt

    def predict(self, craft, steps=205, longest=20.0):
        x, y = map(float, craft.pos)
        vx, vy = map(float, craft.vel)
        points = []
        for _ in range(steps):
            shrink = 1 - (x * x + y * y) / DISK ** 2
            if shrink < 2e-3:                             # so close to the rim that nothing more would show
                break
            b = self.nearest_body((x, y))
            if math.hypot(x - b.x, y - b.y) < b.radius:
                return points, b
            dt = min(longest, max(0.05, 4.0 / max(math.hypot(vx, vy) / shrink, 2.0)))
            ax, ay = self.fall(b, x, y, vx, vy)           # half a step to look ahead, then the whole one
            mx, my = vx + ax * dt / 2, vy + ay * dt / 2
            ax, ay = self.fall(b, x + vx * dt / 2, y + vy * dt / 2, mx, my)
            vx, vy = vx + ax * dt, vy + ay * dt
            x, y = x + mx * dt, y + my * dt
            points.append((x, y))
        return points, None

    def fall(self, body, x, y, vx, vy):
        """Everything that changes the velocity of something falling freely, as seen in the picture."""
        p = complex(x, y)
        w = (body.heart - p) / (1 - p.conjugate() * body.heart / DISK ** 2)
        r = max(abs(w), 1e-9)
        d = max(body.size * 0.5, min(20 * CURVE, real(r)))
        g = w / r * body.mu / math.sinh(d / CURVE) ** 2 * (1 - abs(p) ** 2 / DISK ** 2)
        ax, ay = self.straighten(x, y, vx, vy)
        return g.real + ax, g.imag + ay

    def fall_all(self, things, pos, vel, ahead):
        p = pos[:, 0] + 1j * pos[:, 1]
        pull, least = np.zeros(len(pos), complex), np.full(len(pos), np.inf)
        for b in self.bodies:
            gap = abs(p - complex(b.x, b.y)) - b.radius
            w = (b.heart - p) / (1 - p.conj() * b.heart / DISK ** 2)
            r = np.maximum(abs(w), 1e-9)
            g = w / r * b.pull(DISK * np.arctanh(np.minimum(r / DISK, 1 - 1e-15))) * (1 - abs(p) ** 2 / DISK ** 2)
            pull = np.where(gap < least, g, pull)
            least = np.minimum(least, gap)
        ax, ay = self.straighten(*pos.T, *vel.T)
        return np.stack([pull.real + ax, pull.imag + ay], -1), np.ones(len(pos)), least < 0

    def light_path(self, start, ray):
        """Light goes straight, which only looks straight if the line passes through the player."""
        return self.along(start, ray, np.linspace(0, 7 * CURVE, 45))

    def intercept(self, start, vel, thing):
        """See weapons.intercept. A bullet from the player's ship stays on a line through the centre."""
        from radar import Contact
        ghost, step, t, before = Contact(thing), 0.1, 0.0, None
        while t < weapons.BULLET_LIFE:
            self.coast(ghost, step)
            t += step
            way, dist = self.toward(start, ghost.pos)
            if dist > LOST:
                return None
            shot = way * dist / t - vel                     # what the gun would have to add
            spare = math.hypot(*shot) - weapons.BULLET_SPEED
            if spare <= 0:
                if before:
                    part = before[1] / (before[1] - spare)
                    shot = before[0] + (shot - before[0]) * part
                return start + shot / math.hypot(*shot) * math.hypot(*(ghost.pos - start))
            before = shot, spare
        return None

    # ------------------------------------------------------------ keeping the picture centred

    def step(self):
        super().step()
        for thing in self.crafts + self.bullets:
            thing.vel = thing.vel + np.array(self.straighten(*thing.pos.tolist(), *thing.vel.tolist())) * DT
        if self.player:
            self.recentre(z(self.player.pos))
        self.rescale()

    def recentre(self, a):
        """Move the whole picture so that the point a comes to its centre."""
        k = a.conjugate() / DISK ** 2
        def move(p):
            return xy((z(p) - a) / (1 - k * z(p)))
        def carry(thing):
            stretch = (1 - abs(a) ** 2 / DISK ** 2) / (1 - k * z(thing.pos)) ** 2
            thing.pos, thing.vel = move(thing.pos), xy(z(thing.vel) * stretch)
            if hasattr(thing, "angle"):
                thing.angle += math.atan2(stretch.imag, stretch.real)
        scan = self.radar
        for thing in (*self.crafts, *self.bullets, *self.asteroids, *self.missiles,
                      *(m.target for m in self.missiles if m.target)):
            carry(thing)
        for b in self.bodies:
            b.heart = (b.heart - a) / (1 - k * b.heart)
        for s in self.sparks:
            s[0], s[1] = move(s)
        for b in self.blasts:
            b[0] = move(b[0])
        self.noises = [(name, move(p), loud) for name, p, loud in self.noises]
        self.beams = [(np.array([move(p) for p in points]), hostile) for points, hostile in self.beams]
        for pulse in scan.pulses:
            pulse["origin"] = move(pulse["origin"])
            pulse["surface"] = [(d, move(p)) for d, p in pulse["surface"]]
        for seen in scan.echoes + scan.blips:
            seen[0] = move(seen[0])
        for t in scan.tracks.values():
            if t.ship:                     # those of rocks are measured from the player already
                t.path = [move(p) for p in t.path]
        self.move_floor(a)

    def rescale(self):
        """Give everything the size it has in the picture, and forget what is too far off."""
        near = lambda thing: self.scale(thing.pos) > EDGE
        self.bullets = [b for b in self.bullets if near(b)]
        self.missiles = [m for m in self.missiles if near(m)]
        self.asteroids = [a for a in self.asteroids if near(a)]
        self.crafts = [c for c in self.crafts if c is self.player or near(c)]
        self.sparks = [s for s in self.sparks if self.scale(s) > EDGE]
        for m in self.missiles:
            if m.target and not near(m.target):
                m.target = None
        for craft in self.crafts:
            craft.scale = self.scale(craft.pos) if craft is not self.player else 1.0
        for thing in self.asteroids:
            thing.radius = thing.size * self.scale(thing.pos)
        for b in self.bodies:
            b.redraw()

    # ------------------------------------------------------------ filling the space

    @staticmethod
    def random_distance(least, most):
        """Evenly spread over the area, nearly all of which is far out."""
        lo, hi = math.cosh(least / CURVE), math.cosh(most / CURVE)
        return CURVE * math.acosh(random.uniform(lo, hi))

    def add_planet(self):
        """Put a planet somewhere far off, if there is room."""
        heart = away(random.uniform(PLANET_NEAR, PLANET_FAR), random.uniform(0, 2 * math.pi))
        if all(self.toward(xy(heart), xy(b.heart))[1] > PLANET_GAP for b in self.bodies):
            self.bodies.append(self.planet(heart, random.uniform(30, 65)))

    def add_rock(self, distance, angle, spread):
        pos = xy(away(distance, angle))
        if self.altitude(pos, self.nearest_body(pos)) < 25:
            return
        course = angle + math.pi + random.uniform(-spread, spread)       # roughly towards the player
        speed = random.uniform(2, 12) * self.scale(pos)
        rock = Asteroid(pos, (speed * math.cos(course), speed * math.sin(course)), random.uniform(1.2, 7))
        rock.radius = rock.size * self.scale(pos)
        self.asteroids.append(rock)

    def populate(self):
        """New planets and rocks come up from the rim as old ones fall behind. There is so much room
        out there that a planet lost from sight would hardly ever be found again."""
        self.asteroids = [a for a in self.asteroids if real(math.hypot(*a.pos)) < ROCK_RANGE * 1.3]
        if self.player is None:
            return
        self.bodies = [b for b in self.bodies if real(abs(b.heart)) < PLANET_LOST] or self.bodies[:1]
        if len(self.bodies) < PLANETS:
            self.add_planet()
        if len(self.asteroids) < ROCKS:
            ahead = random.random() < 0.6 and math.hypot(*self.player.vel) > 5
            angle = math.atan2(self.player.vel[1], self.player.vel[0]) + random.uniform(-0.6, 0.6) if ahead \
                else random.uniform(0, 2 * math.pi)
            self.add_rock(random.uniform(0.8, 1.0) * ROCK_RANGE, angle, 0.3)

    # ------------------------------------------------------------ the floor

    # The floor is tiled with regular pentagons whose corners are all right angles, four to a corner,
    # which only fit together in this kind of space. A symmetry is a pair (p, q) that sends w to
    # (p w + q) / (q* w + p*), on a disk of radius 1.

    def move_floor(self, a):
        a = a / DISK
        shrink = math.sqrt(1 - abs(a) ** 2)
        self.frame = combine((1 / shrink, -a / shrink), self.frame)
        while True:                       # count from the tile the player is over, so numbers stay small
            best = min((combine(self.frame, step) for step in TURNS), key=lambda f: abs(f[1]))
            if abs(best[1]) >= abs(self.frame[1]) - 1e-9:
                break
            self.frame, self.flipped = best, not self.flipped
        size = math.sqrt(abs(self.frame[0]) ** 2 - abs(self.frame[1]) ** 2)
        self.frame = self.frame[0] / size, self.frame[1] / size

    def floor_tiles(self):
        """Outlines of all tiles big enough to see, and whether each is a dark one."""
        p, q = self.frame
        w = (p * OUTLINES + q) / (q.conjugate() * OUTLINES + p.conjugate()) * DISK
        return np.stack([w.real, w.imag], -1), DARK ^ self.flipped


EDGE = 1 - math.tanh(LOST / DISK) ** 2


def combine(f, g):
    return f[0] * g[0] + f[1] * g[1].conjugate(), f[0] * g[1] + f[1] * g[0].conjugate()


def make_floor(sides=5, corner=4, layers=6):
    """All tiles within a few steps of the middle one, by turning it half round about the middles of its edges."""
    a, b = math.pi / sides, math.pi / corner
    middle = math.acosh(math.cos(b) / math.sin(a))                        # from the middle to an edge
    tip = math.acosh(1 / (math.tan(a) * math.tan(b)))                     # and to a corner
    turns = []
    for k in range(sides):
        m = math.tanh(middle / 2) * complex(math.cos(2 * a * k), math.sin(2 * a * k))
        size = 1 / math.sqrt(1 - abs(m) ** 2)
        there, back = (size + 0j, m * size), (size + 0j, -m * size)
        turns.append(combine(combine(there, (1j, 0j)), back))

    # the middle tile, with points along each edge so that it can be drawn curved
    corners = [math.tanh(tip / 2) * complex(math.cos(a * (2 * k + 1)), math.sin(a * (2 * k + 1))) for k in range(sides)]
    outline = []
    for u, v in zip(corners, corners[1:] + corners[:1]):
        w = (v - u) / (1 - u.conjugate() * v)
        for t in range(6):
            s = math.tanh(math.atanh(abs(w)) * t / 6) * w / abs(w)
            outline.append((s + u) / (1 + u.conjugate() * s))
    outline = np.array(outline)

    found, layer, tiles = {(0, 0)}, [(1 + 0j, 0j)], [((1 + 0j, 0j), 0)]
    for depth in range(1, layers + 1):
        after = []
        for tile in layer:
            for turn in turns:
                f = combine(tile, turn)
                at = f[1] / f[0].conjugate()
                key = round(at.real, 5), round(at.imag, 5)
                if key not in found and abs(at) < 0.985:
                    found.add(key)
                    after.append(f)
                    tiles.append((f, depth % 2))
        layer = after
    p, q = (np.array([f[i] for f, _ in tiles])[:, None] for i in (0, 1))
    return turns, (p * outline + q) / (q.conj() * outline + p.conj()), np.array([d for _, d in tiles], bool)


TURNS, OUTLINES, DARK = make_floor()
