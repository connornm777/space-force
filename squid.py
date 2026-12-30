"""The giant squid. It circles, then charges arms first and swallows what it catches whole. Harpooned, it runs.

Two long tentacles grab asteroids and throw them backward, and each throw drives the squid forward. Where there are
no rocks it is slower.

Its body is a chain of round pieces that follow its head. To the rest of the game each piece is a huge asteroid, so
guns, lasers and harpoons work on it as they are. A ship that winds itself in on a harpoon settles on the squid's
back and is carried along. After enough time the squid gives in, and from then on it swims to the mouse.
"""
import math
import random

import numpy as np

import harpoon
from craft import perp
from world import Asteroid

SIZES = (15.0, 18.0, 23.0, 28.0, 31.0, 31.0, 27.0, 20.0, 12.0)     # radius of each piece, head first
GAP = 20.0                           # between the middles of neighbouring pieces
MASS = 20000.0                       # of each piece: nothing a ship does moves it
HEALTH = 5000.0                      # a small asteroid takes 5
MOUTH, SNOUT = 13.0, 20.0            # size of the open mouth, and how far ahead of the head's middle it is
CIRCLE_AT, CIRCLE_TIME = 200.0, 8.0
CHARGE_TIME, REST_TIME, WARNING = 9.5, 3.0, 1.8     # it spreads its arms for a moment before it charges
SWIM, CHARGE, GALLOP = 30.0, 48.0, 36.0      # speed from swimming alone while circling, charging and being ridden
TURN, QUICKEN, SLOW = 0.6, 30.0, 11.0        # how fast it turns, speeds up, and loses the speed that throws gave it
TAME_TIME = 20.0                     # seconds on its back until it gives in
WAKE = 0.7                           # how quickly a ship in tow is dragged along, so that it does not circle forever
CUSHION, BRAKE_AT = 4.0, 25.0        # the same close to its skin, so that the landing is soft
SETTLE_AT, SETTLE_SPEED = 5.0, 25.0  # how near and slow a hooked ship has to be to sit down
LEAP = 14.0                          # speed at which a ship leaves its back
SCORE = 500

# the two long tentacles
REACH, GRASP = 170.0, 170.0          # how far they stretch, and how fast the tips move
BIGGEST = 6.0                        # radius of the largest asteroid they take
STROKE, WIDTH = 0.9, 80.0            # seconds from grabbing to throwing, and how far out the rock passes the body
AIM_TURN = 0.22                      # it turns slower while charging, so that it can be dodged
PAUSE = 2.5                          # seconds between two throws of a tentacle while it is in no hurry
THROW = 90.0                         # speed of a rock backward, as seen from the squid
KICK = 9000.0                        # speed the squid gains per mass thrown, times this, up to TOP_KICK
TOP_KICK, TOP_SPEED = 24.0, 95.0


class Blubber(Asteroid):
    """A piece of the squid."""
    toughness = HEALTH

    def __init__(self, squid, pos, radius):
        super().__init__(pos, (0, 0), radius)
        self.squid, self.mass, self.spin = squid, MASS, 0.0


class Tentacle:
    """Its tip is kept as seen from the head: how far ahead, and how far to the squid's left."""

    def __init__(self, side):
        self.side = side                 # 1 is left, -1 is right
        self.tip = np.array([-20.0, side * 60.0])
        self.rock, self.held = None, 0.0        # what it is after, and for how long it has had it
        self.idle = 0.0                  # seconds until it reaches for another one

    def let_go(self):
        self.rock, self.held = None, 0.0

    def rest(self, time):
        return np.array([5.0 + 14 * math.sin(time * 1.1 + self.side), self.side * (58 + 8 * math.sin(time * 1.7))])


