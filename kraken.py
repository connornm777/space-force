"""Something that lives in a black hole. Its arms reach out, take hold of ships and asteroids, and drag them in."""
import math
import random

import numpy as np

from craft import perp
from world import DT, HOLE_SPAWN_DELAY, Asteroid, Body, World

HORIZON, SURFACE_GRAVITY = 40.0, 900.0
START = 820.0                       # the player's first orbit
ARMS, JOINTS = 6, 15
REACH, LONGEST = 520.0, 900.0       # how far from the hole an arm goes, and how far after somebody who hurts it
THICK, THIN = 17.0, 3.5             # radius of an arm at its root and at its tip
HEALTH, FLINCH = 800.0, 150.0       # and how much hurt makes it let go of what it holds
SPEED, AGILITY = 125.0, 170.0       # of a tip that reaches for something
TRY_TIME, REST = 7.0, (2.5, 6.0)    # seconds until it gives up, and between attempts
GRIP, REEL = 140.0, 38.0            # force it pulls ships with, and speed at which it reels them in
ROCK_REEL = 60.0
AT_ONCE = 2                         # arms that go for the player at the same time
ANGER = 8.0                         # seconds an arm stays after the player when hurt
LUNGE = (14.0, 24.0)                # seconds between long lunges at a player who stays out of reach
REGROW = 30.0
SCORE = 150
ROCKS, ROCK_DELAY = 32, 2.5 * HOLE_SPAWN_DELAY


def direction(a):
    return np.array([math.cos(a), math.sin(a)])


def turn_to(now, want, most):
    off = (want - now + math.pi) % (2 * math.pi) - math.pi
    return now + max(-most, min(most, off))


class Flesh(Asteroid):
    """A joint of an arm."""
    toughness = HEALTH
    tender = 3.0                    # it shrugs off bullets better than burns
    porous = 0.12
    limb = True                     # it goes where its arm goes, not where gravity takes it

    def __init__(self, owner, arm, radius):
        super().__init__((0, 0), (0, 0), radius)
        self.whale, self.arm, self.mass, self.spin = owner, arm, 900.0, 0.0


class Arm:
    def __init__(self, owner, k):
        self.slot = 2 * math.pi * k / ARMS       # where on the horizon it grows
        self.root, self.phase = self.slot, 1.9 * k
        self.joints = [Flesh(owner, self, THICK + (THIN - THICK) * (n / (JOINTS - 1)) ** 0.7) for n in range(JOINTS)]
        self.tip, self.vel = direction(self.slot + 0.4) * 240, np.zeros(2)
        self.mood, self.target = "rest", None    # rest, reach or hold
        self.wait, self.time = random.uniform(3, 9), 0.0
        self.anger, self.health, self.hurt = 0.0, HEALTH, 0.0        # hurt since it took hold
        self.gone = 0.0                          # seconds until it has grown back, inf if it never does

    @property
    def alive(self):
        return self.gone <= 0


