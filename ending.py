"""How the last boss ends: the archangel comes down, smites the man with the eye patch, and speaks to the pilot."""
import math

import numpy as np

import lightning

SPEECH = (
    "Be not afraid.",
    "I have a thousand eyes, and every one of them has watched you fly.",
    "You left the ground in a small ship of struts and fuel, and you did not turn back.",
    "He wrapped himself in darkness, so that nobody would see how small he was.",
    "You are small too, pilot. You came anyway.",
    "The sky is quiet now. It is yours. Go and build something new.",
    "And if you ever need me, give a ship my name: Archangel.",
)
COME, SMITE, SPEAK = 4.0, 6.0, 8.0        # seconds after the man is beaten until it is there, strikes, and speaks
LEAVE = 4.0                               # seconds it takes to go
ABOVE = 95.0                              # how high over the man it stops
ASIDE = 15.0                              # room between it and the pilot's ship
CLEAR = 500.0                             # rocks this close turn to dust
LEAST = 0.6                               # seconds a line stays before a click can move on


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class Ending:
    def __init__(self, world, beast):
        self.beast, self.man, self.time = beast, beast.eye, 0.0
        self.line, self.shown = -1, 0.0           # which line it is speaking, and for how long
        self.gone = None                          # seconds since it began to leave
        self.struck = False
        world.course = None
        world.noise("choir", self.man.pos)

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
        return self.man.pos + (0.0, ABOVE + 420 * away)

    @property
    def middle(self):
        return self.man.pos + (0.0, 45.0)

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
        world.asteroids, near = [a for a in world.asteroids if a.whale or math.hypot(*(a.pos - self.man.pos)) > CLEAR], \
            [a for a in world.asteroids if not a.whale and math.hypot(*(a.pos - self.man.pos)) <= CLEAR]
        for a in near:
            world.burst(a.pos, a.vel, 6)
        self.man.vel = np.zeros(2)
        self.set_aside(world)
        if self.time >= SMITE and not self.struck:
            self.struck = True
            world.bolts += [lightning.Bolt(self.pos, self.man.pos.copy(), w) for w in (1.6, 1.0, 1.0)]
            world.noise("thunder", self.man.pos)
            self.beast.die(world)
        if self.gone is not None:
            self.gone += dt
        elif self.time >= SPEAK:
            self.shown += dt
            if self.line < 0 or self.shown > 2.8 + 0.045 * len(SPEECH[self.line]):
                self.next_line(world)

    def set_aside(self, world):
        """Bring the pilot's ship gently to a place beside the man, where it is safe and in view."""
        craft = world.player
        if craft is None:
            return
        side = 1 if craft.pos[0] >= self.man.pos[0] else -1
        way = self.man.pos + (side * (60 + craft.radius + ASIDE), 0.0) - craft.pos
        far = math.hypot(*way)
        craft.vel = way * min(1.5, 90 / max(far, 1e-6))
        if far > 400:                              # it is not even here
            craft.vel = craft.vel * 0.0
