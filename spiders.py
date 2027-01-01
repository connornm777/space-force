"""Space spiders: they hop from rock to rock, latch on to ships and take them apart piece by piece.

To the rest of the game a spider is a small asteroid that nothing pulls on, so every weapon works on it. One that sits
on a ship comes off when it is shot, when the ship spins fast, or when a force field goes up. They also live on the whale.
Some are weavers: they shoot a thread at a ship from further away and climb along it, so that dodging does not help.
Eggs, which the queen lays, stick to whatever they touch and hatch a spider there."""
import math
import random

import numpy as np

from world import Asteroid, Body

HEALTH, SIZE = 12.0, 1.7
JUMP, HOP = 240.0, 190.0             # how far away a ship or a rock can be for them to leap at it
LEAP, HOMING = 60.0, 5.0             # speed, and seconds until one that missed pulls itself to a rock on a thread
SIT = (2.0, 4.5)                     # seconds between leaps
BITE = 5.0                           # seconds to cut through an ordinary part
SHAKEN = 3.0                         # a ship that spins this fast (radians per second) throws them off
APPEAR, WAIT = (150.0, 480.0), 3.0   # how far from the ship new ones are, and seconds between them
EGG_HEALTH, EGG_SIZE, HATCH, EGG_LIFE = 4.0, 1.4, 3.5, 12.0
ABOARD = 4                           # no more than this many on the ship at once
WEB_SIZE, WEB_HEALTH, WEB_FLIES, STICKS = 1.8, 8.0, 7.0, 7.0      # seconds it flies, and seconds it holds a ship
GOO, REEL, LEASH = 0.5, 15.0, 90.0   # how it slows a ship, how hard it pulls it in, and how close to the queen
WEAVERS = 0.4                        # share of the new spiders that are weavers
THREAD, THREAD_SPEED, THREAD_FLIES, THREAD_HEALTH = 320.0, 130.0, 3.0, 5.0      # how far away a ship can be for a thread, and how fast that is
CLIMB = 32.0                         # speed along it
SCORE = 50


def unit(v):
    return v / max(math.hypot(*v), 1e-6)


class Crawler(Asteroid):
    """What spiders and eggs share: they are on a host, on a part of a ship, or in the air."""
    limb, porous = True, 0.2

    def __init__(self, swarm, pos, size):
        super().__init__(pos, (0, 0), size)
        self.whale, self.spin = self, 0.0         # it takes its own damage, see wound
        self.swarm, self.host, self.part = swarm, None, None
        self.place, self.offset, self.way = 0.0, np.zeros(2), np.array([0.0, 1.0])

    def wound(self, world, amount, piece):
        self.health -= amount
        self.glow = 0.15
        if self.health <= 0:
            self.swarm.squash(world, self)

    def settle(self, world, host):
        """Sit down on a rock, a planet or the whale."""
        rel = self.pos - host.pos
        self.host, self.part = host, None
        self.place = math.atan2(rel[1], rel[0]) - (0 if isinstance(host, Body) else host.angle)

    def ride(self, world):
        """Go along with the host. False if that is gone."""
        host = self.host
        if isinstance(host, Body):
            angle, self.vel = self.place, np.zeros(2)
        elif host in world.asteroids:
            angle, self.vel = self.place + host.angle, host.vel
        else:
            return False
        self.way = np.array([math.cos(angle), math.sin(angle)])
        self.pos = host.pos + (host.radius + 0.5 * self.radius) * self.way
        return True

    def cling(self, world, craft):
        """Stay on the part of the ship. False if that is gone."""
        if self.part not in craft.parts:
            return False
        spot = craft.world_parts()[craft.parts.index(self.part)]
        self.way = unit(craft.rotation() @ self.offset)
        self.pos, self.vel = spot + 0.8 * self.way, craft.velocity_at(spot)
        return True

    def touch(self, world):
        """What it has run into: a part of the player's ship, a rock, a piece of the whale, or a planet."""
        craft = world.player
        if craft and not craft.droplet and math.hypot(*(self.pos - craft.pos)) < craft.radius + 3:
            far = np.hypot(*(craft.world_parts() - self.pos).T)
            if far.min() < self.radius + 0.6:
                return craft.parts[int(far.argmin())]
        for a in world.asteroids:
            if not isinstance(a, Crawler) and (a.whale is None or a.whale is not world.queen) and math.hypot(*(a.pos - self.pos)) < a.radius + 0.5 * self.radius:
                return a
        body = world.nearest_body(self.pos)
        return body if world.altitude(self.pos, body) < 0 else None

    def attach(self, world, thing):
        if isinstance(thing, (Asteroid, Body)):
            self.settle(world, thing)
            return
        craft = world.player
        self.part, self.host = thing, None
        self.offset = craft.rotation().T @ (self.pos - craft.world_parts()[craft.parts.index(thing)])
        world.noise("clank", self.pos)


