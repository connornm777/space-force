"""The saucer mother ship and its crew.

It comes down on the farm, lets out grays with plasma guns and more saucers, and holds on to whatever comes near
with its tractor beams. It is made of ordinary parts, so all of that can be shot off. The crew falls with the ship."""
import math
import random

import numpy as np

import hostiles
import tractor
import weapons
from craft import Craft, perp
from mothership import DEATH_BLASTS, Mothership
from parts import ENEMY_DIR, Design
from saucers import Pilot
from world import Asteroid

TOUGHNESS, FROM, CLEARANCE = 2.6, 620.0, 3.0        # where it starts to come down, and the room under it once it stands
PULL, REACH, HAUL = 280.0, 300.0, 30.0              # force of one beam, how far it reaches, and how fast it pulls ships in
HOLD, REST = 4.0, 5.0                               # seconds that the beams hold on to the player, and let go
GUN_REACH = 330.0
SAUCER_FIRST, SAUCER_WAIT, MOST_SAUCERS = 14.0, 24.0, 2
CREW, CREW_WAIT, LATER_WAIT = 7, 1.6, 9.0           # grays outside at once, seconds between them at first and later
FARMING, ROOM = 130.0, 8                            # how far along the ground it takes cows from, and how many fit in
GRAY_SCORE = 25


class Gray(Asteroid):
    """One of the crew, on foot."""
    limb, toughness = True, 5.0                     # it walks where it wants to, not where gravity takes it
    SPEED, SIGHT = 5.0, 260.0
    BOLT, HEAT, LIFE = 85.0, 0.4, 4.0               # its plasma gun is slower and weaker than a ship's

    def __init__(self, owner, planet, angle):
        super().__init__(np.zeros(2), np.zeros(2), 1.1)
        self.whale, self.planet, self.angle_on = owner, planet, angle
        self.health, self.mass, self.spin = self.toughness, 60.0, 0.0
        self.gap, self.wait, self.walk, self.facing = random.uniform(25, 100), random.uniform(1.5, 3.5), 0.0, 1
        self.gun = 0.0                              # the way its gun points
        self.settle()

    STOOP = 0.05           # how far down it can shoot, as a slope

    def settle(self):
        self.up = np.array([math.cos(self.angle_on), math.sin(self.angle_on)])
        self.pos = self.planet.pos + (self.planet.radius + 0.9) * self.up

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
        hand = self.pos + 0.6 * self.up
        way = target.pos - hand
        far = max(math.hypot(*way), 1e-6)
        self.gun = math.atan2(way[1], way[0])
        if self.wait <= 0 and far < self.SIGHT and way @ self.up > -self.STOOP * far:
            self.wait = random.uniform(2.2, 3.8)
            self.shoot(world, hand, way + target.vel * far / self.BOLT, far)

    def shoot(self, world, hand, way, far):
        """Fire in this direction, at something this far away."""
        turn = math.atan2(way[1], way[0]) + random.gauss(0, 0.06)
        bolt = weapons.Plasma(hand, self.BOLT * np.array([math.cos(turn), math.sin(turn)]), True)
        bolt.heat, bolt.life, bolt.size = self.HEAT, self.LIFE, 0.5
        bolt.touched.update(self.whale.crew)
        world.bullets.append(bolt)
        world.noise("plasma", hand, 0.5)


