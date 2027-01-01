"""The levels, gravity and black holes, asteroids, and everything that happens between them."""
import math
import random
from dataclasses import dataclass

import numpy as np

import air
import droplet
import harpoon
import tractor
from base import Pad
import hostiles
import lightning
import missiles
import rail
import missions
import warp
import weapons
from craft import WHEEL, CONTACT_TIME, SEPARATOR_KICK, Craft, cross, perp
from radar import Radar
from weapons import PART_RADIUS

DT = 1 / 60
ASTEROID_RANGE, ASTEROID_MAX = 1000.0, 90       # how far from the ship they are, and how many if there is a belt all around it
SPREAD = np.array([math.sqrt((k + 0.5) / 200) * np.array([math.cos(2.4 * k), math.sin(2.4 * k)]) for k in range(200)])      # evenly over a disc
RAM_WEAR = 0.04            # damage a battering ram does to an asteroid, for each unit of impulse
REFUEL_RATE = 0.8          # per tank per second while landed
DOCK_CHARGE, REPAIR_RATE = 40.0, 0.2   # extra charge and part repair while landed
RESTOCK_RATE = 0.2         # share of each ammo store refilled per second while landed
KILL_SCORE = 100
EXPLOSION = 500.0          # damage a missile does to a beast too big to shatter
CRACKS = 7                 # that show on an asteroid just before it breaks
BOUNCE, GRIP = 0.5, 0.85   # speed an asteroid keeps when it hits the ground: up, and along it

HOLE_GROWTH = 0.006        # horizon radius gained per unit of mass swallowed
HOLE_ASTEROIDS, HOLE_SPAWN_DELAY = 45, 0.9
MIN_CLOCK, MAX_CLOCK_RATIO = 0.1, 5.0


@dataclass(eq=False)
class Body:
    name: str
    pos: np.ndarray
    radius: float
    surface_gravity: float
    reach: float               # inside this distance only this body pulls on you
    color: tuple
    deadly: bool = False
    belt: tuple = None         # (inner, outer) radius of an asteroid belt
    hole: bool = False         # a black hole; radius is then its event horizon
    air: float = 0.0           # how thick the atmosphere is at the ground, see air.py

    @property
    def mu(self):
        return self.surface_gravity * self.radius ** 2

    # A black hole uses the Paczynski-Wiita formula: ordinary gravity far away, but
    # no stable orbit within 3 horizon radii and no way back from the horizon.

    def pull(self, r):
        """Acceleration towards the body at distance r."""
        gap = np.maximum(r - self.radius, 0.05 * self.radius) if self.hole else np.maximum(r, 1.0)
        return self.mu / gap ** 2

    def orbit_speed(self, r):
        return math.sqrt(self.pull(r) * r)

    @property
    def light_speed(self):
        return math.sqrt(2 * self.mu / self.radius) if self.hole else math.inf

    def clock(self, r):
        """How fast time passes at distance r compared with far away."""
        return max(MIN_CLOCK, math.sqrt(max(0.0, 1 - self.radius / r))) if self.hole else 1.0

    def feed(self, mass):
        """Swallow mass. The horizon grows in step with it, as a real one does."""
        grown = self.radius + mass * HOLE_GROWTH
        self.surface_gravity *= self.radius / grown
        self.radius = grown


def make_bodies(start):
    if start == "hole":
        return [Body("Black hole", np.zeros(2), 60, 750, math.inf, (0, 0, 0), deadly=True, hole=True)]
    b = lambda name, x, y, *rest, **kw: Body(name, np.array([x, y], float), *rest, **kw)
    bodies = [
        b("Sun", 0, 0, 2500, 15, math.inf, (255, 215, 120), deadly=True, belt=(18600, 20000)),
        b("Home", 26000, 0, 600, 6, 4000, (70, 130, 190), belt=(1300, 1600), air=1.0),
        b("Pebble", 28600, 1500, 180, 2, 700, (150, 150, 155)),
        b("Rust", 31400, -1200, 450, 4, 2200, (190, 95, 60)),
        b("Anvil", 36600, -1200, 500, 4, 3500, (140, 105, 95)),
    ]
    return sorted(bodies, key=lambda body: body.reach)