class Squid:
    def __init__(self, world, pos, heading):
        self.heading, self.speed = heading, SWIM
        way = np.array([math.cos(heading), math.sin(heading)])
        self.body = [Blubber(self, pos - way * GAP * k, r) for k, r in enumerate(SIZES)]
        world.asteroids += self.body
        self.mood, self.wait, self.side = "circle", CIRCLE_TIME, 1
        self.health, self.jaw = HEALTH, 0.0          # how far its mouth is open, up to 1
        self.saddle = None                           # (hook, piece, angle around that piece) of a ship on its back
        self.ridden = 0.0
        self.tentacles = [Tentacle(1), Tentacle(-1)]

    @property
    def tamed(self):
        return self.ridden >= TAME_TIME

    @property
    def lunging(self):
        return self.mood == "charge" and self.wait < CHARGE_TIME - WARNING

    @property
    def dead(self):
        return self.health <= 0

    @property
    def way(self):
        return np.array([math.cos(self.heading), math.sin(self.heading)])

    @property
    def mouth(self):
        return self.body[0].pos + self.way * SNOUT

    def wound(self, world, amount):
        if self.dead:
            return
        self.health -= amount
        if self.dead:
            world.score += SCORE
            world.events.append("The space squid is dead")
            world.noise("squid", self.body[2].pos)

    def update(self, world, dt):
        self.swim(dt, *self.decide(world, dt))
        if not self.dead and self.jaw > 0.5:
            self.eat(world)
        for t in self.tentacles:
            self.grab(world, t, dt)
        self.carry(world, dt)

    # ------------------------------------------------------------ swimming

    def decide(self, world, dt):
        """Where it wants to go: (direction, speed)."""
        craft = world.player
        self.wait -= dt
        opening = False
        head = self.body[0].pos
        sway = 0.25 * math.sin(world.time * 2.2)
        if self.dead:
            way, speed = self.way, 0.0
        elif self.saddle and craft:
            speed = GALLOP
            if self.tamed and craft.aim is not None:
                way = craft.aim - head
                speed = min(GALLOP, 0.8 * math.hypot(*way))
            else:                                    # it tries to shake the ship off
                a = self.heading + 0.9 * math.sin(world.time * 1.1)
                way = np.array([math.cos(a), math.sin(a)])
        elif craft is None:
            way, speed = self.way, SWIM
        elif any(h.catch in self.body for h in world.hooks) and not self.tamed:
            way, speed = self.way, GALLOP            # it feels the hook and runs, towing the ship behind it
            if self.mood != "run":
                self.mood = "run"
                world.noise("squid", head)
                world.events.append("The squid is running. Wind yourself in!")
        else:
            rel = craft.pos - head
            dist = max(math.hypot(*rel), 1e-6)
            out = rel / dist
            if self.mood == "circle" or self.tamed:
                near = CIRCLE_AT if not self.tamed else 150.0
                way = perp(out) * self.side + out * max(-1.0, min(1.5, (dist - near) / 80))
                speed = max(SWIM, min(200.0, 0.3 * (dist - near)))         # nobody outruns it for long
                if self.wait <= 0 and dist < 1.6 * CIRCLE_AT and not self.tamed:
                    self.mood, self.wait = "charge", CHARGE_TIME
                    world.noise("squid", head)
                    world.events.append("The squid is charging!")
            elif self.mood == "charge":
                opening, speed = True, CHARGE if self.lunging else 12.0
                way = rel + (craft.vel - self.body[0].vel) * min(1.0, dist / CHARGE) * 0.7
                if self.wait <= 0 or dist < 130 and float(out @ self.way) < 0:      # it missed
                    self.mood, self.wait = "rest", REST_TIME
            else:
                way, speed = self.way, SWIM
                if self.wait <= 0 or self.mood == "run":
                    self.mood, self.wait, self.side = "circle", CIRCLE_TIME, random.choice((-1, 1))
        self.jaw = max(0.0, min(1.0, self.jaw + (2 if opening else -2) * dt))
        return math.atan2(way[1], way[0]) + (0 if self.dead else sway), speed

    def swim(self, dt, heading, speed):
        off = (heading - self.heading + math.pi) % (2 * math.pi) - math.pi
        if not self.dead:
            turn = (AIM_TURN if self.lunging else TURN) * dt
            self.heading += max(-turn, min(turn, off))
        self.speed += max(-SLOW * dt, min(QUICKEN * dt, speed - self.speed))
        before = [b.pos0 if hasattr(b, "pos0") else b.pos for b in self.body]
        spots = [before[0] + self.way * self.speed * dt]
        for old in before[1:]:                       # each piece is dragged along by the one before it
            rel = old - spots[-1]
            spots.append(spots[-1] + rel / max(math.hypot(*rel), 1e-6) * GAP)
        for b, old, new in zip(self.body, before, spots):
            b.pos, b.vel, b.pos0, b.angle = new, (new - old) / dt, new, 0.0

    # ------------------------------------------------------------ tentacles

    def seen(self, pos):
        """A point as seen from the head: (ahead, left)."""
        rel, way = pos - self.body[0].pos, self.way
        return np.array([rel @ way, rel @ perp(way)])

    def place(self, spot):
        """The opposite of seen."""
        return self.body[0].pos + self.way * spot[0] + perp(self.way) * spot[1]

    def wanted(self, world, t):
        """The nearest asteroid ahead that this tentacle can take."""
        taken = [o.rock for o in self.tentacles] + [h.catch for h in world.hooks] + [world.tractor.thing if world.tractor else None]
        best, least = None, REACH
        for a in world.asteroids:
            if a.squid or a.radius > BIGGEST or any(a is b for b in taken):
                continue
            ahead, left = self.seen(a.pos)
            far = math.hypot(ahead, left)
            if far < least and ahead > -20 and left * t.side > 12:
                best, least = a, far
        return best

    def grab(self, world, t, dt):
        """Reach for a rock, swing it back past the body and let it fly. That pushes the squid forward."""
        if self.dead or t.rock is not None and t.rock not in world.asteroids:
            t.let_go()
        if self.dead:
            return
        t.idle -= dt
        if t.rock is None and t.idle <= 0 and self.speed < TOP_SPEED - TOP_KICK / 2:
            t.rock = self.wanted(world, t)
        rock = t.rock
        if rock is None or not t.held:
            goal = t.rest(world.time) if rock is None else self.seen(rock.pos)
            step = goal - t.tip
            far = math.hypot(*step)
            t.tip = t.tip + step * min(1.0, (GRASP if rock else 60.0) * dt / max(far, 1e-6))
            if rock and (math.hypot(*goal) > 1.2 * REACH or goal[0] < -60):
                t.let_go()
            elif rock and far < rock.radius + 2:
                t.held = dt
                world.noise("thud", rock.pos)
            return
        # the tip runs back beside the body, faster and faster
        t.held += dt
        share = min(1.0, t.held / STROKE)
        ahead = t.tip[0] - THROW * share * dt
        left = t.tip[1] + (t.side * WIDTH - t.tip[1]) * min(1.0, 5 * dt)
        t.tip = np.array([ahead, left])
        spot = self.place(t.tip)
        flow = self.body[0].vel - self.way * THROW * share
        rock.pos, rock.vel = spot, flow
        self.speed = min(TOP_SPEED, self.speed + min(TOP_KICK, KICK * rock.mass / MASS) * dt / STROKE)
        if share >= 1:
            t.let_go()
            t.idle = 0.3 if self.mood in ("charge", "run") else PAUSE
            world.noise("throw", spot)

    # ------------------------------------------------------------ eating

    def eat(self, world):
        mouth, craft = self.mouth, world.player
        for a in list(world.asteroids):
            if not a.squid and math.hypot(*(a.pos - mouth)) < MOUTH:
                world.asteroids.remove(a)
                world.noise("swallow", mouth)
        for c in list(world.crafts):
            if c.droplet or self.saddle and c is craft or math.hypot(*(c.pos - mouth)) > MOUTH + 0.4 * c.radius:
                continue
            world.crafts.remove(c)
            world.noise("swallow", mouth)
            world.burst(mouth, self.body[0].vel, 12)
            if c is craft:
                world.player = None
                world.events.append("The space squid swallowed you whole")
            elif c.command:
                world.count_kill()

    # ------------------------------------------------------------ riding

    def carry(self, world, dt):
        craft = world.player
        if self.saddle:
            hook, piece, a = self.saddle
            if craft is None or hook not in world.hooks or hook.part not in craft.parts:
                self.saddle = None
                if craft:                            # let go: jump clear
                    out = craft.pos - piece.pos
                    craft.vel = piece.vel + out / max(math.hypot(*out), 1e-6) * LEAP
                return
        else:
            hook = next((h for h in world.hooks if h.catch in self.body), None)
            if craft is None or hook is None:
                return
            piece = min(self.body, key=lambda b: math.hypot(*(craft.pos - b.pos)) - b.radius)
            rel = craft.pos - piece.pos
            near = math.hypot(*rel) - piece.radius - craft.radius < BRAKE_AT
            craft.vel = craft.vel + (piece.vel - craft.vel) * (CUSHION if near else WAKE) * dt
            if math.hypot(*rel) - piece.radius - craft.radius > SETTLE_AT or math.hypot(*(craft.vel - piece.vel)) > SETTLE_SPEED:
                return
            a = math.atan2(rel[1], rel[0]) - self.lean(piece)
            world.noise("thud", craft.pos)
            if not self.tamed and not self.dead:
                world.events.append("You are on its back. Hang on!")
        # slide to the middle of the back, on whichever side the ship came down, and stand upright on it
        a = (a + math.pi) % (2 * math.pi) - math.pi
        a += max(-dt, min(dt, math.copysign(math.pi / 2, a) - a))
        self.saddle = hook, piece, a
        up = self.lean(piece) + a
        out = np.array([math.cos(up), math.sin(up)])
        feet = -min(0.0, float(craft.r[:, 1].min())) + 0.5
        spot = piece.pos + out * (piece.radius + feet)
        step = spot - craft.pos
        far = math.hypot(*step)
        most = (math.hypot(*piece.vel) + 40) * dt
        craft.pos = craft.pos + step * min(1.0, most / max(far, 1e-6))
        off = (up - math.pi / 2 - craft.angle + math.pi) % (2 * math.pi) - math.pi
        craft.angle += max(-3 * dt, min(3 * dt, off))
        craft.vel, craft.spin = piece.vel.copy(), 0.0
        hook.pos, hook.vel, hook.taut = piece.pos + out * piece.radius * 0.9, piece.vel, 0.0
        if not self.dead and not self.tamed:
            self.ridden += dt
            if self.tamed:
                world.score += SCORE
                world.events.append("The squid is tame. It swims to the mouse now")
                world.noise("squid", piece.pos)

    def lean(self, piece):
        """The direction a piece of the body points in."""
        k = self.body.index(piece)
        a, b = self.body[max(0, k - 1)], self.body[min(len(self.body) - 1, k + 1)]
        rel = a.pos - b.pos
        return math.atan2(rel[1], rel[0])

    # ------------------------------------------------------------ its shape, for drawing

    def outline(self):
        """Points around the body, from the head along one side, around the pointed end and back. Then its two fins."""
        left, right, spine = [], [], []
        for b in self.body:
            a = self.lean(b)
            side = np.array([-math.sin(a), math.cos(a)])
            left.append(b.pos + side * b.radius)
            right.append(b.pos - side * b.radius)
            spine.append((b.pos, side, np.array([math.cos(a), math.sin(a)])))
        end, _, along = spine[-1]
        fins = []
        for s, edge in ((1, left), (-1, right)):
            mid, side, way = spine[-3]
            fins.append([edge[-4], mid + side * s * 58 - way * 12, end + spine[-1][1] * s * 26 - along * 14, end - along * 22])
        return left + [end - along * 26] + right[::-1], *fins

    def arms(self, time):
        """The eight short arms around its mouth, each as a line of points from root to tip."""
        found = []
        for k in range(8):
            s = (k - 3.5) / 3.5
            spread, points = s * (0.35 + 0.75 * self.jaw), []
            for n in range(7):
                u = n / 6
                wave = 0 if self.dead else 5 * u * math.sin(time * 2.6 - 4 * u + k * 1.7)
                curl = spread * (1 - 0.8 * u * u)                       # they open wide and bend in again
                out = 13 * s + 48 * u * math.sin(curl) + wave
                points.append(self.place(np.array([8 + 48 * u * math.cos(spread * 0.8), out])))
            found.append(points)
        return found

    def limbs(self):
        """The two long tentacles, as lines of points from the head to the tip."""
        found = []
        for t in self.tentacles:
            root, elbow = np.array([6.0, t.side * 13.0]), np.array([0.35 * t.tip[0] + 18, t.side * 20 + 0.62 * t.tip[1]])
            found.append([self.place(root * (1 - u) ** 2 + elbow * 2 * u * (1 - u) + t.tip * u * u) for u in np.linspace(0, 1, 13)])
        return found
