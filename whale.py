"""The whale: something enormous and very old. It circles, then charges with its mouth open and swallows what it catches.

Its two long fins sweep asteroids backward, and each one it pushes away drives it forward. Where there are no rocks it
is slower. Harpooned, it runs.

Its body is a chain of round pieces that follow its head. To the rest of the game each piece is a huge asteroid, so
guns, lasers and harpoons work on it as they are. Its blubber soaks up nearly everything, though: only what hits the
head from close by really hurts it. A ship that winds itself in on a harpoon settles on its back and is carried along.
After enough time the whale gives in, and from then on it swims to the mouse.
"""
import math
import random

import numpy as np

import harpoon
from craft import perp
from spiders import Spider
from world import Asteroid

SIZES = (44.0, 56.0, 64.0, 68.0, 67.0, 62.0, 53.0, 42.0, 31.0, 21.0, 13.0)      # radius of each piece, head first
GAP = 42.0                           # between the middles of neighbouring pieces
MASS = 100000.0                      # of each piece: nothing a ship does moves it
MOUTH, SNOUT = 34.0, 40.0            # size of the open mouth, and how far ahead of the head's middle it is
CIRCLE_AT, CIRCLE_TIME = 280.0, 12.0
CHARGE_TIME, REST_TIME, WARNING = 13.0, 4.0, 2.5     # it opens its mouth for a moment before it charges
SWIM, CHARGE, GALLOP = 32.0, 55.0, 38.0      # speed from swimming alone while circling, charging and being ridden
TURN, AIM_TURN = 0.45, 0.16          # how fast it turns; slower while charging, so that it can be dodged
QUICKEN, SLOW = 30.0, 9.0            # how fast it speeds up, and loses the speed that its fins gave it
RIDE, RIDE_TURN = 75.0, 0.9          # speed and turning once it obeys
BITE_AT, DRAW = 190.0, 120.0         # a tame whale opens its mouth for enemies this close ahead, and sucks them in this hard
ITCH = 3                             # this many spiders on its body keep it from eating
TAME_TIME = 20.0                     # seconds on its back until it gives in
WAKE = 0.7                           # how quickly a ship in tow is dragged along, so that it does not circle forever
CUSHION, BRAKE_AT = 4.0, 25.0        # the same close to its skin, so that the landing is soft
SETTLE_AT, SETTLE_SPEED = 5.0, 25.0  # how near and slow a hooked ship has to be to sit down
LEAP = 14.0                          # speed at which a ship leaves its back
ROOM = 8.0                           # rocks stay this far from a rider once it is tame
SCORE = 5000

HEALTH = 40000.0                     # a small asteroid takes 5, a slug from a fully armed rail gun does about 4200
SKULL = 2                            # this many pieces are the head
SOAK = 0.05                          # share of the damage that gets through the blubber, or that a far shot does
CLOSE, FAR = 80.0, 200.0             # nearer to the head than this a shot does all its damage, and past this none extra

FIN = 175.0                          # length of a fin
FORWARD, BACK, REST = 0.7, 2.5, 1.9  # angles of a fin from straight ahead: before a stroke, after it, and at rest
LIFT, STROKE = 1.3, 1.2              # seconds to bring it forward and to sweep it back
PAUSE = 2.0                          # seconds between strokes while it is in no hurry
KICK = 40000.0                       # speed gained per mass pushed away, times this, up to TOP_KICK a rock
TOP_KICK, TOP_SPEED = 22.0, 110.0

SHY, BOLD = 300.0, 240.0             # room it leaves between itself and a planet, and when a rider steers it


class Blubber(Asteroid):
    """A piece of the whale."""
    toughness = HEALTH

    def __init__(self, whale, pos, radius):
        super().__init__(pos, (0, 0), radius)
        self.whale, self.mass, self.spin = whale, MASS, 0.0


