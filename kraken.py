"""Something that lives in a black hole. Its arms reach out, take hold of ships and asteroids, and drag them in.

Its arms are only darkness, and shots go right through them until its eye has been hit. It only opens the eye for ships that come close. Once all its arms are off, the hole swells and the pilot has to outrun it. Then it throws small black holes, each one
a piece of itself, until it is back to its first size. Then it is afraid: it keeps its eye shut, shoots beams of radiation in
all directions, and only peeks out to see where the pilot is. Hurt in those moments, it shrinks until it has no strength left.
What woke it is in arrival.py, and who finishes it in ending.py."""
import math
import random

import numpy as np

import ending
from base import Station
from craft import perp
from mining import Gold
from world import DT, HOLE_SPAWN_DELAY, Asteroid, Body, World

HORIZON, SURFACE_GRAVITY = 40.0, 900.0
START = 1400.0                      # where the station with the hangar is, and the player starts
ARMS, JOINTS = 6, 15
REACH, LONGEST = 520.0, 900.0       # how far from the hole an arm goes, and how far after somebody who hurts it
THICK, THIN = 17.0, 3.5             # radius of an arm at its root and at its tip
HEALTH, FLINCH = 600.0, 250.0       # and how much hurt makes it let go of what it holds
SPEED, AGILITY = 125.0, 170.0       # of a tip that reaches for something
TRY_TIME, REST = 7.0, (2.5, 6.0)    # seconds until it gives up, and between attempts
GRIP, REEL = 140.0, 38.0            # force it pulls ships with, and speed at which it reels them in
ROCK_REEL = 60.0
AT_ONCE = 2                         # arms that go for the player at the same time
ANGER = 8.0                         # seconds an arm stays after the player when hurt
LUNGE = (14.0, 24.0)                # seconds between long lunges at a player who stays out of reach
REGROW = 30.0
HIT_MOST, HEAL = 250.0, 80.0         # most hurt all arms together take at once, and how much more they can take every second after that
EYE_OPENS, EYE_SHUTS = 540.0, 600.0  # how close a ship has to come before it looks, and how far away it stops looking
EYE_HEALTH, WEAK = 90.0, 16.0       # hurt the open eye takes, and seconds in which the arms can be hurt after that
STUN = 5.0                          # seconds the arms hang limp once the eye is hit
SCORE = 150
GOLD, GOLD_RING, GOLD_SIZE = 18, (190.0, 420.0), (2.0, 3.8)     # lumps of gold around the hole, how far out, and how big
GOLD_DELAY, GOLD_FROM = 1.6, 330.0   # seconds between new ones once it eats them, and how far outside the hole they come from
HUNGER = 9.0                        # speed at which it draws them in
ROCKS, ROCK_DELAY = 32, 2.5 * HOLE_SPAWN_DELAY

WARNING, SWELL_TIME, CALM = 4.0, 13.0, 3.0       # seconds before it swells, while it does, and before it throws
SWOLLEN, SWELL_PULL = 650.0, 1.6e6    # radius it grows to, and how strongly it pulls from then on
THROWS, THROW_WAIT = 11, (3.4, 1.7) # small black holes, and seconds between them: at first, and at the end
SPAWN_RADIUS, SPAWN_REACH, SPAWN_PULL, SPAWN_SPEED, SPAWN_TIME = 10.0, 95.0, 42000.0, 150.0, 16.0
THROW_AT = 1700.0                   # it waits until the ship is this close
WILL, PEEK_MOST = 900.0, 150.0       # hurt its eye takes before the dark falls apart, and how much of that in one look
LOOKS, LOOKS_AT = 2.4, 650.0        # seconds it peeks out, and how close a ship has to be for that
TRICKLE, GUSH, DRY = 1.5, 0.9, 0.35  # seconds a beam is thin and harmless, at full strength, and fading
BEAM, BEAM_LONG, BEAM_BURN = 9.0, 2600.0, 1.5    # half its width, its length, and damage to an ordinary part in a second
SALVO, BETWEEN = (4, 8), 0.45       # beams between two looks, at first and at the end, and seconds between them
SHED, KEPT = 0.008, 0.3             # share of itself that it loses with every beam, but never below the second
SMALLEST = 0.35                     # how small the hole gets, compared with the start
FADE = 3.0                          # seconds in which the last of the dark evaporates
END_SCORE = 5000


