"""The grays, and how they end: three of them zap themselves and one of their saucers with a ray gun until they are giants.

The giant grays walk around the planet, shoot big bolts of plasma and kick what comes too close. The giant saucer flies and
fights just like the small ones, see saucers.py, but it stays in one piece until its health is gone."""
import math
import random

import numpy as np

import saucers
import weapons
from craft import Craft, perp
from parts import ENEMY_DIR, Design
from world import Asteroid

GRAY_SCORE, GIANT_SCORE, SAUCER_SCORE = 25, 400, 800
GIANT, WIDE_SAUCER = 16.0, 8.0                      # how many times their usual size they become
PLACES, HOVER = (-55.0, 0.0, 55.0), 80.0            # where along the ground the giants stand at first, and how high the saucer is
HEALTH, HULL = 800.0, 35.0                          # of one giant, in damage to asteroids, and of the saucer, in ordinary parts
LOST_PART, WORST, SPARE = 2.0, 6.0, 0.25            # what an impact that would tear a part off costs the saucer, the most at once, and seconds before the next
SAUCER_WAIT, SAUCER_REACH = 2.8, 320.0              # its own plasma gun
CHARGING = 0.9                                      # seconds that a giant's gun glows before it fires
KICK, KICK_WAIT, KICK_PUSH = 0.6, 0.9, 30.0
FALLING = 1.6                                       # seconds a beaten giant takes to fall over
# (height above the hips, radius, share of the damage it takes) of what can be hit, for a gray of size 1
BODY = ((0.35, 0.34, 1.0), (1.1, 0.5, 2.0), (-0.45, 0.3, 0.7))


class Gray(Asteroid):
    """One of the crew, on foot."""
    limb, toughness = True, 5.0                     # it walks where it wants to, not where gravity takes it
    SPEED, SIGHT, GAP = 5.0, 260.0, (25, 100)       # and how far away from its target it stops
    BOLT, HEAT, LIFE, WIDE = 85.0, 0.4, 4.0, 0.5    # its plasma gun is slower and weaker than a ship's
    PAUSE = 2.2, 3.8                                # seconds between shots
    tall = 1.0                                      # compared with an ordinary gray

    def __init__(self, owner, planet, angle):
        super().__init__(np.zeros(2), np.zeros(2), 1.1)
        self.whale, self.planet, self.angle_on = owner, planet, angle
        self.health, self.mass, self.spin = self.toughness, 60.0, 0.0
        self.gap, self.wait, self.walk, self.facing = random.uniform(*self.GAP), random.uniform(1.5, 3.5), 0.0, 1
        self.gun = 0.0                              # the way its gun points
        self.settle()

    STOOP = 0.05           # how far down it can shoot, as a slope

    def settle(self):
        self.up = np.array([math.cos(self.angle_on), math.sin(self.angle_on)])
        self.pos = self.planet.pos + (self.planet.radius + 0.9 * self.tall) * self.up

    def update(self, world, dt):
        target = world.player
        self.wait -= dt
        if target is None:
            return
        rel = target.pos - self.planet.pos
        away = ((math.atan2(rel[1], rel[0]) - self.angle_on + math.pi) % (2 * math.pi) - math.pi) * self.planet.radius
        self.facing = 1 if away > 0 else -1
        pace = self.SPEED * self.facing if abs(away) > self.gap else 0.0
        self.vel = pace * perp(self.up)
        self.walk += pace * dt
        self.angle_on += pace * dt / self.planet.radius
        self.settle()
        hand = self.pos + 0.6 * self.tall * self.up
        way = target.pos - hand
        far = max(math.hypot(*way), 1e-6)
        self.gun = math.atan2(way[1], way[0])
        if self.wait <= 0 and far < self.SIGHT and way @ self.up > -self.STOOP * far:
            self.wait = random.uniform(*self.PAUSE)
            self.shoot(world, hand, way + target.vel * far / self.BOLT, far)

    def shoot(self, world, hand, way, far):
        """Fire in this direction, at something this far away."""
        turn = math.atan2(way[1], way[0]) + random.gauss(0, 0.06)
        bolt = weapons.Plasma(hand, self.BOLT * np.array([math.cos(turn), math.sin(turn)]), True)
        bolt.heat, bolt.life, bolt.size = self.HEAT, self.LIFE, self.WIDE
        bolt.touched.update(self.whale.crew, *(g.body for g in self.whale.crew if g.tall > 1))
        world.bullets.append(bolt)
        world.noise("plasma", hand, 0.5)


class Limb(Asteroid):
    """What can be hit of a giant: its chest, head or legs."""
    limb, toughness, tender, porous = True, HEALTH, 1.6, 0.06

    def __init__(self, giant, height, radius, share):
        super().__init__(np.zeros(2), np.zeros(2), radius * GIANT)
        self.whale, self.giant, self.height, self.share = giant.whale, giant, height, share
        self.mass, self.spin = 60000.0, 0.0