class Spider(Crawler):
    def __init__(self, swarm, pos):
        super().__init__(swarm, pos, SIZE)
        self.health, self.wait, self.origin = HEALTH, random.uniform(*SIT), None

    @property
    def parasite(self):
        return self.swarm.on_whale(self)

    def update(self, world, dt):
        self.wait -= dt
        craft = world.player
        if self.part is not None:
            if craft is None or not self.gnaw(world, craft, dt):
                self.fly(self.vel + 20 * self.way)
        elif self.host is not None:
            if not self.ride(world):
                self.fly(self.vel)
            elif self.wait <= 0:
                self.wait = random.uniform(*SIT)
                self.leap(world, craft)
        else:
            self.soar(world, dt)

    def fly(self, vel):
        self.origin, self.host, self.part = self.host or self.part, None, None
        self.vel, self.wait = np.array(vel, float), HOMING

    def leap(self, world, craft):
        """At a ship or the tame whale if one is close enough, otherwise to a rock nearer to the ship."""
        if craft is None:
            return
        whale = world.whale
        goals = []
        if math.hypot(*(craft.pos - self.pos)) < JUMP + craft.radius and not craft.droplet \
                and sum(s.part is not None for s in self.swarm.spiders) < ABOARD:
            goals.append(craft)
        if whale and whale.tamed and not whale.dead and not self.parasite and len(self.swarm.parasites) < self.swarm.CROWD:
            piece = min(whale.body[2:], key=lambda b: math.hypot(*(b.pos - self.pos)))
            if math.hypot(*(piece.pos - self.pos)) < JUMP + piece.radius:
                goals.append(piece)
        if self.parasite and random.random() < 0.6:
            return
        if not goals:
            here = math.hypot(*(craft.pos - self.pos))
            rocks = [a for a in world.asteroids if not a.whale and a is not self.host and math.hypot(*(a.pos - self.pos)) < HOP
                     and math.hypot(*(a.pos - craft.pos)) < here - 10]
            if not rocks:
                return
            goals.append(min(rocks, key=lambda a: math.hypot(*(a.pos - self.pos))))
        goal = random.choice(goals)
        rel, pull, time = goal.pos - self.pos, goal.vel - self.vel, 0.0
        for _ in range(3):
            time = math.hypot(*(rel + pull * time)) / LEAP
        self.fly(self.vel + LEAP * unit(rel + pull * min(time, 3.0)))
        world.noise("hiss", self.pos)

    def soar(self, world, dt):
        if self.wait <= 0:                         # missed: along a thread to the nearest rock
            rocks = [a for a in world.asteroids if not a.whale]
            if rocks:
                goal = min(rocks, key=lambda a: math.hypot(*(a.pos - self.pos)))
                self.vel = goal.vel + LEAP * unit(goal.pos - self.pos)
        self.pos = self.pos + self.vel * dt
        self.way = unit(self.vel)
        thing = self.touch(world)
        craft = world.player
        ship = craft.parts if craft else ()
        if thing is None or self.wait > HOMING - 0.6 and (thing is self.origin or thing in ship and self.origin in ship):
            return                                 # it has only just let go of this
        if thing in ship:
            if craft.field_hits is not None:       # it slides off a force field
                self.vel = craft.vel + 35 * unit(self.pos - craft.pos)
                return
            world.events.append("A spider is on your ship! Shoot it, or spin fast to shake it off")
        self.attach(world, thing)
        self.wait = random.uniform(*SIT)

    def gnaw(self, world, craft, dt):
        """Cut through the part it sits on, then go on to the next. False if it has come off the ship."""
        if abs(craft.spin) > SHAKEN or craft.field_hits is not None:
            world.events.append("You shook off a spider")
            return False
        if self.part not in craft.parts:
            far = np.hypot(*(craft.world_parts() - self.pos).T)
            near = [i for i in np.flatnonzero(far < 2.6)]
            if not near:
                return False
            i = min(near, key=lambda i: (craft.parts[i].kind == "command", far[i]))
            self.attach(world, craft.parts[i])
        self.cling(world, craft)
        if random.random() < 4 * dt:
            world.burst(self.pos, craft.vel, 2)
            world.noise("gnaw", self.pos)
        world.hurt(craft, craft.parts.index(self.part), dt / BITE)
        return True