class Carrier(Mothership):
    """The mother ship. Its place is set from step to step, and the ground holds it like a building."""

    def __init__(self, world, planet, angle):
        parts = Design.load("carrier", ENEMY_DIR).flight_parts()
        for p in parts:
            p.tough, p.sturdy, p.footing = TOUGHNESS, TOUGHNESS, p.y <= 0        # or one slug would shake it to pieces
        self.up = np.array([math.cos(angle), math.sin(angle)])
        craft = Craft(parts, (0, 0), angle - math.pi / 2)
        self.stand = planet.radius + CLEARANCE + 0.5 - craft.r[:, 1].min()
        self.height, self.body, self.angle = FROM, planet, angle
        craft.command.saucer = Pilot(True)          # so that cows and people know it for what it is
        self.core, self.parts, self.shielded = craft.command, parts, None
        self.put(craft)
        world.crafts.append(craft)
        self.crew, self.grip = [], None
        self.crew_wait, self.saucer_wait, self.beam_wait = 1.0, SAUCER_FIRST, 3.0
        self.blasts, self.wait = DEATH_BLASTS, 0.0
        self.landed, self.sent = False, 0

    def put(self, craft):
        craft.anchor = craft.pos = self.body.pos + (self.stand + self.height) * self.up

    def update(self, world, dt):
        for g in list(self.crew):
            g.update(world, dt)
            if world.player and self.run_over(world.player, g):
                self.wound(world, g.toughness, g)
        craft = self.craft(world)
        if craft is None or self.give_way(world, craft):
            self.grip = None
            if self.crew:
                world.events.append("The grays fall over without their ship")
                for g in list(self.crew):
                    self.drop(world, g)
            self.fall_apart(world, dt)
            return
        for p in craft.parts:
            p.charge = p.type.charge
        if craft.anchor is None:                    # its feet are gone and it drops
            self.grip = craft.command.saucer.beam = None
            return
        if not self.landed:
            self.height = max(0.0, self.height - min(70.0, 0.6 * self.height + 3) * dt)
            self.put(craft)
            if self.height == 0:
                self.landed = True
                world.noise("thud", craft.pos)
                world.events.append("It has landed. Something is coming out")
        else:
            self.unload(world, craft, dt)
        target = world.player
        gap = math.hypot(*(target.pos - craft.pos)) if target else math.inf
        if target:
            lead = target.pos + target.vel * gap / weapons.PLASMA_SPEED
            craft.aim = lead + perp(lead - craft.pos) * 0.05 * math.sin(world.time * 1.9)
        for p in craft.parts:
            p.on = p.kind == "plasma" and gap < GUN_REACH and world.time % 5 < 1.0
        self.use_beams(world, craft, target, gap, dt)

    def unload(self, world, craft, dt):
        self.crew_wait -= dt
        if self.crew_wait <= 0 and len(self.crew) < CREW:
            self.sent += 1
            self.crew_wait = CREW_WAIT if self.sent < CREW else LATER_WAIT
            g = Gray(self, self.body, self.angle + random.uniform(-4, 4) / self.body.radius)
            self.crew.append(g)
            world.asteroids.append(g)
        self.saucer_wait -= dt
        if self.saucer_wait <= 0 and len(hostiles.ships(world)) < MOST_SAUCERS:
            self.saucer_wait = SAUCER_WAIT
            if hostiles.spawn(world, "saucer", craft.pos + 130.0 * self.up, np.zeros(2)):
                world.events.append("It sends out another saucer")

    def use_beams(self, world, craft, target, gap, dt):
        """All beams grab the player's ship for a while. In between one of them picks up cows."""
        pilot, beams = craft.command.saucer, tractor.beams(craft)
        self.beam_wait -= dt
        near = target and beams and gap < REACH and not target.droplet and world.warp is None
        if self.grip and (not near or self.beam_wait <= 0):
            self.grip, self.beam_wait = None, REST
        if near and not self.grip and self.beam_wait <= 0:
            self.grip, self.beam_wait = tractor.Beam(target.command), HOLD
            world.noise("field-on", craft.pos)
            world.events.append("Its beams have hold of you")
        if self.grip:
            goal = craft.pos + (craft.radius + target.radius) * self.up - target.pos
            far = max(math.hypot(*goal), 1e-6)
            if float((target.vel) @ goal) / far < min(HAUL, far):
                target.vel = target.vel + goal / far * PULL * len(beams) / target.mass * dt
            self.grip.pos, self.grip.radius, self.grip.effort, self.grip.pulling = target.pos, target.radius, 1.0, True
        self.pick_up(world, craft, pilot, bool(beams) and self.landed and not self.grip)

    def pick_up(self, world, craft, pilot, ready):
        herd = world.herd
        load = herd.carried(craft.command)
        lifted = next((a for a in load if a.lifted), None)
        if not ready:
            if lifted:                              # it drops who is still on the way up
                lifted.saucer, lifted.fall = None, 0.0
            pilot.beam = None
            return
        if lifted is None and len(load) < ROOM:
            prey = herd.nearest(craft.pos)
            if prey and math.hypot(*(prey.pos - craft.pos)) < FARMING:
                prey.saucer, lifted = craft.command, prey
                world.noise("moo" if prey.kind == "cow" else "help", prey.pos)
        if lifted is None:
            pilot.beam = None
            return
        if pilot.beam is None or pilot.beam.thing is not lifted:
            pilot.beam = tractor.Beam(lifted)
        pilot.beam.pos, pilot.beam.radius, pilot.beam.effort, pilot.beam.pulling = lifted.pos, 1.6, 1.0, True

    # ------------------------------------------------------------ the crew

    @staticmethod
    def run_over(craft, g):
        return math.hypot(*(craft.pos - g.pos)) < craft.radius + 2 and bool((np.hypot(*(craft.world_parts() - g.pos).T) < 1.5).any())

    def wound(self, world, amount, g):
        """Called for a gray when anything hits it, see world.wear_down."""
        if g not in self.crew:
            return
        g.health -= amount
        if g.health <= 0:
            world.score += GRAY_SCORE
            self.drop(world, g)

    def drop(self, world, g):
        self.crew.remove(g)
        if g in world.asteroids:
            world.asteroids.remove(g)
        world.burst(g.pos, np.zeros(2), 14)
        world.noise("sizzle", g.pos)