class Fin:
    def __init__(self, side):
        self.side = side                 # 1 is left, -1 is right
        self.angle, self.turning = REST, 0.0
        self.mood, self.time = "rest", 0.0
        self.pushed = []                 # the rocks of this stroke


class Whale:
    def __init__(self, world, pos, heading):
        self.heading, self.speed = heading, SWIM
        way = np.array([math.cos(heading), math.sin(heading)])
        self.body = [Blubber(self, pos - way * GAP * k, r) for k, r in enumerate(SIZES)]
        world.asteroids += self.body
        self.mood, self.wait, self.side = "circle", CIRCLE_TIME, 1
        self.health, self.jaw = HEALTH, 0.0          # how far its mouth is open, up to 1
        self.saddle = None                           # (hook, piece, angle around that piece) of a ship on its back
        self.ridden, self.eaten = 0.0, 0             # seconds on its back, and enemy ships it has swallowed
        self.fins, self.boost = [Fin(1), Fin(-1)], 0.0
        self.led, self.drift, self.poison = None, None, 0.0      # (heading, speed, turning) in a scene, velocity of the corpse, and see sting.py
        self.roar = 0.0                              # seconds left of the shaking that its call causes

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

    def wound(self, world, amount, piece):
        """Damage to a piece. Only the head can really be hurt, and only from close by."""
        if self.dead:
            return
        share = SOAK
        if world.player and piece in self.body[:SKULL]:
            gap = math.hypot(*(world.player.pos - piece.pos)) - piece.radius
            share = SOAK + (1 - SOAK) * max(0.0, min(1.0, (FAR - gap) / (FAR - CLOSE)))
        self.health -= amount * share
        if self.dead:
            world.score += SCORE
            world.events.append("It is dead. You did not know that it could die")
            self.call(world)

    def call(self, world):
        world.noise("whale", self.body[0].pos)
        self.roar = 3.0

    def update(self, world, dt):
        self.roar = max(0.0, self.roar - dt)
        if self.drift is not None:
            self.shift(self.drift * dt)
        if self.led:
            self.speed = self.led[1]
        self.swim(dt, *(self.led or self.decide(world, dt)))
        if not self.dead and self.jaw > 0.5:
            self.eat(world)
        for fin in self.fins:
            self.paddle(world, fin, dt)
        self.plough(world)
        self.carry(world, dt)

    # ------------------------------------------------------------ swimming

    def decide(self, world, dt):
        """Where it wants to go: (direction, speed)."""
        craft = world.player
        self.wait -= dt
        opening = False
        head = self.body[0].pos
        sway = 0.18 * math.sin(world.time * 1.1)
        if self.dead:
            way, speed = self.way, 0.0
        elif self.saddle and craft:
            speed = GALLOP
            if self.tamed and craft.aim is not None:
                way = craft.aim - head
                speed = min(RIDE, 0.8 * math.hypot(*way))
                opening = self.inhale(world, dt)
            else:                                    # it tries to shake the ship off
                a = self.heading + 0.9 * math.sin(world.time * 0.7)
                way = np.array([math.cos(a), math.sin(a)])
        elif craft is None:
            way, speed = self.way, SWIM
        elif any(h.catch in self.body for h in world.hooks) and not self.tamed:
            way, speed = self.way, GALLOP            # it feels the hook and runs, towing the ship behind it
            if self.mood != "run":
                self.mood = "run"
                self.call(world)
                world.events.append("It is running. Wind yourself in!")
        else:
            rel = craft.pos - head
            dist = max(math.hypot(*rel), 1e-6)
            out = rel / dist
            if self.mood == "circle" or self.tamed:
                near = CIRCLE_AT if not self.tamed else 320.0
                way = perp(out) * self.side + out * max(-1.0, min(1.5, (dist - near) / 120))
                speed = max(SWIM, min(200.0, 0.3 * (dist - near)))         # nobody outruns it for long
                if self.wait <= 0 and dist < 1.6 * CIRCLE_AT and not self.tamed:
                    self.mood, self.wait = "charge", CHARGE_TIME
                    self.call(world)
                    world.events.append("It has seen you")
            elif self.mood == "charge":
                opening, speed = True, CHARGE if self.lunging else 12.0
                way = rel + (craft.vel - self.body[0].vel) * min(1.0, dist / CHARGE) * 0.7
                if self.wait <= 0 or dist < 200 and float(out @ self.way) < 0:      # it missed
                    self.mood, self.wait = "rest", REST_TIME
            else:
                way, speed = self.way, SWIM
                if self.wait <= 0 or self.mood == "run":
                    self.mood, self.wait, self.side = "circle", CIRCLE_TIME, random.choice((-1, 1))
        shy = BOLD if self.tamed and self.saddle else SHY
        for b in world.bodies:                       # it keeps clear of planets
            rel = head - b.pos
            gap = math.hypot(*rel) - b.radius
            if gap < shy:
                out = rel / max(math.hypot(*rel), 1e-6)
                way = way / max(math.hypot(*way), 1e-6)
                way = way - out * min(0.0, float(way @ out)) + out * 2.5 * (1 - gap / shy)
        self.jaw = max(0.0, min(1.0, self.jaw + (0.7 if opening else -1) * dt))
        return math.atan2(way[1], way[0]) + (0 if self.dead else sway), speed

    def shift(self, step):
        """Move all of it, without swimming."""
        for b in self.body:
            b.pos = b.pos0 = getattr(b, "pos0", b.pos) + step

    def swim(self, dt, heading, speed, turning=None):
        off = (heading - self.heading + math.pi) % (2 * math.pi) - math.pi
        if not self.dead:
            turn = (turning if turning else AIM_TURN if self.lunging else RIDE_TURN if self.tamed and self.saddle else TURN) * dt
            self.heading += max(-turn, min(turn, off))
        self.speed += max(-SLOW * dt, min(QUICKEN * dt, speed - self.speed))
        gain = min(self.boost, 30 * dt)
        self.boost -= gain
        self.speed = min(max(self.speed, TOP_SPEED), self.speed + gain)
        before = [b.pos0 if hasattr(b, "pos0") else b.pos for b in self.body]
        spots = [before[0] + self.way * self.speed * dt]
        for old in before[1:]:                       # each piece is dragged along by the one before it
            rel = old - spots[-1]
            spots.append(spots[-1] + rel / max(math.hypot(*rel), 1e-6) * GAP)
        for b, old, new in zip(self.body, before, spots):
            b.pos, b.vel, b.pos0, b.angle = new, (new - old) / dt, new, 0.0

    # ------------------------------------------------------------ fins

    def blade(self, fin):
        """Where a fin is attached, and the directions along it and the way it sweeps."""
        root = self.body[2]
        a = self.lean(root)
        along = np.array([math.cos(a), math.sin(a)])
        out = perp(along) * fin.side
        cos, sin = math.cos(fin.angle), math.sin(fin.angle)
        return root.pos + out * root.radius * 0.8, along * cos + out * sin, out * cos - along * sin

    def rocks_near(self, world, fin):
        """Loose asteroids that the fin can reach: (rock, distance from the root, angle from straight ahead)."""
        taken = [h.catch for h in world.hooks] + [world.tractor.thing if world.tractor else None]
        root = self.body[2]
        a = self.lean(root)
        along = np.array([math.cos(a), math.sin(a)])
        out = perp(along) * fin.side
        start = root.pos + out * root.radius * 0.8
        found = []
        for rock in world.asteroids:
            rel = rock.pos - start
            far = math.hypot(*rel)
            if far < FIN and not rock.whale and not any(rock is t for t in taken):
                found.append((rock, far, math.atan2(rel @ out, rel @ along)))
        return found

    def paddle(self, world, fin, dt):
        """Bring the fin forward when there is a rock to push, then sweep everything in its way back."""
        fin.time += dt
        before = fin.angle
        if self.dead:
            fin.mood, goal, quick = "rest", REST + 0.5, 0.2
        elif fin.mood == "rest":
            goal, quick = REST + 0.15 * math.sin(world.time * 0.8 + fin.side), 0.6
            pause = 0.3 if self.mood in ("charge", "run") else PAUSE
            if fin.time > pause and self.speed < TOP_SPEED - TOP_KICK \
                    and any(FORWARD + 0.2 < a < BACK - 0.6 for _, _, a in self.rocks_near(world, fin)):
                fin.mood, fin.time = "lift", 0.0
        elif fin.mood == "lift":
            goal, quick = FORWARD, (REST - FORWARD) / LIFT
            if fin.time > LIFT:
                fin.mood, fin.time, fin.pushed = "sweep", 0.0, []
                world.noise("fin", self.body[2].pos)
        else:
            goal, quick = BACK, (BACK - FORWARD) / STROKE * min(1.6, 0.4 + 2.4 * fin.time / STROKE)
        fin.angle += max(-quick * dt, min(quick * dt, goal - fin.angle))
        fin.turning = (fin.angle - before) / dt
        if fin.mood != "sweep":
            return
        root, along, sweep = self.blade(fin)
        for rock, far, a in self.rocks_near(world, fin):
            if a > fin.angle + 0.02 or a < before - 0.25 and not any(rock is r for r in fin.pushed):
                continue
            rock.pos = root + along * far                    # carried on the blade
            rock.vel = self.body[2].vel + sweep * fin.turning * far
            if not any(rock is r for r in fin.pushed):
                fin.pushed.append(rock)
                self.boost += min(TOP_KICK, KICK * rock.mass / MASS)
                world.noise("thud", rock.pos)
        if fin.angle > BACK - 0.02:
            fin.mood, fin.time = "rest", 0.0

    def plough(self, world):
        """Rocks do not pass through its body, they are shoved aside. Once it is tame they do not reach its rider either."""
        rocks = [a for a in world.asteroids if not a.whale]
        if not rocks:
            return
        pos = np.array([a.pos for a in rocks])
        solid = [(b.pos, b.vel, b.radius + 1) for b in self.body]
        if self.tamed and self.saddle and world.player:
            solid.append((world.player.pos, world.player.vel, world.player.radius + ROOM))
        for middle, vel, radius in solid:
            rel = pos - middle
            far = np.hypot(*rel.T)
            for k in np.flatnonzero(far < radius):
                a, way = rocks[k], rel[k] / max(far[k], 1e-6)
                a.pos = pos[k] = middle + way * radius
                into = float((a.vel - vel) @ way)
                if into < 0:
                    a.vel = a.vel - way * into

    # ------------------------------------------------------------ eating

    def inhale(self, world, dt):
        """Draw in spiders and enemy ships in front of its mouth. Returns whether there are any.
        With too many parasites on it, it is in too much pain to eat."""
        found = False
        if world.swarm and len(world.swarm.parasites) >= ITCH:
            return False
        for s in world.swarm.spiders if world.swarm else ():
            rel = self.mouth - s.pos
            far = max(math.hypot(*rel), 1e-6)
            if far < BITE_AT and s.part is None and not s.parasite and (far < MOUTH or float(-rel @ self.way) > 0.4 * far):
                found = True
                s.fly(self.body[0].vel + rel / far * 70)
        for c in world.crafts:
            rel = self.mouth - c.pos
            far = max(math.hypot(*rel), 1e-6)
            if c is world.player or c.droplet or not c.command or far > BITE_AT or far > MOUTH and float(-rel @ self.way) < 0.4 * far:
                continue
            found = True
            want = self.body[0].vel + rel / far * 70
            change = want - c.vel
            c.vel = c.vel + change * min(1.0, DRAW * dt / max(math.hypot(*change), 1e-6))
        return found

    def eat(self, world):
        mouth, craft = self.mouth, world.player
        for a in list(world.asteroids):
            if not a.whale and math.hypot(*(a.pos - mouth)) < MOUTH:
                world.asteroids.remove(a)
                world.noise("swallow", mouth)
        for s in list(world.swarm.crawlers) if world.swarm else ():
            if s.part is None and not world.swarm.on_whale(s) and math.hypot(*(s.pos - mouth)) < MOUTH:
                self.eaten += isinstance(s, Spider)
                world.swarm.squash(world, s)
                world.noise("swallow", mouth)
        for c in list(world.crafts):
            if c.droplet or self.saddle and c is craft or math.hypot(*(c.pos - mouth)) > MOUTH + 0.4 * c.radius:
                continue
            world.crafts.remove(c)
            world.noise("swallow", mouth)
            world.burst(mouth, self.body[0].vel, 12)
            if c is craft:
                world.player = None
                world.events.append("It swallowed you whole")
            elif c.command:
                self.eaten += 1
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
                world.events.append("It has given in. It swims to the mouse now")
                self.call(world)

    def lean(self, piece):
        """The direction a piece of the body points in."""
        k = self.body.index(piece)
        a, b = self.body[max(0, k - 1)], self.body[min(len(self.body) - 1, k + 1)]
        rel = a.pos - b.pos
        return math.atan2(rel[1], rel[0])

    # ------------------------------------------------------------ its shape, for drawing

    def outline(self, time=0.0):
        """Points around the body, then around the tail and around both fins."""
        left, right = [], []
        for b in self.body:
            a = self.lean(b)
            side = np.array([-math.sin(a), math.cos(a)]) * b.radius
            left.append(b.pos + side)
            right.append(b.pos - side)
        head, way = self.body[0], self.way
        front = [head.pos + (way * math.cos(a) + perp(way) * math.sin(a)) * head.radius for a in (-1.1, -0.55, 0, 0.55, 1.1)]
        end, a = self.body[-1].pos, self.lean(self.body[-1])
        a += 0 if self.dead else 0.22 * math.sin(time * 1.3)
        along = np.array([math.cos(a), math.sin(a)])
        side = perp(along)
        tail = [end + side * 11, end + side * 40 - along * 34, end + side * 88 - along * 74, end + side * 52 - along * 66, end - along * 50,
                end - side * 52 - along * 66, end - side * 88 - along * 74, end - side * 40 - along * 34, end - side * 11]
        fins = []
        for fin in self.fins:
            root, blade, sweep = self.blade(fin)
            bend = -0.0016 * fin.turning                     # the tip lags behind the stroke
            at = lambda u, w: root + blade * FIN * u + sweep * (w + bend * (FIN * u) ** 2 * 0.6)
            fins.append([at(-0.1, -24), at(0.25, -25), at(0.6, -19), at(0.9, -9), at(1, 2), at(0.85, 8), at(0.6, 13), at(0.4, 21), at(0.2, 22), at(-0.1, 30)])
        return right[::-1] + front + left, tail, *fins

    def eyes(self):
        """Far too many of them: (place, size, share of the health below which it goes out)."""
        found = []
        for k, (piece, ahead, out, size) in enumerate(EYES):
            b = self.body[piece]
            a = self.lean(b)
            along = np.array([math.cos(a), math.sin(a)])
            for s in (-1, 1):
                found.append((b.pos + along * ahead + perp(along) * s * out, size, ((k * 7 + (s > 0) * 4) % len(EYES)) / len(EYES)))
        return found


EYES = ((0, 14, 28, 6.5), (0, -8, 36, 4.0), (0, 2, 19, 2.6), (1, 10, 41, 8.0), (1, -14, 46, 3.4), (1, -4, 30, 3.0),
        (2, 8, 52, 5.0), (2, -16, 44, 2.6), (3, 12, 57, 3.6), (4, 4, 56, 2.4))      # piece, how far ahead and out, size
