"""How the last boss ends: the archangel comes down, tears the cursed treasure out of the hole and destroys it, strikes the final blow, and
speaks to the pilot."""
import math

import numpy as np

import lightning

SPEECH = (
    "Be not afraid.",
    "The curse is broken, and the dark is gone with it.",
    "So is the man who followed his gold inside. Once he was in there, he could not be saved.",
    "I have a thousand eyes, and every one of them has watched you fly.",
    "You left the ground in a small ship of struts and fuel, and you did not turn back.",
    "The sky is quiet now. It is yours. Go and build something new.",
    "And if you ever need me, give a ship my name: Archangel.",
)
COME, CURSE, SMITE, SPEAK = 4.0, 6.4, 9.4, 13.4     # seconds after the hole is beaten until it is there, destroys the curse, strikes the hole, and speaks
RISES = 1.8                               # seconds that the treasure takes to come out of the hole
LEAVE = 4.0                               # seconds it takes to go
ABOVE = 105.0                             # how high over the hole it stops
ASIDE = 15.0                              # room between it and the pilot's ship
CLEAR = 500.0                             # rocks this close turn to dust
LEAST = 0.6                               # seconds a line stays before a click can move on


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class Ending:
    def __init__(self, world, beast):
        self.beast, self.place, self.time = beast, beast.hole.pos.copy(), 0.0
        self.line, self.shown = -1, 0.0           # which line it is speaking, and for how long
        self.gone = None                          # seconds since it began to leave
        self.struck = 0                           # how often it has struck
        self.side = 1 if world.player is None or world.player.pos[0] >= self.place[0] else -1       # where the pilot is
        world.course = None
        world.noise("choir", self.place)

    @property
    def over(self):
        return self.gone is not None and self.gone > LEAVE

    @property
    def focus(self):
        """How much of the view belongs to the scene, from 0 to 1."""
        return smooth(self.time / 3) * (1 - smooth(((self.gone or 0.0) - LEAVE + 2) / 2))

    @property
    def words(self):
        return SPEECH[self.line] if 0 <= self.line < len(SPEECH) and self.gone is None else None

    @property
    def pos(self):
        """Where the archangel is."""
        away = (1 - smooth(self.time / COME)) + smooth((self.gone or 0.0) / LEAVE)
        return self.place + (0.0, ABOVE + 420 * away)

    @property
    def middle(self):
        return self.place + (0.0, 45.0)

    @property
    def chest(self):
        """Where the cursed treasure is, once it has been pulled out of the hole."""
        k = smooth((self.time - CURSE + RISES) / (RISES - 0.3))
        return self.place + k * np.array([-50.0 * self.side, 10.0 + 12 * k])

    lid = 1.0                                     # the chest stands open

    @property
    def chest_out(self):
        return CURSE - RISES < self.time < CURSE

    @property
    def target(self):
        """What it looks at: the curse, then the hole, and then the pilot."""
        return self.chest if self.time < CURSE + 0.8 else self.place if self.time < SMITE + 1.5 else None

    def next_line(self, world):
        self.line, self.shown = self.line + 1, 0.0
        if self.line >= len(SPEECH):
            self.gone = 0.0
            world.noise("choir", self.pos)
        else:
            world.noise("voice", self.pos)

    def skip(self, world):
        """The pilot has read this line."""
        if self.words and self.shown > LEAST:
            self.next_line(world)

    def update(self, world, dt):
        if self.over:
            return
        self.time += dt
        world.asteroids, near = [a for a in world.asteroids if a.whale or math.hypot(*(a.pos - self.place)) > CLEAR], \
            [a for a in world.asteroids if not a.whale and math.hypot(*(a.pos - self.place)) <= CLEAR]
        for a in near:
            world.burst(a.pos, a.vel, 6)
        self.set_aside(world)
        if self.time >= (CURSE, SMITE, math.inf)[self.struck]:
            spot = (self.chest, self.place)[self.struck].copy()
            self.struck += 1
            world.bolts += [lightning.Bolt(self.pos, spot, w) for w in (1.6, 1.0, 1.0)]
            world.noise("thunder", spot)
            world.burst(spot, np.zeros(2), 50)
            if self.struck == 1:
                world.noise("coins", spot)
                self.beast.call(world, self.place)
            else:
                self.beast.fall_apart(world)
        if self.gone is not None:
            self.gone += dt
        elif self.time >= SPEAK:
            self.shown += dt
            if self.line < 0 or self.shown > 2.8 + 0.045 * len(SPEECH[self.line]):
                self.next_line(world)

    def set_aside(self, world):
        """Bring the pilot's ship gently to a place beside the hole, where it is safe and in view."""
        craft = world.player
        if craft is None:
            return
        way = self.place + (self.side * (60 + craft.radius + ASIDE), 0.0) - craft.pos
        far = math.hypot(*way)
        craft.vel = way * min(1.5, 90 / max(far, 1e-6))
        if far > 400:                              # it is not even here
            craft.vel = craft.vel * 0.0