class Weaver(Spider):
    """Ropes a ship and climbs over. It can be shot on the way, and whatever throws off a spider tears the thread."""

    def __init__(self, swarm, pos):
        super().__init__(swarm, pos)
        self.line = None

    def update(self, world, dt):
        if self.line not in self.swarm.crawlers:
            self.line = None
        if self.line and self.line.part is not None and self.part is None:
            self.climb(world, dt)
        else:
            super().update(world, dt)

    def leap(self, world, craft):
        if self.line:                              # it waits for the thread to hit something
            return
        if craft is None or craft.droplet or self.parasite or math.hypot(*(craft.pos - self.pos)) > THREAD + craft.radius \
                or sum(s.part is not None or getattr(s, "line", None) is not None for s in self.swarm.spiders) >= ABOARD:
            super().leap(world, craft)
            return
        rel, pull, time = craft.pos - self.pos, craft.vel - self.vel, 0.0
        for _ in range(3):
            time = math.hypot(*(rel + pull * time)) / THREAD_SPEED
        way = unit(rel + pull * min(time, THREAD_FLIES))
        self.line = self.swarm.add(world, Thread(self.swarm, self, self.pos + 1.5 * way, self.vel + THREAD_SPEED * way))
        world.noise("hiss", self.pos)

    def climb(self, world, dt):
        line = self.line
        rel = line.pos - self.pos
        self.host, self.origin, self.wait = None, None, HOMING       # if the thread tears, it flies on from here
        self.way = unit(rel)
        self.vel = line.vel + CLIMB * self.way
        self.pos = self.pos + self.vel * dt
        if math.hypot(*rel) < 2.2:
            self.attach(world, line.part)
            self.wait = random.uniform(*SIT)
            self.swarm.remove(world, line)
            world.events.append("A spider is on your ship! Shoot it, or spin fast to shake it off")


class Thread(Crawler):
    """The end of a weaver's thread, in the air or stuck to a ship."""

    def __init__(self, swarm, spider, pos, vel):
        super().__init__(swarm, pos, 1.0)
        self.vel, self.health, self.wait, self.spider = np.array(vel, float), THREAD_HEALTH, THREAD_FLIES, spider

    def update(self, world, dt):
        craft = world.player
        if self.spider not in self.swarm.crawlers:
            self.swarm.remove(world, self)
        elif self.part is not None:
            if craft is None or abs(craft.spin) > SHAKEN or craft.field_hits is not None or not self.cling(world, craft):
                self.swarm.squash(world, self)
        else:
            self.wait -= dt
            self.pos = self.pos + self.vel * dt
            thing = self.touch(world)
            if craft and thing in craft.parts and craft.field_hits is None:
                self.attach(world, thing)
                world.events.append("A spider is climbing over on a thread! Shoot it, or spin fast to tear the thread")
            elif thing is not None and thing is not self.spider.host or self.wait <= 0:
                self.swarm.squash(world, self)


def newborn():
    """Which kind of spider comes next."""
    return Weaver if random.random() < WEAVERS else Spider


class Egg(Crawler):
    """Flies like a rock, sticks to what it hits, and hatches there."""

    def __init__(self, swarm, pos, vel):
        super().__init__(swarm, pos, EGG_SIZE)
        self.vel, self.health, self.wait = np.array(vel, float), EGG_HEALTH, EGG_LIFE

    def update(self, world, dt):
        self.wait -= dt
        craft = world.player
        if self.part is not None or self.host is not None:
            if not (self.cling(world, craft) if self.part is not None and craft else self.host is not None and self.ride(world)):
                self.part = self.host = None
                self.wait = max(self.wait, 2.0)
            elif self.wait <= 0:
                self.hatch(world)
            return
        world.coast(self, dt)
        thing = self.touch(world)
        if world.whale and getattr(thing, "whale", None) is world.whale:       # they burst on its hide
            self.swarm.squash(world, self)
        elif thing is not None:
            self.attach(world, thing)
            self.wait = HATCH
            if self.part is not None:
                world.events.append("An egg is stuck to your ship. Shoot it before it hatches")
        elif self.wait <= 0:
            self.swarm.remove(world, self)

    def hatch(self, world):
        self.swarm.remove(world, self)
        world.burst(self.pos, self.vel, 10)
        world.noise("squash", self.pos)
        if len(self.swarm.spiders) < self.swarm.HATCHED:
            s = self.swarm.add(world, newborn()(self.swarm, self.pos))
            s.host, s.part, s.place, s.offset, s.vel = self.host, self.part, self.place, self.offset, self.vel