class Asteroid:
    whale = None               # whose body it is part of, see whale.py and kraken.py
    limb = False               # part of an arm, which gravity does not move
    ice = False
    crumb = False              # a small piece of a comet, see comet.py
    gold = False               # see mining.py
    tender = 1.0               # how much more easily than rock it burns
    porous = 1.0               # share of a slug's energy that goes into breaking it

    def __init__(self, pos, vel, radius):
        self.pos, self.vel, self.radius = np.array(pos, float), np.array(vel, float), radius
        self.size = radius     # its real radius; the other one is as drawn
        self.mass = 0.6 * math.pi * radius ** 2
        self.damage = 0.0      # from guns and lasers; it cracks more and more, and splits at 1
        self.glow = 0.0        # from a laser, fades once the laser is off it
        self.angle, self.spin = random.uniform(0, 6.28), random.uniform(-0.6, 0.6)
        self.shade = random.randint(95, 160)
        n = 11
        self.shape = [(2 * math.pi * k / n, random.uniform(0.82, 1.1)) for k in range(n)]
        self.cracks = [self.crack(2 * math.pi * (k + random.uniform(0.1, 0.9)) / CRACKS) for k in range(CRACKS)]
        random.shuffle(self.cracks)

    @staticmethod
    def crack(a):
        """A jagged line from the edge towards the middle and past it, as (angle, share of the radius)."""
        end = random.uniform(-0.25, 0.15)
        steps = [0.8 + (end - 0.8) * k / 4 for k in range(5)]
        return [(a + random.uniform(-0.22, 0.22) * (k > 0), r) for k, r in enumerate(steps)]

    @property
    def toughness(self):
        """What it takes to break it. Grows faster than its area, so the big ones are hard work."""
        return self.size ** 2 * max(1.0, self.size / 4.5)

    @property
    def windage(self):
        return 0.02 / self.size

    def piece(self, pos, vel, size):
        """What it breaks into."""
        return Asteroid(pos, vel, size)