class Giant(Gray):
    SPEED, SIGHT, GAP = 11.0, 430.0, (60, 150)
    BOLT, HEAT, LIFE, WIDE = 95.0, 0.5, 7.0, 1.5
    PAUSE, STOOP = (3.4, 5.4), 0.6

    def __init__(self, owner, planet, angle):
        self.tall = GIANT
        super().__init__(owner, planet, angle)
        self.health, self.kick_wait, self.fallen = HEALTH, 0.0, 0.0
        self.body = [Limb(self, *b) for b in BODY]
        self.follow()

    def follow(self):
        for b in self.body:
            b.pos, b.vel = self.pos + b.height * self.tall * self.up, self.vel

    def update(self, world, dt):
        if self.health <= 0:
            self.fallen = min(1.0, self.fallen + dt / FALLING)
            return
        step = int(self.walk / (0.5 * self.tall))
        super().update(world, dt)
        if int(self.walk / (0.5 * self.tall)) != step:
            world.noise("thud", self.pos, 0.8)
        self.follow()
        self.kick_wait -= dt
        if world.player and not world.player.droplet and self.kick_wait <= 0:
            self.kick(world, world.player)

    def kick(self, world, craft):
        spots = craft.world_parts()
        for b in self.body:
            gap = np.hypot(*(spots - b.pos).T)
            i = int(gap.argmin())
            if gap[i] < b.radius:
                way = craft.pos - b.pos
                self.kick_wait = KICK_WAIT
                craft.vel = craft.vel + way / max(math.hypot(*way), 1e-6) * KICK_PUSH
                world.noise("crunch", spots[i])
                world.hurt(craft, i, KICK)
                return

    @property
    def charging(self):
        """How bright its gun glows, from 0 to 1."""
        return max(0.0, 1 - max(self.wait, 0.0) / CHARGING) if self.health > 0 else 0.0


class Giants:
    """The boss of the third level: all the giants together."""
    shielded, whole = None, False

    def __init__(self, world, planet, angle):
        self.planet, self.angle = planet, angle
        self.crew = [Giant(self, planet, angle + s / planet.radius) for s in PLACES]
        for g in self.crew:
            world.asteroids += g.body
        up = np.array([math.cos(angle), math.sin(angle)])
        craft = Craft(Design.load("saucer", ENEMY_DIR).flight_parts(), planet.pos + (planet.radius + HOVER) * up, angle - math.pi / 2)
        world.crafts.append(craft)
        craft.scale = WIDE_SAUCER
        saucers.board(craft, saucers.Pilot(), self)
        self.core, self.health, self.spare, self.shot_wait = craft.command, HULL, 0.0, SAUCER_WAIT

    @property
    def hurt(self):
        """How badly the saucer is damaged, from 0 to 1."""
        return 1 - max(0.0, self.health) / HULL

    def craft(self, world):
        return next((c for c in world.crafts if self.core in c.parts), None)

    @property
    def standing(self):
        return [g for g in self.crew if g.health > 0]

    def alive(self, world):
        return bool(self.standing) or self.craft(world) is not None

    def hull(self, world):
        """The health of all of them together, from 0 to 1."""
        return (sum(max(0.0, g.health) for g in self.crew) / HEALTH + max(0.0, self.health) / HULL) / (len(self.crew) + 1)

    def place(self, world):
        """The nearest one that is left, for the pilot's arrow."""
        craft = self.craft(world)
        left = [g.body[0].pos for g in self.standing] + ([craft.pos] if craft else [])
        return min(left, key=lambda p: math.hypot(*(p - world.player.pos)), default=None) if world.player else None

    def update(self, world, dt):
        for g in self.crew:
            g.update(world, dt)
        self.spare -= dt
        craft, target = self.craft(world), world.player
        if craft is None:
            return
        if target is None:
            for p in craft.parts:
                p.on = False
            craft.command.saucer.beam = None
            return
        saucers.steer(world, craft, target, dt)
        for p in craft.parts:
            p.on = False                             # its shots are as big as it is
        self.shot_wait -= dt
        way = target.pos - craft.pos
        far = math.hypot(*way)
        if self.shot_wait <= 0 and far < SAUCER_REACH and craft.command.saucer.beam is None:
            self.shot_wait = SAUCER_WAIT
            way = way + (target.vel - craft.vel) * far / Giant.BOLT
            turn = math.atan2(way[1], way[0]) + random.gauss(0, 0.05)
            bolt = weapons.Plasma(craft.pos.copy(), craft.vel + Giant.BOLT * np.array([math.cos(turn), math.sin(turn)]), True)
            bolt.heat, bolt.size, bolt.touched = Giant.HEAT, Giant.WIDE, {b for g in self.crew for b in g.body}
            world.bullets.append(bolt)
            world.noise("plasma", craft.pos)

    def wound(self, world, amount, limb):
        """Called for a giant gray when anything hits it, see world.wear_down."""
        g = limb.giant
        if g.health <= 0:
            return
        g.health -= amount * limb.share
        if g.health > 0:
            return
        for b in g.body:
            if b in world.asteroids:
                world.asteroids.remove(b)
            world.burst(b.pos, np.zeros(2), 40)
        world.score += GIANT_SCORE
        world.noise("boom", g.pos)
        self.count(world, "A giant gray goes down")

    def wear(self, world, craft, amount, torn=False):
        """Damage to the saucer. With `torn`, the amount is how many parts an impact would have torn off. That can go on for several steps."""
        if torn:
            if self.spare > 0:
                return
            self.spare, amount = SPARE, min(WORST, LOST_PART * amount)
        self.health -= amount
        if self.health > 0:
            return
        craft.owner = None
        for p in craft.world_parts():
            world.blasts.append([p, 0.0])
            world.burst(p, craft.vel, 25)
        world.break_up(craft, range(len(craft.parts)), ())
        world.score += SAUCER_SCORE
        self.count(world, "The giant saucer is destroyed")

    def count(self, world, news):
        left = len(self.standing) + (self.health > 0)
        world.events.append(f"{news}. {left} left" if left else f"{news}. That was the last of them")