class Web(Crawler):
    """What the queen spits at a ship. It slows the ship down and pulls it in until it is shot, shaken off or dries out."""

    def __init__(self, swarm, queen, pos, vel):
        super().__init__(swarm, pos, WEB_SIZE)
        self.vel, self.health, self.wait, self.queen = np.array(vel, float), WEB_HEALTH, WEB_FLIES, queen

    def update(self, world, dt):
        self.wait -= dt
        craft = world.player
        if self.part is None:
            world.coast(self, dt)
            thing = self.touch(world)
            if craft and thing in craft.parts and craft.field_hits is None:
                self.attach(world, thing)
                self.wait = STICKS
                world.events.append("You are caught in her web! Shoot it, or spin fast to tear it")
            elif thing is not None or self.wait <= 0:
                self.swarm.squash(world, self)
            return
        if craft is None or self.wait <= 0 or abs(craft.spin) > SHAKEN or craft.field_hits is not None or not self.cling(world, craft):
            self.swarm.squash(world, self)
            return
        rel = self.queen.mouth - craft.pos
        pull = REEL * unit(rel) if math.hypot(*rel) > LEASH else 0.0
        craft.vel = craft.vel + (pull - GOO * craft.vel) * dt


class Swarm:
    """All spiders and eggs of a world."""
    HATCHED = 4                      # no eggs hatch while there are this many spiders
    CROWD = 4                        # no more than this many settle on the whale

    def __init__(self):
        self.crawlers, self.most, self.wait = [], 0, 1.0
        self.place = None            # (body, distance): new ones only appear while the ship is that close to it
        self.whale = None

    @property
    def spiders(self):
        return [c for c in self.crawlers if isinstance(c, Spider)]

    def on_whale(self, crawler):
        return self.whale is not None and crawler.host is not None and getattr(crawler.host, "whale", None) is self.whale

    @property
    def parasites(self):
        return [s for s in self.spiders if s.parasite]

    def add(self, world, crawler):
        self.crawlers.append(crawler)
        world.asteroids.append(crawler)
        return crawler

    def infest(self, world, host, angle, kind=Spider):
        """Put a spider on something."""
        s = kind(self, host.pos + (host.radius + 1) * np.array([math.cos(angle), math.sin(angle)]))
        s.settle(world, host)
        return self.add(world, s)

    def remove(self, world, crawler):
        if crawler in self.crawlers:
            self.crawlers.remove(crawler)
        if crawler in world.asteroids:
            world.asteroids.remove(crawler)

    def squash(self, world, crawler):
        if crawler not in self.crawlers:
            return
        self.remove(world, crawler)
        world.burst(crawler.pos, crawler.vel, 16)
        world.noise("squash", crawler.pos)
        if isinstance(crawler, Spider):
            world.kills += 1
            world.score += SCORE

    def update(self, world, dt):
        self.whale = world.whale
        for c in list(self.crawlers):
            if c in self.crawlers:
                c.update(world, dt)
        craft = world.player
        self.wait -= dt
        if craft is None:
            return
        for s in self.spiders:                     # left behind
            if math.hypot(*(s.pos - craft.pos)) > 1100 and not s.parasite:
                self.remove(world, s)
        loose = len(self.spiders) - len(self.parasites)
        if self.wait <= 0 and loose < self.most and (self.place is None or math.hypot(*(craft.pos - self.place[0].pos)) < self.place[1]):
            rocks = [a for a in world.asteroids if not a.whale and APPEAR[0] < math.hypot(*(a.pos - craft.pos)) < APPEAR[1]]
            if rocks:
                self.wait = WAIT
                self.infest(world, random.choice(rocks), random.uniform(0, 2 * math.pi), newborn())
