"""Home on foot: a farmer with a shotgun, and the first grays that come for the cows.

The farmer stands in for the player's ship: a single command module that walks, jumps and shoots."""
import math
import random

import numpy as np

import weapons
from base import Pad
from craft import Craft, perp
from herd import Herd
from parts import Part
from visitors import GRAY_SCORE, Gray
from world import DT, World, make_bodies

WALK, HASTE = 9.0, 9.0               # speed, and how quickly it is reached
JUMP, WEIGHT = 11.0, 22.0            # speed of a jump, and how fast it ends. People hop, they do not float like ships
MIDDLE = 0.9                         # height of the farmer's middle above the feet
TOUGHNESS = 1.35                     # about five hits
REST, HEAL = 4.0, 0.06               # seconds without a hit before the farmer recovers, and how much each second
SHELLS, PUMP, RELOAD = 6, 0.65, 1.6  # shots before reloading, and seconds between shots and for reloading
PELLETS, SPREAD = 8, 0.09
WAVES, ARRIVE = (2, 3), 3.0          # grays in each group, and seconds before the next one comes
BEAM_HEIGHT, DESCENT = 32.0, 14.0    # they come down on a beam of light


class Pellet(weapons.Bullet):
    speed, chip, damage = 95.0, 1.25, 0.05

    def __init__(self, pos, vel):
        super().__init__(pos, vel, False)
        self.life = random.uniform(0.27, 0.34)


class Phaser(weapons.Plasma):
    """Slow enough to jump over."""
    speed, size, color = 30.0, 0.35, (110, 255, 215)

    def __init__(self, pos, vel):
        super().__init__(pos, vel, True)
        self.life = 2.5


class Farmer(Craft):
    def __init__(self, planet, angle):
        super().__init__([Part("command", 0, 0, tough=TOUGHNESS)], (0, 0))
        self.walker, self.wind = True, 0.0
        self.planet, self.place = planet, angle        # where around the planet
        self.speed, self.height, self.rise = 0.0, 0.0, 0.0       # along the ground, counterclockwise, and upwards
        self.walked, self.facing = 0.0, 1
        self.shells, self.wait, self.reloading = SHELLS, 0.0, False
        self.trigger = False
        self.unhurt = self.unfired = 99.0              # seconds since the last hit, and the last shot
        self.settle()

    @property
    def up(self):
        return np.array([math.cos(self.place), math.sin(self.place)])

    @property
    def health(self):
        return 1 - self.parts[0].damage

    def settle(self):
        self.pos = self.planet.pos + (self.planet.radius + MIDDLE + self.height) * self.up
        self.vel = self.speed * perp(self.up) + self.rise * self.up
        self.angle, self.spin = self.place - math.pi / 2, 0.0

    def step(self, world, dt):
        right, ahead = self.push if self.push is not None else (0.0, 0.0)
        grounded = self.height <= 0
        self.speed += (-right * WALK - self.speed) * min(1.0, HASTE * (1 if grounded else 0.3) * dt)
        if grounded and ahead > 0:
            self.rise = JUMP
        self.rise = self.rise - WEIGHT * dt
        self.height += self.rise * dt
        if self.height <= 0:
            self.height = self.rise = 0.0
        self.place += self.speed * dt / self.planet.radius
        self.walked += self.speed * dt if grounded else 0.0
        self.settle()
        self.impact[:] = 0
        if self.aim is not None:
            self.facing = 1 if float((self.aim - self.pos) @ perp(self.up)) > 0 else -1
        self.unhurt += dt
        if self.unhurt > REST:
            self.parts[0].damage = max(0.0, self.parts[0].damage - HEAL * dt)
        self.shoot(world, dt)
        return (), ()

    def shoot(self, world, dt):
        self.wait -= dt
        self.unfired += dt
        if self.wait > 0:
            return
        if self.reloading:
            self.shells, self.reloading = SHELLS, False
        if not self.trigger or self.aim is None:
            return
        hand = self.pos + 0.35 * self.up
        way = self.aim - hand
        turn = math.atan2(way[1], way[0])
        for _ in range(PELLETS):
            a = turn + random.gauss(0, SPREAD)
            out = np.array([math.cos(a), math.sin(a)])
            world.bullets.append(Pellet(hand + out, out * Pellet.speed * random.uniform(0.9, 1.1)))
        world.burst(hand + 1.4 * np.array([math.cos(turn), math.sin(turn)]), self.vel, 6)
        world.noise("shotgun", hand)
        self.shells, self.unfired = self.shells - 1, 0.0
        self.wait, self.reloading = (RELOAD, True) if self.shells == 0 else (PUMP, False)
        if self.reloading:
            world.noise("reload", hand, 0.7)