class Kraken:
    saddle = None                   # nobody rides this one, see whale.py

    def __init__(self, world, hole):
        self.hole, self.regrows = hole, True
        self.arms = [Arm(self, k) for k in range(ARMS)]
        self.severed = []           # [points, radii, velocity, age] of arms that were cut off
        self.cut, self.roar, self.lunge = 0, 0.0, LUNGE[0]
        for arm in self.arms:
            self.place(world, arm, None)
            world.asteroids += arm.joints

    # ------------------------------------------------------------ being hurt

    def wound(self, world, amount, piece):
        arm = piece.arm
        if not arm.alive:
            return
        arm.health -= amount
        arm.hurt += amount
        if world.player and self.gap(world.player) < LONGEST:
            arm.anger = ANGER
        if arm.health <= 0:
            self.sever(world, arm)
        elif arm.mood == "hold" and arm.hurt > FLINCH:
            if world.player and arm.target[1] in world.player.parts:
                world.events.append("It let go of you")
            self.let_go(arm)
            arm.anger = 0.0

    def sever(self, world, arm):
        self.severed.append([np.array([j.pos for j in arm.joints]), [j.radius for j in arm.joints], arm.vel * 0.3, 0.0])
        for j in arm.joints[::2]:
            world.burst(j.pos, arm.vel * 0.3, 8)
        world.asteroids = [a for a in world.asteroids if getattr(a, "arm", None) is not arm]
        arm.gone, arm.mood, arm.target, arm.anger = REGROW if self.regrows else math.inf, "rest", None, 0.0
        self.cut += 1
        world.score += SCORE
        world.events.append("It lost an arm")
        self.call(world, arm.tip)

    def call(self, world, pos):
        world.noise("whale", pos)
        self.roar = 2.5

    def regrow(self, world, arm):
        arm.gone, arm.health, arm.root = 0.0, HEALTH, arm.slot
        arm.tip, arm.vel = self.hole.pos + direction(arm.slot) * 60, np.zeros(2)
        self.place(world, arm, None)
        world.asteroids += arm.joints

    # ------------------------------------------------------------ grabbing

    def gap(self, thing):
        return math.hypot(*(thing.pos - self.hole.pos))

    def after(self, craft):
        """How many arms are after a ship or hold it."""
        return sum(a.target is not None and a.target[0] is craft for a in self.arms)

    def found(self, world, arm):
        """The thing an arm is after, as it is now: ships are rebuilt when they lose parts, so those are known by a part."""
        thing, part = arm.target or (None, None)
        if thing is None:
            return None
        if part is None:
            return thing if thing in world.asteroids else None
        ship = next((c for c in world.crafts if part in c.parts), None)
        if ship is not None:
            arm.target = ship, part
        return ship

    def choose(self, world, arm):
        """The nearest catch on this arm's side. Ships are more interesting than rocks."""
        best, least = None, math.inf
        taken = [a.target[0] for a in self.arms if a.target]
        for c in world.crafts:
            if c.droplet or c is world.player and (world.warp or self.after(c) >= AT_ONCE):
                continue
            if c is not world.player and c in taken:
                continue
            far = math.hypot(*(c.pos - arm.tip)) - 150 * bool(c.command)
            if self.gap(c) < REACH and far < least:
                best, least = (c, self.nearest_part(c, arm.tip)), far
        for a in world.asteroids:
            if a.whale or a in taken or self.gap(a) > REACH:
                continue
            far = math.hypot(*(a.pos - arm.tip))
            if far < min(least, 380):
                best, least = (a, None), far
        return best

    @staticmethod
    def nearest_part(craft, spot):
        return craft.parts[int(np.hypot(*(craft.world_parts() - spot).T).argmin())]

    def let_go(self, arm):
        arm.mood, arm.target, arm.wait, arm.time = "rest", None, random.uniform(*REST), 0.0

    def update(self, world, dt):
        self.roar = max(0.0, self.roar - dt)
        for old in self.severed:
            old[0] = old[0] + old[2] * dt - (old[0] - self.hole.pos) * 0.12 * old[3] * dt
            old[3] += dt
        self.severed = [s for s in self.severed if s[3] < 5]
        self.lunge -= dt
        if self.lunge <= 0:
            self.lunge = random.uniform(*LUNGE)
            ready = [a for a in self.arms if a.alive and a.mood == "rest"]
            if world.player and ready and self.gap(world.player) < LONGEST:
                arm = min(ready, key=lambda a: math.hypot(*(a.tip - world.player.pos)))
                arm.anger, arm.wait = ANGER, 0.0
        for arm in self.arms:
            if not arm.alive:
                arm.gone -= dt
                if arm.gone <= 0:
                    self.regrow(world, arm)
                continue
            self.move(world, arm, dt)
            self.place(world, arm, dt)

    def move(self, world, arm, dt):
        hole, player = self.hole.pos, world.player
        arm.time += dt
        arm.anger = max(0.0, arm.anger - dt)
        reach = LONGEST if arm.anger else REACH
        thing = self.found(world, arm)
        if arm.mood != "rest" and (thing is None or thing is player and world.warp):
            self.let_go(arm)
        if arm.mood == "rest":
            arm.wait -= dt * (4 if arm.anger else 1)
            if arm.wait <= 0:
                if arm.anger and player and not player.droplet and not world.warp and self.after(player) < AT_ONCE:
                    arm.target = player, self.nearest_part(player, arm.tip)
                else:
                    arm.target = self.choose(world, arm)
                arm.mood, arm.time = ("reach", 0.0) if arm.target else ("rest", arm.time)
                arm.wait = 0.5
                if arm.target and arm.target[0] is player:
                    world.events.append("Something is reaching for you")
                    self.call(world, arm.tip)
        thing = self.found(world, arm)
        if arm.mood == "rest":
            arm.root = turn_to(arm.root, arm.slot + 0.25 * math.sin(world.time * 0.3 + arm.phase), 0.5 * dt)
            a = arm.root + 0.5 * math.sin(world.time * 0.5 + arm.phase)
            goal = hole + direction(a) * (self.hole.radius + 230 + 70 * math.sin(world.time * 0.37 + 2 * arm.phase))
            want = (goal - arm.tip) * 0.8
            self.steer(arm, want * min(1.0, 70 / max(math.hypot(*want), 1e-6)), dt)
            return
        spot = thing.pos if arm.target[1] is None else thing.world_parts()[thing.parts.index(arm.target[1])]
        out = spot - hole
        far = math.hypot(*out)
        arm.root = turn_to(arm.root, math.atan2(out[1], out[0]), 1.2 * dt)
        if far > reach * 1.08 or arm.mood == "reach" and arm.time > TRY_TIME:
            if arm.mood == "hold" and thing is player:
                world.events.append("You tore yourself free")
            self.let_go(arm)
            return
        if arm.mood == "reach":
            rel = spot - arm.tip
            dist = math.hypot(*rel)
            if dist < THIN + (thing.radius if arm.target[1] is None else 1.5):
                arm.mood, arm.time, arm.hurt = "hold", 0.0, 0.0
                world.noise("clank", spot)
                if thing is player:
                    self.call(world, spot)
                return
            self.steer(arm, rel / dist * SPEED + thing.vel * 0.6, dt)
            return
        arm.tip, arm.vel = spot, thing.vel.copy()                    # it holds on
        want = -out / far * (REEL if arm.target[1] else ROCK_REEL)
        if arm.target[1] is None:
            thing.vel = thing.vel + (want - thing.vel) * min(1.0, 2.5 * dt)
        else:
            force = (want - thing.vel) * thing.mass / 0.4
            force = force * min(1.0, GRIP / max(math.hypot(*force), 1e-6))
            for i, share in enumerate(thing.mass_i / thing.mass):    # it winds around the whole ship
                thing.shove(i, force * share, dt)

    @staticmethod
    def steer(arm, want, dt):
        change = want - arm.vel
        size = math.hypot(*change)
        arm.vel = arm.vel + change * min(1.0, AGILITY * dt / max(size, 1e-6))
        arm.tip = arm.tip + arm.vel * dt

    def place(self, world, arm, dt):
        """Bend the arm from its root to its tip. The more slack it has, the more it winds."""
        out = direction(arm.root)
        base = self.hole.pos + out * self.hole.radius * 0.9
        rel = arm.tip - base
        dist = max(math.hypot(*rel), 1.0)
        side = perp(rel / dist)
        s = np.linspace(0, 1, JOINTS)[:, None]
        a, b = base + out * 0.45 * max(dist, 100), arm.tip - rel * 0.3 + side * 0.12 * dist * math.sin(world.time * 0.6 + arm.phase)
        spots = (1 - s) ** 3 * base + 3 * s * (1 - s) ** 2 * a + 3 * s ** 2 * (1 - s) * b + s ** 3 * arm.tip
        wave = min(0.13 * dist, 0.09 * max(60.0, REACH - dist)) * np.sin(2 * math.pi * 1.4 * s - 2.2 * world.time + arm.phase) * 4 * s * (1 - s)
        spots = spots + side * wave
        for j, spot in zip(arm.joints, spots):
            j.vel = np.zeros(2) if dt is None else np.clip((spot - j.pos) / dt, -SPEED, SPEED)
            j.pos = spot

    def holding(self, craft):
        return craft is not None and any(a.mood == "hold" and a.target[0] is craft for a in self.arms)

    def shadow(self, arm):
        """The edges of an arm as it is drawn. It starts inside the hole and widens towards it, so that both are one dark shape."""
        spots, radii = np.array([j.pos for j in arm.joints]), np.array([j.radius for j in arm.joints])
        out = direction(arm.root)
        inside = self.hole.pos + out * self.hole.radius * 0.3
        spots = np.vstack([inside, spots])
        beyond = np.maximum(0, np.hypot(*(spots - self.hole.pos).T) - self.hole.radius)
        return sides(spots, np.append(radii[0], radii) + 13 * np.exp(-beyond / 16))

    def fingers(self, world, arm):
        """The tip splits and closes around what the arm holds, or opens towards what it reaches for: [(points, radii)]."""
        thing = arm.target and arm.target[0]
        if arm.mood == "rest" or thing is None:
            return
        rel = thing.pos - arm.tip
        far = math.hypot(*rel)
        size = min(14.0, thing.radius) + 1.5
        if far > size + 90:
            return
        closed = max(0.0, 1 - max(0.0, far - size) / 90)
        ahead = arm.joints[-1].pos - arm.joints[-2].pos
        start = math.atan2(*ahead[::-1])
        for side in (1, -1):
            for length, bend in ((1.0, 1.0), (0.65, 0.55)):
                points, a, spot = [arm.tip - direction(start) * 2], start + side * (1.1 * closed + 0.15) * bend, arm.tip.copy()
                for n in range(7):
                    step = length * size * 0.55
                    spot = spot + direction(a) * step
                    a -= side * closed * step / size * 1.05
                    points.append(spot)
                yield np.array(points), np.linspace(THIN * 0.8, 0.4, len(points))

    def outline(self, arm):
        """The edge of an arm, for drawing."""
        return edge(np.array([j.pos for j in arm.joints]), [j.radius for j in arm.joints])


