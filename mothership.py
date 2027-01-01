"""The mothership of the machine people: one huge hostile ship, built from ordinary parts but much tougher.

It holds its orbit, shoots with everything it has left, launches homing missiles
and sends out raiders. Its weapons and its force field can be shot off one by one.
It dies with its command module, buried in the middle.
"""
import math
import random

import numpy as np

import hostiles
import missiles
from craft import Craft, perp
from parts import ENEMY_DIR, Design
from radar import Contact
from weapons import can_fire

TOUGHNESS = 1.7                      # its parts take this many times the usual damage
GUN_REACH, LASER_REACH = 320.0, 200.0
VOLLEY, PAUSE = 1.2, 3.0             # seconds of gunfire, then of quiet
SCATTER = 0.16                       # how far its guns swing around the target, in radians
MISSILE_FIRST, MISSILE_WAIT, MISSILE_REACH = 8.0, 12.0, 900.0
ESCORT_FIRST, ESCORT_WAIT, MOST_ESCORTS = 25.0, 45.0, 2
SCORE = 1000
DEATH_BLASTS, BLAST_GAP = 14, 0.22
DOOMED = 0.35                        # with less of the ship than this left, the rest blows up


class Mothership:
    def __init__(self, world, body, radius, angle):
        """Put it in a circular orbit around a planet."""
        parts = Design.load("mothership", ENEMY_DIR).flight_parts()
        for p in parts:
            p.tough, p.on = TOUGHNESS, p.kind == "field"
        out = np.array([math.cos(angle), math.sin(angle)])
        craft = Craft(parts, body.pos + out * radius, 0.0, -perp(out) * body.orbit_speed(radius))
        world.crafts.append(craft)
        self.core, self.parts, self.body = craft.command, parts, body
        self.missile_wait, self.escort_wait = MISSILE_FIRST, ESCORT_FIRST
        self.shielded, self.blasts, self.wait = True, DEATH_BLASTS, 0.0

    def craft(self, world):
        return next((c for c in world.crafts if self.core in c.parts), None)

    def alive(self, world):
        return self.craft(world) is not None

    def hull(self, world):
        """Its health: 1 when whole, 0 when too much is shot off or worn down for it to hold together."""
        craft = self.craft(world)
        whole = sum(p.kind != "strut" for p in self.parts)         # nothing hurts the struts
        left = sum(1 - p.damage for p in craft.parts if p.kind != "strut") / whole if craft else 0.0
        return max(0.0, (left - DOOMED) / (1 - DOOMED))

    def give_way(self, world, craft):
        """Blow up the command module once too little is left. Returns whether it did."""
        if self.hull(world) > 0:
            return False
        world.break_up(craft, [craft.parts.index(self.core)], ())
        return True

    def update(self, world, dt):
        craft = self.craft(world)
        if craft is None or self.give_way(world, craft):
            self.fall_apart(world, dt)
            return
        for p in craft.parts:
            p.charge, p.ammo = p.type.charge, p.type.ammo
        # keep station: gently back to a circular orbit, without turning
        out = craft.pos - self.body.pos
        r = math.hypot(*out)
        craft.vel = craft.vel + (-perp(out / r) * self.body.orbit_speed(r) - craft.vel) * 0.3 * dt
        craft.spin *= 1 - 0.3 * dt

        shielded = any(p.kind == "field" for p in craft.parts)
        if self.shielded and not shielded:
            world.events.append("The mothership's force field is down")
            world.noise("field-off", craft.pos)
        self.shielded = shielded
        for p in craft.parts:
            p.on = p.kind == "field"
        if world.player:
            self.attack(world, craft, world.player, dt)

    def attack(self, world, craft, target, dt):
        rel = target.pos - craft.pos
        dist = math.hypot(*rel)
        lead = rel + (target.vel - craft.vel) * dist / hostiles.BULLET_SPEED
        way = math.atan2(lead[1], lead[0]) + SCATTER * math.sin(world.time * 2.3)
        craft.aim = craft.pos + dist * np.array([math.cos(way), math.sin(way)])
        firing = world.time % (VOLLEY + PAUSE) < VOLLEY
        for p in craft.parts:
            if p.kind == "gun":
                p.on = firing and dist < GUN_REACH
            elif p.kind == "laser":        # burns between the volleys
                p.on = not firing and dist < LASER_REACH
        hostiles.defend(world, craft)

        self.missile_wait -= dt
        launchers = [i for i, p in enumerate(craft.parts) if p.kind == "missile" and can_fire(craft, i)]
        if self.missile_wait <= 0 and launchers and dist < MISSILE_REACH:
            self.missile_wait = MISSILE_WAIT
            missiles.launch(world, craft, random.choice(launchers), Contact(target), hostile=True)
            world.events.append("Missile incoming, shoot it down")
            world.noise("incoming", target.pos)
        self.escort_wait -= dt
        if self.escort_wait <= 0 and len(hostiles.ships(world)) <= MOST_ESCORTS:
            self.escort_wait = ESCORT_WAIT
            hostiles.spawn(world, "raider", craft.pos + rel / max(dist, 1e-6) * (craft.radius + 22), craft.vel)

    def fall_apart(self, world, dt):
        """A chain of explosions through what is left."""
        if self.blasts == DEATH_BLASTS:
            world.score += SCORE
            world.events.append("Mothership destroyed")
        self.wait -= dt
        if self.blasts and self.wait <= 0:
            self.blasts, self.wait = self.blasts - 1, BLAST_GAP
            ours = set(map(id, self.parts))
            wrecks = [c for c in world.crafts if not c.command and id(c.parts[0]) in ours]
            if wrecks:
                c = random.choice(wrecks)
                missiles.blast(world, random.choice(c.world_parts()), c.vel)