class World:
    own_light = False          # whether it works out the paths of lasers itself, in light_path
    zoom, map_zoom = 6.5, 0.12          # pixels per unit, until the pilot changes them
    least_zoom = 0.004         # of the map
    radar_range = 1000.0
    look_step = 0.2            # seconds per step when radar looks ahead
    clear_height, low_height = 150.0, 60.0      # hostile ships come above the first and stay above the second
    appear_at = hostiles.APPEAR_AT
    hostile_kinds = ("raider", "raider", "gunboat")
    most_hostiles, hostile_every = hostiles.MOST, hostiles.WAIT
    most_asteroids = ASTEROID_MAX

    def __init__(self, parts, start="pad"):
        """`start` is the key of a level or a Mission. Use levels.make_world, which picks the right kind of world."""
        mission = None if isinstance(start, str) else start
        self.level = start = mission.start if mission else start      # the key of the level, see levels.py
        self.asteroids, self.bullets, self.sparks = [], [], []
        self.beams, self.missiles, self.blasts, self.slugs = [], [], [], []
        self.targeting = None      # missile lock in progress
        self.course = None         # where the droplet or a warp bubble is flying, see droplet.py
        self.warp = None           # the warp bubble around the player's ship, see warp.py
        self.hooks = []            # harpoons in flight or holding something
        self.tractor = None        # the player's tractor beam, while it has hold of something
        self.threw = False         # it has just thrown something and the button is still down
        self.whale = None          # see whale.py
        self.kraken = None         # see kraken.py
        self.bugs = []             # ant lions, see bug.py
        self.swarm = None          # spiders and their eggs, see spiders.py
        self.queen = None          # see queen.py
        self.ending = None         # see ending.py
        self.arrival = None        # see arrival.py
        self.sting = None          # see sting.py
        self.bolts, self.smite_wait = [], 0.0      # lightning, see lightning.py
        self.peril = None          # a comet that is going to hit a planet, see comet.py
        self.doom = None           # and what happens when it does, see doom.py
        self.wreck = None         # where the player's command module was lost, and how big the ship was
        self.base = None           # the hangar, see base.py
        self.raid = None           # grays that come on foot, see onfoot.py
        self.mine = None           # gold asteroids and where to bring them, see mining.py
        self.herd = None           # cows and people, see herd.py
        self.pick_radius = 5.0     # how near the pointer has to be to a target to count
        self.hostile_wait = hostiles.FIRST_WAIT
        self.score, self.time, self.events = 0, 0.0, []
        self.kills, self.broken = 0, 0     # hostile ships and asteroids destroyed
        self.boss = None
        self.fort = None           # a base on the ground, see fort.py
        self.noises = []       # (sound, place, loudness) since the screen last played them
        self.radar, self.spawn_wait = Radar(), 0.0
        self.pads = []             # the hangars, if there are several. The nearest one is the base
        craft = Craft(parts, (0, 0))
        self.player, self.crafts = craft, [craft]
        self.arrange(craft, start)
        self.mission = missions.Run(mission, self) if mission else None

    def arrange(self, craft, start):
        """Set up the planets and put the player's ship in place."""
        self.bodies = make_bodies(start)
        self.home = next((b for b in self.bodies if b.name == "Home"), None)
        self.pads = [Pad(b) for name in ("Home", "Rust") for b in self.bodies if b.name == name]
        self.base = self.pads[0] if self.pads else None
        if start == "pad":
            self.base.place(craft)
        else:
            body = self.home or self.bodies[0]
            r = 700 if body.hole else body.radius + 250
            craft.pos = body.pos + (0, r)
            craft.vel = np.array([body.orbit_speed(r), 0.0])
        if start == "hole":
            for _ in range(HOLE_ASTEROIDS // 2):
                self.spawn_around_hole(self.bodies[0])

    def at_base(self):
        lost = self.doom and self.base and self.doom.planet is self.base.body
        return bool(self.base and self.player and not lost and self.base.holds(self.player))

    def sends_rustler(self):
        """Whether the next flying saucer goes for the cows."""
        return False

    def refit(self, parts):
        """Bring the player's ship out of the hangar again, after the pilot has changed it. The world stays as it was."""
        old = self.player
        if old:
            self.crafts.remove(old)
            self.hooks = [h for h in self.hooks if h.part not in old.parts]
        if self.whale:
            self.whale.saddle = None
        self.tractor = self.targeting = self.course = self.warp = None
        craft = Craft(parts, (0, 0))
        self.base.place(craft)
        self.player, self.crafts, self.wreck = craft, [craft, *self.crafts], None

    def noise(self, name, pos, loud=1.0):
        self.noises.append((name, pos, loud))

    # ------------------------------------------------------------ geometry

    def scale(self, pos):
        """How large things at pos are drawn, compared with their real size."""
        return 1.0

    def toward(self, a, b, vel=None):
        """Direction from a to b, the distance, and the velocity `vel` of something at b as seen from a."""
        rel = b - a
        dist = math.hypot(*rel)
        way = rel / max(dist, 1e-6)
        return (way, dist) if vel is None else (way, dist, vel)

    def distance(self, a, b):
        return self.toward(a, b)[1]

    def away(self, pos):
        """How far something is from the player."""
        return self.distance(pos, self.player.pos)

    def circle(self, centre, radius):
        return centre, radius

    def altitude(self, pos, body):
        return math.hypot(*(pos - body.pos)) - body.radius

    def still(self, pos):
        """The velocity that counts as standing still there."""
        return np.zeros(2)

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
        r = np.maximum(np.sqrt((rel ** 2).sum(-1, keepdims=True)), 1e-6)
        return -b.pull(r) * rel / r

    def clock_at(self, pos):
        """How fast time passes there compared with far away from everything."""
        b = self.nearest_body(pos)
        return b.clock(math.hypot(*(pos - b.pos))) if b.hole else 1.0

    def clock_ratio(self, pos):
        """Time passing at pos for each second on the pilot's own clock."""
        b = self.nearest_body(pos)
        if not b.hole or self.player is None:
            return 1.0
        here = b.clock(math.hypot(*(self.player.pos - b.pos)))
        return min(MAX_CLOCK_RATIO, b.clock(math.hypot(*(pos - b.pos))) / here)

    def limit_speed(self, thing):
        """Nothing near a black hole outruns light."""
        top, speed = self.nearest_body(thing.pos).light_speed, math.hypot(*thing.vel)
        if speed > top:
            thing.vel = thing.vel * top / speed

    def fall_all(self, things, pos, vel, ahead):
        """What moves many things at once if none uses its engines, for radar. `ahead` is how many seconds
        from now that is. Returns their accelerations, how fast their clocks run, and which are inside a body."""
        pull, clock = np.zeros_like(pos), np.ones(len(pos))
        inside, left = np.zeros(len(pos), bool), np.ones(len(pos), bool)
        for b in self.bodies:
            rel = pos - b.pos
            r = np.sqrt((rel ** 2).sum(1))
            here = left & (r < b.reach)
            if here.any():
                far = np.maximum(r[here], 1e-6)
                pull[here] = -(b.pull(far) / far)[:, None] * rel[here]
                inside |= here & (r < b.radius)
                if b.hole:
                    clock[here] = np.maximum(MIN_CLOCK, np.sqrt(np.maximum(0.0, 1 - b.radius / far)))
                left &= ~here
                if not left.any():
                    break
        return pull, clock, inside

    def move_bullets(self, dt):
        """Bullets fall like everything else."""
        if self.bullets:
            pos, vel = np.array([b.pos for b in self.bullets]), np.array([b.vel for b in self.bullets])
            for b, pull in zip(self.bullets, self.fall_all(self.bullets, pos, vel, 0.0)[0]):
                b.vel = b.vel + pull * dt
                air.slow(self, b, dt)
        weapons.move_bullets(self, dt)

    def predict(self, craft, steps=205, longest=20.0):
        """Points along the unpowered path ahead, and the body it hits, if any."""
        x, y = map(float, craft.pos)
        vx, vy = map(float, craft.vel)
        points, windage = [], air.windage(craft)
        for _ in range(steps):
            b = self.nearest_body((x, y))
            dx, dy = x - b.pos[0], y - b.pos[1]
            r = math.hypot(dx, dy)
            if r < b.radius:
                return points, b
            dt = min(longest, max(0.05, 0.03 * r / max(math.hypot(vx, vy), b.orbit_speed(r))))
            g = -b.pull(r) / r
            vx, vy = vx + g * dx * dt, vy + g * dy * dt
            if b.air and r < b.radius + air.TOP:
                slower = 1 / (1 + windage * air.density(b, r - b.radius) * math.hypot(vx, vy) * dt)
                vx, vy = vx * slower, vy * slower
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
        if any(p.kind == "warpdrive" and key in p.keys for p in craft.parts):
            warp.switch(self)
        if self.warp and not self.warp.warming:      # nothing else works in there
            return
        for i, p in enumerate(craft.parts):
            if key not in p.keys:
                continue
            if p.kind == "field":
                p.on = not p.on
                self.noise("field-on" if p.on else "field-off", craft.pos)
            elif p.kind == "separator":
                if not p.used:
                    fired.append(i)
            elif p.toggle and not p.weapon:
                p.on = not p.on
        if fired:
            self.separate(craft, fired)

    def hold(self, keys, turn=None, aim=None, fire=None, push=(0.0, 0.0)):
        """Part keys currently held down, the turn and push wanted from the flight computer, where the
        mouse points, and the key of the weapon group it is firing."""
        if self.player is None:
            return
        if self.warp:
            fire = None                    # clicks steer the bubble, also while it warms up
            if not self.warp.warming:
                keys, turn, push = (), None, None
        self.player.turn, self.player.aim, self.player.push = turn, aim, push
        lock = False
        for p in self.player.parts:
            if p.weapon:
                p.on = fire in p.keys
                lock |= p.on and p.kind == "missile"
            elif not p.toggle and p.kind not in ("separator", "field", "warpdrive"):
                p.on = any(k in keys for k in p.keys)

        # missiles lock while the button is held and launch when it is let go
        if lock:
            self.targeting = self.targeting or missiles.Targeting(fire)
        elif self.targeting:
            targeting, self.targeting = self.targeting, None
            missiles.release(self, targeting)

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
        self.noise("separate", craft.pos)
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
        if len(self.pads) > 1 and self.player:
            self.base = min(self.pads, key=lambda pad: self.away(pad.pos))
        hostiles.update(self, dt)
        if self.boss:
            self.boss.update(self, dt)
        if self.fort:
            self.fort.update(self, dt)
        if self.mission:
            self.mission.update(self, dt)
        harpoon.update(self, dt)
        tractor.update(self, dt)
        if self.peril:
            self.peril.update(dt)
        if self.doom:
            self.doom.update(self, dt)
        if self.base:
            self.base.update(self, dt)
        if self.player is None:
            self.warp = None
        for craft in list(self.crafts):
            if craft is self.player and self.warp and self.warp.warming:
                self.warp.warm(self, craft, dt)
            if craft is self.player and self.warp and not self.warp.warming:
                self.warp.move(self, craft, dt)
                continue
            local = dt if craft is self.player else dt * self.clock_ratio(craft.pos)
            airborne, speed = not craft.landed, math.hypot(*craft.vel)
            crushed, broken = craft.step(self, local)
            if airborne and craft.landed and speed > 1:
                self.noise("thud", craft.pos, min(1.0, speed / 8))
            self.limit_speed(craft)
            docked = craft is self.player and self.at_base()
            if craft is self.player and craft.landed and np.hypot(*craft.vel) < 1:
                for p in craft.parts:
                    p.wheel = 0.0              # the ground takes up the stored spin
            if craft.command:
                craft.recharge((sum(p.type.solar for p in craft.parts) + DOCK_CHARGE * docked) * dt)
            if docked:
                for p in craft.parts:
                    p.damage = max(0.0, p.damage - REPAIR_RATE * dt)
                    p.ammo = min(p.type.ammo, p.ammo + p.type.ammo * RESTOCK_RATE * dt)
                    p.missiles = min(p.type.missiles, p.missiles + p.type.missiles * RESTOCK_RATE * dt)
                    p.slugs = min(p.type.slugs, p.slugs + p.type.slugs * RESTOCK_RATE * dt)
                    p.wheel = 0.0
                    if p.kind == "tank":
                        p.fuel = min(p.type.fuel, p.fuel + REFUEL_RATE * dt)
            body = self.nearest_body(craft.pos)
            if body.deadly and np.hypot(*(craft.pos - body.pos)) < body.radius + craft.radius:
                crushed = np.flatnonzero(np.hypot(*(craft.world_parts() - body.pos).T) < body.radius)
                if body.hole and len(crushed):
                    self.swallow(body, craft, crushed)
                    continue
            if len(crushed) or len(broken):
                if len(broken):
                    self.noise("snap", craft.pos)
                if craft is self.player:
                    self.events.append(f"Lost {len(crushed)} part(s)" if len(crushed) else "A weld snapped!")
                self.break_up(craft, crushed, broken)
        self.move_asteroids(dt)
        if self.whale:
            self.whale.update(self, dt)
        if self.herd:
            self.herd.update(self, dt)
        weapons.fire(self, dt)
        rail.fire(self, dt)
        weapons.run_fields(self, dt)
        self.move_bullets(dt)
        rail.move(self, dt)
        missiles.move(self, dt)
        lightning.fade(self, dt)
        if self.ending:
            self.ending.update(self, dt)
        for b in self.blasts:
            b[1] += dt
        self.blasts = [b for b in self.blasts if b[1] < 0.5]
        if self.player and self.player.droplet:
            droplet.pierce(self, self.player, dt)
        self.collide()
        self.populate()
        self.radar.update(self, dt)
        for s in self.sparks:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            s[4] -= dt
        self.sparks = [s for s in self.sparks[-300:] if s[4] > 0]
        if self.player:
            boss = self.boss and self.boss.craft(self)
            self.crafts = [c for c in self.crafts if c in (self.player, boss) or c.anchor is not None or
                           ((c.command or c.age < 120) and self.away(c.pos) <
                            (hostiles.LOSE_AT if c.command else 3000))]
            if len(self.crafts) > 40:      # drop the oldest wreckage first
                kept = [c for c in self.crafts if c.command or c.anchor is not None]
                self.crafts = kept + [c for c in self.crafts if c not in kept][-30:]

    def swallow(self, hole, craft, lost):
        """Parts that crossed the horizon are gone and add to the hole."""
        hole.feed(craft.mass_i[lost].sum())
        self.noise("swallow", craft.pos)
        if craft is self.player:
            self.events.append(f"{len(lost)} part(s) crossed the event horizon")
        self.break_up(craft, lost, (), sparks=False)

    def hurt(self, craft, i, amount):
        """Damage part i. An amount of 1 destroys an ordinary part; tougher ones take more."""
        if craft.droplet:
            return
        part = craft.parts[i]
        if craft.owner:
            craft.owner.wear(self, craft, amount * 1500 / part.type.crush)
            return
        part.damage += amount * 1500 / part.type.crush / part.tough
        if part.damage >= 1:
            if craft is self.player:
                self.events.append(f"{part.type.name} destroyed")
            self.break_up(craft, [i], ())

    def break_up(self, craft, dead_parts, dead_joints, sparks=True):
        if craft.droplet:
            return [craft]
        if craft.owner:
            craft.owner.wear(self, craft, len(dead_parts) + 0.5 * len(dead_joints), torn=True)
            return [craft]
        world = craft.world_parts()
        for i in dead_parts if sparks else ():
            self.burst(world[i], craft.vel, 14)
        for k in dead_joints:
            self.burst(world[list(craft.joints[k])].mean(0), craft.vel, 4)
        if len(dead_parts) and sparks:
            self.noise("crunch", craft.pos)
        pieces = craft.pieces(dead_parts, dead_joints)
        if sparks and craft.command and not any(c.command for c in pieces):
            self.noise("boom", craft.pos)
        at = self.crafts.index(craft)
        self.crafts[at:at + 1] = pieces
        if craft is self.player:
            self.player = next((c for c in pieces if c.command), None)
            if self.player:
                self.player.turn, self.player.aim, self.player.push = craft.turn, craft.aim, craft.push
            else:
                self.wreck = craft.pos.copy(), craft.radius
                self.events.append("Command module lost")
        elif craft.command and craft.anchor is None and not any(c.command for c in pieces):
            self.count_kill(announce=not (self.boss and self.boss.core in craft.parts))
            if craft.command.saucer:
                self.blow_up(craft, pieces)
        return pieces

    def blow_up(self, craft, pieces):
        """A flying saucer goes up in sparks and leaves no wreckage to fall on anybody."""
        self.blasts.append([craft.pos, 0.0])
        self.burst(craft.pos, craft.vel, 60)
        self.noise("boom", craft.pos)
        for c in pieces:
            c.age = math.inf

    def sends_rustler(self):
        """Whether the next saucer is after the herd instead of the player."""
        return False

    def count_kill(self, announce=True):
        self.kills += 1
        self.score += KILL_SCORE
        if announce:
            self.events.append("Hostile ship destroyed")

    def burst(self, pos, vel, n):
        for _ in range(n):
            a, s = random.uniform(0, 6.28), random.uniform(1, 9)
            self.sparks.append([pos[0], pos[1], vel[0] + s * math.cos(a), vel[1] + s * math.sin(a),
                                random.uniform(0.3, 1.0)])

    def shatter(self, a, push, scores=True):
        """Break an asteroid. Returns the pieces."""
        if a.whale:
            a.whale.wound(self, EXPLOSION, a)
            return []
        self.asteroids.remove(a)
        self.burst(a.pos, a.vel, 10)
        self.noise("rock-big" if a.size > 3 else "rock-small", a.pos)
        self.score += 10 if scores else 0
        self.broken += scores
        if a.size > 2.2:
            side = perp(push / max(np.hypot(*push), 1e-9))
            pieces = [a.piece(a.pos + side * s * a.radius * 0.6, a.vel + side * s * random.uniform(2, 6), a.size * 0.62)
                      for s in (-1, 1)]
            self.asteroids += pieces
            return pieces
        return []

    def wear_down(self, a, amount, push, scores=True):
        """Damage an asteroid. It splits once the total reaches its toughness. Returns the pieces."""
        if a.whale:
            a.whale.wound(self, amount, a)
            return []
        a.damage += amount / a.toughness
        if a.damage >= 1:
            return self.shatter(a, push, scores)
        return []

    def coast(self, thing, dt):
        """Move something under gravity alone. Returns the time that passed for it."""
        if getattr(thing, "anchored", False):
            return dt
        local = dt * self.clock_ratio(thing.pos)
        b = self.nearest_body(thing.pos)
        rel = thing.pos - b.pos
        r = max(math.hypot(*rel), 1e-6)
        thing.vel = thing.vel - rel * (b.pull(r) / r * local)
        if b.air:
            air.slow(self, thing, dt)
        self.limit_speed(thing)
        thing.pos = thing.pos + thing.vel * local
        return local

    def move_asteroids(self, dt):
        for a in list(self.asteroids):
            if a.limb:
                continue
            a.angle += a.spin * self.coast(a, dt)
            if air.burn(self, a, dt):
                self.asteroids.remove(a)
                continue
            b = self.nearest_body(a.pos)
            if b.hole and math.hypot(*(a.pos - b.pos)) < b.radius:
                self.asteroids.remove(a)
                b.feed(a.mass)
                self.noise("swallow", a.pos)
            elif b.deadly and not b.hole and math.hypot(*(a.pos - b.pos)) < b.radius:
                self.asteroids.remove(a)           # stars burn them up
                self.burst(a.pos, a.vel * 0, 10)
            else:
                self.land_asteroid(a, b)
            a.glow = max(0.0, a.glow - dt)

    def land_asteroid(self, a, body):
        if a.ice and self.peril and math.hypot(*(a.pos - body.pos)) < body.radius + a.radius:
            self.peril.strike(a, body)
            return
        hit = self.bounce(a, body)
        if hit is None:
            return
        out = (a.pos - body.pos) / math.hypot(*(a.pos - body.pos))
        a.spin = float(a.vel @ perp(out)) / a.radius       # it rolls along the ground
        if hit > 3:
            ground = a.pos - out * a.radius
            self.burst(ground, a.vel * 0.3, min(12, int(hit / 2)))
            self.noise("rock-small", ground, min(1.0, hit / 40))

    def bounce(self, thing, body):
        """Turn something round that has reached the ground. Returns how hard it hit, or None if it did not."""
        rel = thing.pos - body.pos
        r = math.hypot(*rel)
        if body.deadly or r >= body.radius + thing.radius:
            return None
        out = rel / max(r, 1e-6)
        thing.pos = body.pos + out * (body.radius + thing.radius)
        scale = self.scale(thing.pos)
        inward = -float(thing.vel @ out) / scale
        if inward <= 0:
            return 0.0
        along = thing.vel + out * inward * scale
        back = BOUNCE * inward if inward > 1 else 0.0            # slow ones come to rest
        thing.vel = along * (GRIP if back else 0.99) + out * back * scale
        return inward

    def spawn_around_hole(self, hole):
        """Drop an asteroid in from outside. Most are too slow to stay in orbit."""
        a = random.uniform(0, 2 * math.pi)
        r = max(900, 9 * hole.radius) + random.uniform(0, 500)
        out = np.array([math.cos(a), math.sin(a)])
        if self.player and math.hypot(*(hole.pos + out * r - self.player.pos)) < 200:
            return
        speed = hole.orbit_speed(r) * random.uniform(0.1, 0.75)
        self.asteroids.append(Asteroid(hole.pos + out * r, -perp(out) * speed, random.uniform(1.5, 7)))

    def populate(self):
        """Keep the belts near the player full of asteroids. The rest of space is clear."""
        main = self.bodies[0]
        if main.hole and self.home is None:      # the black hole level: rocks rain in around the hole
            self.asteroids = [a for a in self.asteroids if math.hypot(*(a.pos - main.pos)) < 60 * main.radius]
            self.spawn_wait -= DT
            if self.spawn_wait <= 0:
                self.spawn_wait = HOLE_SPAWN_DELAY
                if len(self.asteroids) >= HOLE_ASTEROIDS:   # make room out of the pilot's sight
                    here = self.player.pos if self.player else main.pos
                    self.asteroids.remove(max(self.asteroids, key=lambda a: math.hypot(*(a.pos - here))))
                self.spawn_around_hole(main)
            return
        if self.player is None:
            return
        here = self.player.pos
        self.asteroids = [a for a in self.asteroids if a.ice or self.away(a.pos) < ASTEROID_RANGE * 1.15]
        if self.warp and math.hypot(*self.player.vel) > warp.CROWDED:      # too fast to see new ones coming
            return
        body = self.nearest_body(here)
        r = np.hypot(*(here - body.pos))
        fresh = self.time < 1                    # fill everything at once, later they come in from out of sight
        if r < body.radius + 200 and not fresh:
            return
        share = self.in_belt(here + ASTEROID_RANGE * SPREAD).mean()          # of the space around the ship
        if self.in_belt(np.array([a.pos for a in self.asteroids]).reshape(-1, 2)).sum() >= share * self.most_asteroids:
            return
        for _ in range(12):
            a = random.uniform(0, 2 * math.pi)
            far = math.sqrt(random.uniform(0.03, 1.0)) if fresh else random.uniform(1.0, 1.1)
            pos = here + far * ASTEROID_RANGE * np.array([math.cos(a), math.sin(a)])
            if self.in_belt(pos[None])[0]:
                self.add_orbiting(pos)
                return

    def in_belt(self, spots):
        """Which of these places are in the asteroid belt of a planet or sun."""
        inside = np.zeros(len(spots), bool)
        for b in self.bodies:
            if b.belt:
                r = np.hypot(*(spots - b.pos).T)
                inside |= (b.belt[0] < r) & (r < b.belt[1])
        return inside

    def add_orbiting(self, pos):
        """Add an asteroid in orbit there, unless that is too close to the ground."""
        body = self.nearest_body(pos)
        rel = pos - body.pos
        r = np.hypot(*rel)
        if r < body.radius + 150:
            return
        orbit = -perp(rel / r) * body.orbit_speed(r)   # clockwise, like the orbit start
        self.asteroids.append(Asteroid(pos, orbit + np.random.uniform(-4, 4, 2), random.uniform(1.2, 7)))

    # ------------------------------------------------------------ collisions

    def collide(self):
        solid = [c for c in self.crafts if not c.droplet]
        for c in solid:
            for a in list(self.asteroids):
                gap = a.pos - c.pos
                if a.limb:
                    continue                       # arms wind around ships
                if a.whale and (a.whale.saddle or a.whale.tamed) and c is self.player:
                    continue                       # it sits on the whale, or has just jumped off
                if math.hypot(gap[0], gap[1]) > c.radius + a.radius:
                    continue
                if a.whale is None and not c.solid.any():
                    continue
                centres = c.world_parts()
                rel = a.pos - centres
                dist = np.hypot(*rel.T)
                if a.whale is None:                # a rock passes over struts, a beast does not
                    dist = np.where(c.solid, dist, np.inf)
                i = int(dist.argmin())
                reach = PART_RADIUS * c.scale
                depth = a.radius + reach - dist[i]
                if depth <= 0:
                    continue
                n = rel[i] / max(dist[i], 1e-6)
                point = centres[i] + n * reach
                j = self.impulse(c, point, n, a.vel, 1 / a.mass)
                if j:
                    self.noise("clank", point, min(1.0, j / 60))
                    c.hit(i, -n * j)
                    a.vel = a.vel + n * j / a.mass
                    if c.parts[i].kind == "ram":
                        self.wear_down(a, j * RAM_WEAR, -n * j, c is self.player)
                        if a not in self.asteroids:
                            continue
                share = a.mass / (a.mass + c.mass)
                c.pos = c.pos - n * depth * share
                a.pos = a.pos + n * depth * (1 - share)
        for k, c in enumerate(solid):
            for d in solid[k + 1:]:
                gap = d.pos - c.pos
                if math.hypot(gap[0], gap[1]) > c.radius + d.radius:
                    continue
                pc, pd = c.world_parts(), d.world_parts()
                rel = pd[None] - pc[:, None]
                dist = np.sqrt((rel ** 2).sum(-1))
                i, m = np.unravel_index(dist.argmin(), dist.shape)
                depth = PART_RADIUS * (c.scale + d.scale) - dist[i, m]
                if depth <= 0:
                    continue
                n = rel[i, m] / max(dist[i, m], 1e-6)
                point = pc[i] + n * PART_RADIUS * c.scale
                arm = float(cross(point - d.pos, n))
                j = self.impulse(c, point, n, d.velocity_at(point), 1 / d.mass + arm ** 2 / d.inertia / d.scale ** 2)
                if j:
                    j = min(j, self.ram_limit(c, i, d, m, n), self.ram_limit(d, m, c, i, -n))
                    self.noise("clank", point, min(1.0, j / 60))
                    c.hit(i, -n * j)
                    d.hit(m, n * j)
                share = d.mass / (c.mass + d.mass)
                c.pos = c.pos - n * depth * share
                d.pos = d.pos + n * depth * (1 - share)

    @staticmethod
    def ram_limit(c, i, d, m, way):
        """A ram loses no more speed to a part than it takes to crush that part, and drives on into the next one."""
        if c.parts[i].kind != "ram" or d.parts[m].kind == "ram":
            return math.inf
        return 1.1 * d.withstands(m, way) * CONTACT_TIME * d.scale

    @staticmethod
    def impulse(c, point, n, other_vel, other_inv_mass):
        closing = float((c.velocity_at(point) - other_vel) @ n)
        if closing <= 0:
            return 0.0
        arm = float(cross(point - c.pos, n))
        return 1.2 * closing / (1 / c.mass + arm ** 2 / c.inertia / c.scale ** 2 + other_inv_mass)