def direction(a):
    return np.array([math.cos(a), math.sin(a)])


def turn_to(now, want, most):
    off = (want - now + math.pi) % (2 * math.pi) - math.pi
    return now + max(-most, min(most, off))


class Dark(Body):
    """A black hole that is alive. It does not slow ships far away from it, however large it gets."""
    light_speed = 400.0


class Flesh(Asteroid):
    """A joint of an arm."""
    toughness = HEALTH
    tender = 3.0                    # it shrugs off bullets better than burns
    porous = 0.12
    limb = True                     # it goes where its arm goes, not where gravity takes it

    def __init__(self, owner, arm, radius):
        super().__init__((0, 0), (0, 0), radius)
        self.whale, self.arm, self.mass, self.spin = owner, arm, 900.0, 0.0


class Pupil(Flesh):
    """The open eye. It fills the hole, so whatever flies into the hole hits it."""
    def __init__(self, owner):
        super().__init__(owner, None, owner.hole.radius)
        self.pos = owner.hole.pos.copy()


class Beam:
    """Radiation that shoots out of the hole, a harmless trickle at first."""

    def __init__(self, angle):
        self.way, self.age = direction(angle), 0.0

    @property
    def hot(self):
        return TRICKLE <= self.age < TRICKLE + GUSH

    @property
    def strength(self):
        """How much of its full width it has, from 0 to 1."""
        if self.age < TRICKLE:
            return 0.0
        return min(1.0, (self.age - TRICKLE) / 0.08, max(0.0, (TRICKLE + GUSH + DRY - self.age) / DRY))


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
    THROW_AT = THROW_AT                      # missions.py asks for it
    saddle = None                   # nobody rides this one, see whale.py

    def __init__(self, world, hole):
        self.hole, self.regrows = hole, True
        self.arms = [Arm(self, k) for k in range(ARMS)]
        self.severed = []           # [points, radii, velocity, age] of arms that were cut off
        self.cut, self.roar, self.lunge = 0, 0.0, LUNGE[0]
        self.phase, self.time = "arms", 0.0      # then swell, throw, beams, judged, fade and dead; and seconds in it
        self.small, self.left, self.wait = [], THROWS, 0.0           # [body, velocity, age] of thrown holes, and how many are to come
        self.pupil, self.lid = Pupil(self), 0.0  # the eye, and how far it is open
        self.spare = HIT_MOST                    # hurt the arms can still take right now
        self.sore, self.weak = 0.0, 0.0          # hurt of the eye, and seconds the arms stay weak
        self.beams, self.to_come = [], 0         # the beams there are now, and how many more before it looks again
        self.will, self.looking, self.taken = WILL, 0.0, 0.0          # what is left of it, seconds it still looks, and hurt during this look
        self.gulp = 0.0                          # flares up when it swallows gold, from 1 to 0
        self.seen = None                         # where it saw the ship
        self.start = hole.radius                 # its radius when it began to swell
        for arm in self.arms:
            self.place(world, arm, None)

    # ------------------------------------------------------------ being hurt

    def wound(self, world, amount, piece):
        if piece is self.pupil:
            (self.blind if self.phase == "beams" else self.sting)(world, amount)
            return
        arm = piece.arm
        if not arm.alive:
            return
        if not self.weak:
            return
        amount = min(amount, self.spare)
        self.spare -= amount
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

    def sting(self, world, amount):
        """The eye is hit. Once it has had enough it shuts, and the arms lose their hold and their strength for a while."""
        if self.weak or self.phase != "arms":
            return
        self.sore += amount
        self.pupil.glow = 1.0
        if self.sore < EYE_HEALTH:
            return
        self.weak, self.sore = WEAK, 0.0
        for arm in self.arms:
            if arm.alive:
                self.let_go(arm)
                arm.anger, arm.hurt = 0.0, 0.0
        self.show_eye(world, False)
        self.harden(world, False)
        world.burst(self.hole.pos, np.zeros(2), 40)
        self.call(world, self.hole.pos)
        world.events.append("You hit its eye! Shoot the arms now")

    def blind(self, world, amount):
        """It is hurt while it peeks out. It can only take so much of that before it shuts the eye again."""
        amount = min(amount, PEEK_MOST - self.taken)
        self.will, self.taken = self.will - amount, self.taken + amount
        self.pupil.glow = 1.0
        if self.taken >= PEEK_MOST or self.will <= 0:
            self.looking = 0.0
            self.show_eye(world, False)
            world.burst(self.hole.pos, np.zeros(2), 40)
            self.call(world, self.hole.pos)

    def show_eye(self, world, there):
        if there != (self.pupil in world.asteroids):
            (world.asteroids.append if there else world.asteroids.remove)(self.pupil)

    def harden(self, world, hard):
        """Weak arms are flesh that shots can hit. Otherwise there is nothing to hit."""
        world.asteroids = [a for a in world.asteroids if getattr(a, "arm", None) is None]
        if not hard:
            world.asteroids += [j for a in self.arms if a.alive for j in a.joints]

    def look(self, world, dt):
        """Open the eye for a ship that is close, unless it still hurts."""
        craft, grown = world.player, self.hole.radius - HORIZON
        before, self.weak = self.weak, max(0.0, self.weak - dt)
        if before and not self.weak:
            world.events.append("Its arms are only darkness again")
            self.harden(world, True)
        near = craft is not None and self.gap(craft) < grown + (EYE_SHUTS if self.lid > 0.5 else EYE_OPENS)
        self.lid = max(0.0, min(1.0, self.lid + (1.5 if near and not self.weak else -1.5 - 4 * bool(self.weak)) * dt))
        if not self.lid:
            self.sore = 0.0                      # it has had time to rest
        self.pupil.pos, self.pupil.vel, self.pupil.radius = self.hole.pos.copy(), np.zeros(2), self.hole.radius * 1.03
        self.pupil.glow = max(0.0, self.pupil.glow - 3 * dt)
        self.show_eye(world, self.lid > 0.5)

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
        if not any(a.alive for a in self.arms):
            self.enter("swell")
            self.show_eye(world, False)
            self.weak = 0.0
            self.start = self.hole.radius
            world.events.append("Something is wrong with the dark")

    def enter(self, phase):
        self.phase, self.time = phase, 0.0

    @property
    def share(self):
        """How much is left of what the pilot has to get through now, from 1 to 0."""
        if self.phase == "arms":
            return sum(max(0.0, a.health) for a in self.arms if a.alive) / HEALTH / ARMS
        return self.left / THROWS if self.phase in ("swell", "throw") else max(0.0, self.will / WILL)

    def call(self, world, pos):
        world.noise("whale", pos)
        self.roar = 2.5

    def regrow(self, world, arm):
        arm.gone, arm.health, arm.root = 0.0, HEALTH, arm.slot
        arm.tip, arm.vel = self.hole.pos + direction(arm.slot) * 60, np.zeros(2)
        self.place(world, arm, None)
        if self.weak:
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
            far = math.hypot(*(a.pos - arm.tip)) - 120 * a.gold          # it is greedy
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
        self.gulp = max(0.0, self.gulp - 1.4 * dt)
        for old in self.severed:
            old[0] = old[0] + old[2] * dt - (old[0] - self.hole.pos) * 0.12 * old[3] * dt
            old[3] += dt
        self.severed = [s for s in self.severed if s[3] < 5]
        self.time += dt
        self.move_small(world, dt)
        if self.phase != "arms":
            {"swell": self.swell, "throw": self.throw, "beams": self.radiate, "fade": self.fade, "judged": self.wait_for_it, "dead": lambda *_: None}[self.phase](world, dt)
            return
        self.look(world, dt)
        self.spare = min(HIT_MOST, self.spare + HEAL * dt)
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

    # ------------------------------------------------------------ once the arms are gone

    def resize(self, radius, pull):
        self.hole.radius, self.hole.surface_gravity = radius, pull / radius ** 2

    def swell(self, world, dt):
        if self.time < WARNING:
            return
        if self.time - dt < WARNING:
            world.events.append("It is growing. Get away from it!")
            self.call(world, self.hole.pos)
        k = min(1.0, (self.time - WARNING) / SWELL_TIME)
        self.resize(self.start + (SWOLLEN - self.start) * k * (0.6 + 0.4 * k), SWELL_PULL)
        self.roar = max(self.roar, 0.7 * (k < 1))
        if self.time > WARNING + SWELL_TIME + CALM:
            self.enter("throw")

    def throw(self, world, dt):
        """Each small hole is a piece of itself, so it shrinks with every one."""
        self.wait -= dt
        goal = self.start + (SWOLLEN - self.start) * self.left / THROWS
        if self.hole.radius > goal:
            self.resize(max(goal, self.hole.radius - 40 * dt), SWELL_PULL * (0.3 + 0.7 * self.left / THROWS))
        if self.wait > 0 or world.player is None:
            return
        if not self.left:
            self.enter("beams")
            self.to_come, self.wait = SALVO[0], 1.0
            self.call(world, self.hole.pos)
            world.events.append("It is small again, and afraid. Watch out for its beams")
            return
        if self.gap(world.player) > THROW_AT:
            return
        self.left -= 1
        early, late = THROW_WAIT
        self.wait = late + (early - late) * self.left / THROWS + (2.0 if not self.left else 0.0)
        rel = world.player.pos - self.hole.pos
        out = rel / max(math.hypot(*rel), 1e-6)
        start = self.hole.pos + out * (self.hole.radius + SPAWN_RADIUS)
        rel, vel = world.player.pos - start, world.player.vel
        time = 0.0
        for _ in range(4):                       # where the ship will be if it keeps going
            time = math.hypot(*(rel + vel * time)) / SPAWN_SPEED
        way = rel + vel * min(time, 6.0)
        body = Dark("", start, SPAWN_RADIUS, SPAWN_PULL / SPAWN_RADIUS ** 2, SPAWN_REACH, (0, 0, 0), deadly=True, hole=True)
        self.small.append([body, way / max(math.hypot(*way), 1e-6) * SPAWN_SPEED, 0.0])
        world.bodies.insert(0, body)             # close by, only its own pull counts
        world.noise("hole-go", start)
        self.roar = 0.8

    def radiate(self, world, dt):
        """Blind, it shoots in all directions. Then it opens its eye for a moment, and the next beam goes where it saw the ship."""
        craft = world.player
        self.wait -= dt
        for beam in list(self.beams):
            before = beam.hot
            beam.age += dt
            if beam.hot:
                if not before:
                    world.noise("beam", craft.pos if craft else self.hole.pos)
                self.burn(world, beam, dt)
            elif beam.age > TRICKLE + GUSH + DRY:
                self.beams.remove(beam)
        if self.looking > 0:
            self.looking -= dt
            if craft:
                self.seen = craft.pos.copy()
        elif self.to_come:
            if self.wait <= 0:
                angle = random.uniform(0, 2 * math.pi)
                if self.seen is not None:
                    angle, self.seen = math.atan2(*(self.seen - self.hole.pos)[::-1]), None
                self.beams.append(Beam(angle))
                self.to_come, self.wait = self.to_come - 1, BETWEEN
                self.will = max(min(self.will, KEPT * WILL), self.will - SHED * WILL)
        elif not self.beams and not self.lid:
            left = max(0.0, self.will / WILL)
            if craft and self.gap(craft) < LOOKS_AT:
                self.looking, self.taken = LOOKS, 0.0
                world.noise("gnaw", self.hole.pos)
            self.to_come, self.wait = round(SALVO[1] + (SALVO[0] - SALVO[1]) * left), 0.5
        self.lid = max(0.0, min(1.0, self.lid + (5 if self.looking > 0 else -6) * dt))
        goal = self.start * (SMALLEST + (1 - SMALLEST) * max(0.0, self.will / WILL))
        self.resize(max(goal, self.hole.radius - 12 * dt), SWELL_PULL * 0.3)
        self.pupil.pos, self.pupil.vel, self.pupil.radius = self.hole.pos.copy(), np.zeros(2), self.hole.radius * 1.03
        self.pupil.glow = max(0.0, self.pupil.glow - 3 * dt)
        self.show_eye(world, self.lid > 0.5 and self.looking > 0)
        if self.will <= 0:
            self.show_eye(world, False)
            self.beams = []
            self.enter("judged")
            for entry in self.small:
                entry[2] = SPAWN_TIME + 1
            self.call(world, self.hole.pos)
            world.ending = ending.Ending(world, self)

    def burn(self, world, beam, dt):
        """Everything in the beam is damaged, and a force field takes the edge off."""
        def inside(points, room):
            rel = points - self.hole.pos
            ahead, aside = rel @ beam.way, np.abs(rel @ perp(beam.way))
            return (ahead > 0) & (ahead < BEAM_LONG) & (aside < BEAM + room)
        craft = world.player
        if craft and not craft.droplet:
            share = 0.4 if craft.field_hits is not None else 1.0
            for part in [craft.parts[i] for i in np.flatnonzero(inside(craft.world_parts(), 0.5))]:
                craft = world.player                 # it is rebuilt when it loses a part
                if craft and part in craft.parts:
                    world.hurt(craft, craft.parts.index(part), share * BEAM_BURN * dt)
            if world.player and random.random() < 8 * dt and inside(world.player.pos[None], 0.5)[0]:
                world.burst(world.player.pos, world.player.vel, 4)
        rocks = [a for a in world.asteroids if not a.whale]
        if rocks:
            for k in np.flatnonzero(inside(np.array([a.pos for a in rocks]), 2.0)):
                world.wear_down(rocks[k], 40 * dt, beam.way * 10, False)

    def move_small(self, world, dt):
        for entry in list(self.small):
            body, vel, age = entry
            body.pos = body.pos + vel * dt
            entry[2] += dt
            if age > SPAWN_TIME:
                self.small.remove(entry)
                world.bodies.remove(body)
                world.burst(body.pos, vel, 15)

    def wait_for_it(self, world, dt):
        """Beaten, but the final blow is not the pilot's, see ending.py."""
        self.lid = min(1.0, self.lid + 2 * dt)
        self.resize(self.hole.radius, SWELL_PULL * 0.05)

    def fall_apart(self, world):
        self.start = self.hole.radius
        self.enter("fade")
        self.call(world, self.hole.pos)

    def fade(self, world, dt):
        k = min(1.0, self.time / FADE)
        self.resize(max(1.0, self.start * (1 - k)), 2e5 * (1 - k) + 1)
        if k < 1:
            return
        world.bodies[world.bodies.index(self.hole)] = Body("Nothing", np.array([0.0, -60000.0]), 900, 1e-6, math.inf, (30, 30, 40))
        self.enter("dead")
        world.score += END_SCORE
        world.burst(self.hole.pos, np.zeros(2), 60)
        world.noise("hole-out", self.hole.pos)

    # ------------------------------------------------------------ the arms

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
            if arm.wait <= 0 and self.weak <= WEAK - STUN:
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
        hole = Dark("It", np.zeros(2), HORIZON, SURFACE_GRAVITY, math.inf, (0, 0, 0), deadly=True, hole=True)
        self.bodies = [hole]
        craft.pos, craft.vel = np.array([0.0, START]), np.array([hole.orbit_speed(START), 0.0])
        self.kraken = None
        self.wake()
        self.base = Station(START, hole.orbit_speed(START))
        self.hostile_wait = 15.0
        self.greedy, self.gold_wait, self.haul = False, 0.0, None      # whether there is gold, and the lump that the pirate reels in
        self.gild()
        for _ in range(ROCKS // 2):
            self.add_rock(random.uniform(350, 1000))

    def add_rock(self, r):
        hole, out = self.bodies[0], direction(random.uniform(0, 2 * math.pi))
        if math.hypot(*(out * r - self.player.pos)) > 150:
            self.asteroids.append(Asteroid(out * r, -perp(out) * hole.orbit_speed(r) * random.uniform(0.75, 1.05), random.uniform(1.5, 5.5)))

    def wake(self):
        if self.kraken is None:
            self.bodies[0].name = "It"
            self.kraken = Kraken(self, self.bodies[0])

    def sleep(self):
        """An ordinary black hole, as far as anyone can tell."""
        self.kraken, self.hostile_wait = None, math.inf
        self.bodies[0].name = "The one"
        self.asteroids = [a for a in self.asteroids if not a.whale and not a.gold]
        self.greedy = False

    def gild(self):
        """A ring of gold around the hole. It is what brings the pirate here, and what the hole eats once it is awake."""
        self.greedy = True
        for k in range(GOLD):
            self.add_gold(random.uniform(*GOLD_RING), 2 * math.pi * (k + random.uniform(0.1, 0.9)) / GOLD)
        self.haul = Gold((0, 0), (0, 0), 7.0)

    def add_gold(self, r, a):
        hole, out = self.bodies[0], direction(a)
        pos = hole.pos + out * r
        if self.player is None or math.hypot(*(pos - self.player.pos)) > 120:
            self.asteroids.append(Gold(pos, -perp(out) * hole.orbit_speed(r), random.uniform(*GOLD_SIZE)))

    def hoard(self, dt):
        """Gold spirals into the hole, and more of it comes from farther out. It never has enough."""
        hole, beast = self.bodies[0], self.kraken
        lumps = [a for a in self.asteroids if a.gold]
        for a in lumps:
            rel = a.pos - hole.pos
            r = max(math.hypot(*rel), 1e-6)
            if r < hole.radius + a.radius + math.hypot(*a.vel) * dt:      # before it falls in like an ordinary rock and feeds the hole
                self.asteroids.remove(a)
                self.burst(a.pos, a.vel * 0.2, 12)
                self.noise("coins", a.pos)
                self.noise("swallow", a.pos)
                if beast:
                    beast.gulp = 1.0
            else:                                    # always on a circle, which gets smaller and smaller
                want = perp(rel / r) * math.copysign(hole.orbit_speed(r), float(perp(rel) @ a.vel)) - rel / r * HUNGER * (1 + 260 / r)
                a.vel = a.vel + (want - a.vel) * min(1.0, 0.8 * dt)
        self.gold_wait -= dt
        if self.gold_wait <= 0 and len(lumps) < GOLD:
            self.gold_wait = GOLD_DELAY
            self.add_gold(hole.radius + GOLD_FROM * random.uniform(0.8, 1.3), random.uniform(0, 2 * math.pi))

    def join(self, old):
        """Take over from the world of the two holes, now that they are one: everything around the hole stays as it is."""
        self.player, self.crafts, self.radar = old.player, old.crafts, old.radar
        self.asteroids = [a for a in self.asteroids if a.whale] + [a for a in old.asteroids if not a.whale]
        for name in ("bullets", "sparks", "missiles", "blasts", "slugs", "hooks", "tractor", "course", "warp", "bolts", "score", "time", "kills", "broken", "events"):
            setattr(self, name, getattr(old, name))
        self.base = Station(old.base.radius, self.bodies[0].orbit_speed(old.base.radius), old.base.angle)

    def step(self):
        super().step()
        if self.arrival:
            self.arrival.update(self, DT)
        if self.greedy and (self.arrival.inside if self.arrival else self.kraken) and not (self.kraken and self.kraken.phase in ("judged", "fade", "dead")):
            self.hoard(DT)
        if self.kraken is None:
            return
        if not self.arrival or self.arrival.over:
            self.kraken.update(self, DT)
        if self.kraken.phase != "arms":
            self.hostile_wait = math.inf             # nobody else dares to come near

    def populate(self):
        if self.player is None or self.kraken and self.kraken.phase in ("judged", "fade", "dead"):
            return
        self.asteroids = [a for a in self.asteroids if a.whale or math.hypot(*a.pos) < 2500]
        self.spawn_wait -= DT
        if self.spawn_wait <= 0 and sum(not a.whale and not a.gold for a in self.asteroids) < ROCKS:
            self.spawn_wait = ROCK_DELAY
            self.add_rock(random.uniform(900, 1300))