class Scout(Gray):
    """A gray that looks for a fight close up, with a phaser."""
    SPEED, SIGHT, STOOP, BOLT = 5.5, 42.0, 0.3, Phaser.speed

    def __init__(self, raid, planet, angle):
        self.height = BEAM_HEIGHT
        super().__init__(raid, planet, angle)
        self.gap = random.uniform(9, 20)
        self.health *= 3                               # two or three good shots

    def settle(self):
        super().settle()
        self.pos = self.pos + self.height * self.up

    def update(self, world, dt):
        if self.height > 0:
            self.height = max(0.0, self.height - DESCENT * dt)
            self.settle()
            return
        super().update(world, dt)

    def shoot(self, world, hand, way, far):
        time = far / self.BOLT
        fall = 0.5 * self.planet.surface_gravity * time * time
        aim = way + fall * self.up
        turn = math.atan2(aim[1], aim[0]) + random.gauss(0, 0.05)
        bolt = Phaser(hand, self.BOLT * np.array([math.cos(turn), math.sin(turn)]))
        bolt.touched.update(self.whale.crew)
        world.bullets.append(bolt)
        world.noise("phaser", hand, 0.7)


class Raid:
    """The grays on the ground, one group after the other."""

    def __init__(self):
        self.crew, self.wave, self.wait, self.shot = [], 0, ARRIVE, 0
        self.total = sum(WAVES)

    def update(self, world, dt):
        for g in list(self.crew):
            g.update(world, dt)
        if self.crew or self.wave >= len(WAVES) or world.player is None:
            return
        self.wait -= dt
        if self.wait <= 0:
            self.wait = ARRIVE
            for k in range(WAVES[self.wave]):
                side = 1 if (k + self.wave) % 2 else -1
                g = Scout(self, world.home, world.player.place + side * random.uniform(24, 34) / world.home.radius)
                self.crew.append(g)
                world.asteroids.append(g)
            self.wave += 1
            world.noise("beamed-up", self.crew[0].pos)
            world.events.append("Something is coming down on a beam of light")

    def wound(self, world, amount, g):
        """Called for a gray when anything hits it, see world.wear_down."""
        if g not in self.crew:
            return
        g.health -= amount
        if g.health <= 0:
            self.crew.remove(g)
            world.asteroids.remove(g)
            self.shot += 1
            world.score += GRAY_SCORE
            world.burst(g.pos, np.zeros(2), 14)
            world.noise("sizzle", g.pos)


class Homestead(World):
    """A farm on Home, some way from the hangar. The pilot goes on foot here."""
    zoom, map_zoom, most_hostiles = 22.0, 0.12, 0
    FARM = math.pi / 2 - 0.35

    def arrange(self, craft, start):
        self.bodies = make_bodies("pad")
        self.home = next(b for b in self.bodies if b.name == "Home")
        self.base = Pad(self.home)
        self.hostile_wait = math.inf
        self.herd = Herd(self.home, (self.FARM,), 10)
        self.raid = Raid()
        self.player = Farmer(self.home, self.FARM - 14 / self.home.radius)
        self.crafts = [self.player]

    def populate(self):
        pass                         # no rocks: they would only rain on the farm

    def step(self):
        super().step()
        self.raid.update(self, DT)

    def hurt(self, craft, i, amount):
        if craft is not self.player:
            super().hurt(craft, i, amount)
            return
        part = craft.parts[i]
        part.damage += amount * 1500 / part.type.crush / part.tough
        craft.unhurt = 0.0
        if part.damage >= 1:
            self.burst(craft.pos, craft.vel, 14)
            self.noise("help", craft.pos)
            self.crafts.remove(craft)
            self.player = None