def smooth(points, times=4):
    """More points on a smooth curve through these (Catmull-Rom)."""
    p = np.vstack([2 * points[:1] - points[1:2], points, 2 * points[-1:] - points[-2:-1]])
    t = np.arange(times)[:, None, None] / times
    a, b, c, d = p[:-3], p[1:-2], p[2:-1], p[3:]
    curve = b + 0.5 * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)))
    return np.vstack([curve.transpose(1, 0, 2).reshape(-1, points.shape[1]), points[-1:]])


def sides(spots, radii):
    """The left and right edge of something long and round, as points on smooth curves."""
    fine = smooth(np.column_stack([spots, radii]))
    spots, radii = fine[:, :2], fine[:, 2]
    along = np.gradient(spots, axis=0)
    along /= np.maximum(np.sqrt((along ** 2).sum(1, keepdims=True)), 1e-6)
    side = np.stack([-along[:, 1], along[:, 0]], -1) * np.array(radii)[:, None]
    return spots + side, spots - side


def edge(spots, radii):
    """The same as one closed line."""
    left, right = sides(spots, radii)
    return np.vstack([left, right[::-1]])


class Lair(World):
    """A black hole with something in it."""
    map_zoom = 0.3

    def arrange(self, craft, start):
        self.home = None
        hole = Body("It", np.zeros(2), HORIZON, SURFACE_GRAVITY, math.inf, (0, 0, 0), deadly=True, hole=True)
        self.bodies = [hole]
        craft.pos, craft.vel = np.array([0.0, START]), np.array([hole.orbit_speed(START), 0.0])
        self.kraken = Kraken(self, hole)
        self.hostile_wait = 15.0
        for _ in range(ROCKS // 2):
            self.add_rock(random.uniform(350, 1000))

    def add_rock(self, r):
        hole, out = self.bodies[0], direction(random.uniform(0, 2 * math.pi))
        if math.hypot(*(out * r - self.player.pos)) > 150:
            self.asteroids.append(Asteroid(out * r, -perp(out) * hole.orbit_speed(r) * random.uniform(0.75, 1.05), random.uniform(1.5, 5.5)))

    def step(self):
        super().step()
        self.kraken.update(self, DT)

    def populate(self):
        if self.player is None:
            return
        self.asteroids = [a for a in self.asteroids if a.whale or math.hypot(*a.pos) < 2500]
        self.spawn_wait -= DT
        if self.spawn_wait <= 0 and sum(not a.whale for a in self.asteroids) < ROCKS:
            self.spawn_wait = ROCK_DELAY
            self.add_rock(random.uniform(900, 1300))
