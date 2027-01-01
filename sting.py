"""The first part of the fight against the queen ends here: the whale bites her and cracks her shell. She drives her stinger
into it, and it dies of the poison. The pilot has to finish the fight alone."""
import math

import numpy as np

from craft import perp
from ending import smooth

NEAR, AIM = 380.0, 110.0             # how close to her the whale has to be, and the mouse, for it to go for her
DIVE, TURN, PATIENCE = 130.0, 2.2, 5.0     # its speed and turning on the way, and seconds after which it is there in any case
HOLDS, STABS, DIES = 2.4, 1.6, 6.5   # seconds that it bites, that the stinger is in it, and that it takes to die
BITE = 0.25                          # share of her health that this costs her
DRIFT = 48.0                         # speed at which it floats away
CLEAR = 200.0                        # rocks this close to the pilot's ship turn to dust
WORDS = {"dive": "The whale goes for her.", "bite": "It sinks its teeth into her. Her shell cracks!", "stab": "She drives her stinger into it.",
         "die": "Poison. The whale is dying. Finish this for it."}


def begins(world):
    """Whether the pilot has steered the whale at the queen."""
    whale, queen, craft = world.whale, world.queen, world.player
    if not (whale and queen and craft and whale.saddle and whale.tamed and not whale.dead and craft.aim is not None) or queen.bitten or queen.dead:
        return False
    return queen.gap(whale.mouth) < NEAR and queen.gap(craft.aim) < AIM


class Sting:
    span = 560.0                     # height of the view

    def __init__(self, world):
        self.world, self.time, self.stage, self.since = world, 0.0, "dive", 0.0
        self.before = world.whale.mouth
        queen = world.queen
        self.side = 1 if (self.before - queen.body[2].pos) @ perp(queen.up) > 0 else -1      # along the ground, in the sense of queen.at
        queen.facing = self.side
        world.warp = world.course = None
        world.whale.call(world)

    @property
    def over(self):
        return self.stage == "over"

    @property
    def focus(self):
        """How much of the view belongs to the scene, from 0 to 1."""
        return smooth(self.time / 1.2) * (1 - smooth((self.since - DIES + 1.5) / 1.5) * (self.stage == "die"))

    @property
    def words(self):
        return WORDS.get(self.stage)

    @property
    def shown(self):
        return self.since

    @property
    def middle(self):
        return self.world.queen.at(10, 95)

    @property
    def goal(self):
        """Where its mouth ends up: over her neck."""
        return self.world.queen.at(18, 46)

    def enter(self, stage):
        self.stage, self.since = stage, 0.0

    def skip(self, world):
        if self.time < 0.8:
            return
        while not self.over:
            self.update(world, 1 / 30)
            world.whale.update(world, 1 / 30)

    def update(self, world, dt):
        if self.over:
            return
        self.time, self.since = self.time + dt, self.since + dt
        whale, queen = world.whale, world.queen
        {"dive": self.dive, "bite": self.bite, "stab": self.stab, "die": self.die}[self.stage](world, whale, queen, dt)
        craft = world.player
        if craft is None:
            return
        for a in [a for a in world.asteroids if not a.whale and math.hypot(*(a.pos - craft.pos)) < CLEAR]:
            world.asteroids.remove(a)
            world.burst(a.pos, a.vel, 6)
        if not whale.saddle:                       # thrown off, and nobody is steering now
            rel = queen.at(190, 210) - craft.pos
            want = rel * min(1.0, 45 / max(math.hypot(*rel), 1e-6))
            craft.vel, craft.spin = craft.vel + (want - craft.vel) * min(1.0, 2.5 * dt), craft.spin * (1 - min(1.0, 2 * dt))

    def dive(self, world, whale, queen, dt):
        rel = self.goal - whale.body[0].pos
        whale.led = math.atan2(rel[1], rel[0]), DIVE, TURN
        whale.jaw = min(1.0, whale.jaw + 1.2 * dt)
        if math.hypot(*(self.goal - whale.mouth)) < 25 or self.since > PATIENCE:
            self.enter("bite")
            queen.bitten, queen.health = True, queen.health * (1 - BITE)
            queen.call(world)
            world.noise("crunch", whale.mouth)
            world.noise("boom", whale.mouth)

    def bite(self, world, whale, queen, dt):
        """It holds on and shakes her."""
        rel = self.goal + perp(queen.up) * 5 * math.sin(11 * self.since) - whale.mouth
        whale.led = whale.heading, 0.0, TURN
        whale.shift(rel * min(1.0, 6 * dt))
        whale.jaw = 0.45 + 0.2 * math.sin(11 * self.since)
        queen.body[0].glow = queen.body[1].glow = 0.2
        if int(self.since * 12) != int((self.since - dt) * 12):
            world.burst(whale.mouth, 6 * queen.up, 6)
        queen.stab = smooth((self.since - HOLDS + 0.45) / 0.45), whale.body[1].pos
        if self.since > HOLDS:
            self.enter("stab")
            world.noise("crunch", whale.body[1].pos)
            whale.call(world)
            world.burst(whale.body[1].pos, np.zeros(2), 40)

    def stab(self, world, whale, queen, dt):
        """The poison goes in."""
        whale.led = whale.heading, 0.0, TURN
        whale.jaw = max(0.3, whale.jaw - dt)
        queen.stab = 1.0, whale.body[1].pos
        whale.poison = 0.5 * self.since / STABS
        if self.since > STABS:
            self.enter("die")
            whale.saddle = None
            world.hooks = [h for h in world.hooks if h.catch not in whale.body]

    def die(self, world, whale, queen, dt):
        k = min(1.0, self.since / DIES)
        queen.stab = 1 - smooth(self.since / 0.6), queen.stab[1]
        away = queen.up + 0.6 * perp(queen.up) * self.side
        whale.led = whale.heading + 0.9 * math.sin(3.2 * self.since) * (1 - k), 0.0, 0.5
        whale.drift = away / math.hypot(*away) * DRIFT * smooth(self.since / 1.5)
        whale.jaw, whale.poison = max(0.0, whale.jaw - 0.3 * dt), 0.5 + 0.5 * k
        whale.health *= 1 - min(1.0, 1.1 * dt)     # its eyes go out one after the other
        if k >= 1:
            whale.health, whale.led, queen.stab = 0.0, None, (0.0, queen.stab[1])
            world.events.append("You are on your own now. Her shell is cracked")
            self.enter("over")
