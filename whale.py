"""The space whale. It circles, then charges with its mouth open and swallows what it catches whole. Harpooned, it runs.

Its body is a chain of round pieces that follow its head. To the rest of the game each piece is a huge asteroid, so
guns, lasers and harpoons work on it as they are. A ship that winds itself in on a harpoon settles on the whale's
back and is carried along. After enough time the whale gives in, and from then on it swims to the mouse.
"""
import math
import random

import numpy as np

import harpoon
from craft import perp
from world import Asteroid

SIZES = (8.5, 11.0, 12.5, 12.5, 11.0, 8.5, 6.0, 4.0)     # radius of each piece, head first
GAP = 8.5                            # between the middles of neighbouring pieces
MASS = 20000.0                       # of each piece: nothing a ship does moves it
HEALTH = 2500.0                      # a small asteroid takes 5
MOUTH, SNOUT = 8.5, 9.0              # size of the open mouth, and how far ahead of the head's middle it is
CIRCLE_AT, CIRCLE_TIME = 150.0, 8.0
CHARGE_TIME, REST_TIME = 7.0, 3.0
SWIM, CHARGE, GALLOP = 32.0, 62.0, 48.0      # speed while circling, charging and being ridden
TURN, QUICKEN = 0.75, 30.0           # how fast it turns and speeds up
TAME_TIME = 20.0                     # seconds on its back until it gives in
WAKE = 0.7                           # how quickly a ship in tow is dragged along, so that it does not circle forever
CUSHION, BRAKE_AT = 4.0, 25.0        # the same close to its skin, so that the landing is soft
SETTLE_AT, SETTLE_SPEED = 5.0, 25.0  # how near and slow a hooked ship has to be to sit down
LEAP = 14.0                          # speed at which a ship leaves its back
SCORE = 500


class Blubber(Asteroid):
    """A piece of the whale."""
    toughness = HEALTH

    def __init__(self, whale, pos, radius):
        super().__init__(pos, (0, 0), radius)
        self.whale, self.mass, self.spin = whale, MASS, 0.0


class Whale:
    def __init__(self, world, pos, heading):
        self.heading, self.speed = heading, SWIM
        way = np.array([math.cos(heading), math.sin(heading)])
        self.body = [Blubber(self, pos - way * GAP * k, r) for k, r in enumerate(SIZES)]
        world.asteroids += self.body
        self.mood, self.wait, self.side = "circle", CIRCLE_TIME, 1
        self.health, self.jaw = HEALTH, 0.0          # how far its mouth is open, up to 1
        self.saddle = None                           # (hook, piece, angle around that piece) of a ship on its back
        self.ridden = 0.0

    @property
    def tamed(self):
        return self.ridden >= TAME_TIME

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
            world.events.append("The space whale is dead")
            world.noise("whale", self.body[2].pos)

    def update(self, world, dt):
        self.swim(dt, *self.decide(world, dt))
        if not self.dead and self.jaw > 0.5:
            self.eat(world)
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
                speed = min(GALLOP, 1.5 * math.hypot(*way))
            else:                                    # it tries to shake the ship off
                a = self.heading + 0.9 * math.sin(world.time * 1.1)
                way = np.array([math.cos(a), math.sin(a)])
        elif craft is None:
            way, speed = self.way, SWIM
        elif any(h.catch in self.body for h in world.hooks) and not self.tamed:
            way, speed = self.way, GALLOP            # it feels the hook and runs, towing the ship behind it
            if self.mood != "run":
                self.mood = "run"
                world.noise("whale", head)
                world.events.append("The whale is running. Wind yourself in!")
        else:
            rel = craft.pos - head
            dist = max(math.hypot(*rel), 1e-6)
            out = rel / dist
            if self.mood == "circle" or self.tamed:
                near = CIRCLE_AT if not self.tamed else 80.0
                way = perp(out) * self.side + out * max(-1.0, min(1.5, (dist - near) / 60))
                speed = max(SWIM, min(200.0, 0.4 * (dist - near)))         # nobody outruns it for long
                if self.wait <= 0 and dist < 1.6 * CIRCLE_AT and not self.tamed:
                    self.mood, self.wait = "charge", CHARGE_TIME
                    world.noise("whale", head)
                    world.events.append("The whale is charging!")
            elif self.mood == "charge":
                opening, speed = True, CHARGE
                way = rel + (craft.vel - self.body[0].vel) * min(1.0, dist / CHARGE) * 0.7
                if self.wait <= 0 or dist < 70 and float(out @ self.way) < 0:      # it missed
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
            self.heading += max(-TURN * dt, min(TURN * dt, off))
        self.speed += max(-QUICKEN * dt, min(QUICKEN * dt, speed - self.speed))
        before = [b.pos0 if hasattr(b, "pos0") else b.pos for b in self.body]
        spots = [before[0] + self.way * self.speed * dt]
        for old in before[1:]:                       # each piece is dragged along by the one before it
            rel = old - spots[-1]
            spots.append(spots[-1] + rel / max(math.hypot(*rel), 1e-6) * GAP)
        for b, old, new in zip(self.body, before, spots):
            b.pos, b.vel, b.pos0, b.angle = new, (new - old) / dt, new, 0.0

    # ------------------------------------------------------------ eating

    def eat(self, world):
        mouth, craft = self.mouth, world.player
        for a in list(world.asteroids):
            if not a.whale and math.hypot(*(a.pos - mouth)) < MOUTH:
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
                world.events.append("The space whale swallowed you whole")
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
                world.events.append("The whale is tame. It swims to the mouse now")
                world.noise("whale", piece.pos)

    def lean(self, piece):
        """The direction a piece of the body points in."""
        k = self.body.index(piece)
        a, b = self.body[max(0, k - 1)], self.body[min(len(self.body) - 1, k + 1)]
        rel = a.pos - b.pos
        return math.atan2(rel[1], rel[0])

    # ------------------------------------------------------------ its shape, for drawing

    def outline(self, time=0.0):
        """Points around the whale: along one side, around the tail and back along the other. Then the tail fin."""
        left, right = [], []
        for b in self.body:
            a = self.lean(b)
            side = np.array([-math.sin(a), math.cos(a)]) * b.radius
            left.append(b.pos + side)
            right.append(b.pos - side)
        head, way = self.body[0], self.way
        side = perp(way)
        gape = 0.75 * self.jaw
        lip = lambda s: head.pos + (way * math.cos(gape * 0.8) + side * s * math.sin(gape * 0.8 + 0.25)) * (SNOUT + 5.5)
        back = [head.pos + way * (3 + 6 * (1 - self.jaw))] if self.jaw > 0.05 else [head.pos + way * (SNOUT + 5.5)]
        tail, a = self.body[-1], self.lean(self.body[-1])
        along = np.array([math.cos(a), math.sin(a)])
        flap = 0.35 * math.sin(time * 4) * (0 if self.dead else 1)
        turn = np.array([along[0] * math.cos(flap) - along[1] * math.sin(flap), along[0] * math.sin(flap) + along[1] * math.cos(flap)])
        across = perp(turn)
        fin = [tail.pos - along * 2, tail.pos - turn * 13 + across * 12, tail.pos - turn * 9, tail.pos - turn * 13 - across * 12]
        return left[::-1] + [lip(1)] + back + [lip(-1)] + right, fin
