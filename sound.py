"""Sound: every effect is worked out from noise and tones at start-up, so there are no audio files
for them. Only the music is in files, see music.py.

The simulation only notes what made a noise and where (World.noise). The flight
screen hands those notes to a Sound, which makes far things quiet and puts them
on the left or right. Engines and other steady sounds are loops that never stop
playing; only their volume changes.
"""
import math
import random

import numpy as np
import pygame

import parts
from music import CALM, Music

RATE = 44100
BUFFER = 512               # samples worked out at a time; more is safer but makes sounds late
HEARING = 60.0             # distance at which a sound has dropped to half
REPEAT_GAP = 0.05          # the same effect is not started again sooner than this
VARIANTS = {"gun": ["gun", "gun 2", "gun 3"]}      # picked at random, so rapid fire sounds less mechanical
FADE = 8.0                 # how quickly loops follow their target volume
STEP = 0.1                 # one press of a volume key
VOLUME_FILE = "volume.txt"
MIX = ("music", "effects", "ambience", "levels")    # these have a volume of their own, on top of the one for everything. "music" is that of the bosses
AMBIENCE = ("space", "wind", "hole", "dread")       # loops that belong to the surroundings


# ------------------------------------------------------------ building blocks

def clock(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def hiss(rng, seconds, low, high, tilt=0.5):
    """Noise between two frequencies, peaking at 1. It repeats without a seam, so it can loop."""
    n = int(seconds * RATE)
    f = np.maximum(np.fft.rfftfreq(n, 1 / RATE), 1e-3)
    size = f ** -tilt / (1 + (low / f) ** 6) / (1 + (f / high) ** 6)
    wave = np.fft.irfft(size * np.exp(2j * math.pi * rng.random(len(f))), n)
    return wave / np.abs(wave).max()


def tone(seconds, start, end=None):
    """A sine wave that slides from one pitch to another."""
    t = clock(seconds)
    pitch = start * ((end or start) / start) ** (t / seconds)
    return np.sin(2 * math.pi * np.cumsum(pitch) / RATE)


def fade(wave, length, attack=0.003):
    """Start fast and die away; `length` is the time to drop to about a third."""
    t = np.arange(len(wave)) / RATE
    return wave * np.minimum(1, t / attack) * np.exp(-t / length) * np.minimum(1, (t[-1] - t) / 0.01)


def ring(seconds, pitches, length):
    """Struck metal: several unrelated pitches, the high ones dying first."""
    return sum(fade(tone(seconds, p), length * pitches[0] / p) for p in pitches) / len(pitches)


def join(*waves):
    return np.concatenate(waves)


# ------------------------------------------------------------ the sounds

def gun_shot(rng, pitch):
    """A heavy, distorted slam: a hard crack, a growl of clashing low notes, and a dark tail."""
    n = 0.5
    growl = (0.6 * fade(tone(n, pitch), 0.09) + 0.6 * fade(tone(n, pitch * 1.414), 0.07) + 0.7 * fade(tone(n, pitch * 2.9), 0.05)
             + 1.6 * fade(hiss(rng, n, 150, 1100, 0.5), 0.05))
    crack = fade(hiss(rng, n, 1200, 6500), 0.008, 0.001)
    tail = fade(hiss(rng, n, 100, 450, 0.6), 0.16, 0.02)
    return 0.5 * np.tanh(5 * growl) * np.exp(-clock(n) / 0.12) + 0.35 * crack + 0.2 * tail


def make_effects(rng):
    n = lambda *a: hiss(rng, *a)
    return {
        "gun": gun_shot(rng, 92), "gun 2": gun_shot(rng, 98), "gun 3": gun_shot(rng, 87),
        "rail": 0.7 * np.tanh(2.5 * (fade(tone(1.8, 130, 30), 0.4) + 0.7 * fade(n(1.8, 40, 900), 0.25))) + 0.4 * fade(n(1.8, 1500, 9000), 0.02)
                + 0.15 * ring(1.8, (410, 977, 1530), 0.4),
        "harpoon": 0.5 * fade(n(0.7, 300, 5000), 0.05) + 0.35 * ring(0.7, (240, 610, 1370), 0.15),
        "plasma": 0.45 * np.tanh(2 * fade(tone(0.8, 520, 70), 0.25, 0.01)) + 0.4 * fade(n(0.8, 200, 2600), 0.18, 0.02),
        "shotgun": 0.8 * np.tanh(3 * (fade(n(0.9, 60, 1800), 0.09) + 0.7 * fade(tone(0.9, 85, 40), 0.1))) + 0.4 * fade(n(0.9, 1500, 8000), 0.02) + 0.12 * fade(n(0.9, 100, 700), 0.3),
        "reload": 0.35 * join(0 * clock(0.5), fade(n(0.08, 700, 5000), 0.015), 0 * clock(0.35), fade(n(0.08, 500, 4000), 0.02), fade(n(0.1, 900, 6000), 0.02)),
        "phaser": 0.3 * fade(np.tanh(2 * tone(0.35, 1500, 260)), 0.12, 0.005),
        "coins": 0.3 * join(*[ring(0.09, (p, 1.5 * p, 2.7 * p), 0.05) for p in (1900, 2300, 2050, 2600)], ring(0.5, (2500, 3750, 6100), 0.15)),
        "sizzle": 0.4 * fade(n(0.35, 1500, 8000), 0.12, 0.01) + 0.3 * fade(tone(0.35, 300, 90), 0.1),
        "empty": 0.3 * fade(n(0.05, 1500, 6000), 0.008),
        "hit": 0.4 * fade(n(0.2, 500, 4000), 0.03) + 0.4 * ring(0.2, (520, 1130, 1870), 0.06),
        "crunch": 0.6 * fade(n(0.6, 100, 2500), 0.12) + 0.3 * ring(0.6, (180, 410, 770), 0.18),
        "snap": 0.6 * fade(n(0.35, 700, 7000), 0.02) + 0.5 * ring(0.35, (330, 890, 1490), 0.12),
        "clank": 0.6 * ring(0.5, (150, 365, 590, 1010), 0.2) + 0.3 * fade(n(0.5, 80, 900), 0.05),
        "thud": 0.7 * fade(tone(0.4, 90, 45), 0.12) + 0.3 * fade(n(0.4, 60, 500), 0.08),
        "rock-small": 0.6 * fade(n(0.4, 250, 3000), 0.08),
        "rock-big": 0.7 * fade(n(1.0, 60, 1400), 0.25) + 0.25 * fade(tone(1.0, 80, 40), 0.3),
        "boom": 0.75 * fade(n(1.6, 40, 1100), 0.4) + 0.3 * fade(tone(1.6, 95, 32), 0.45),
        "warp-warm": 0.4 * fade(tone(1.2, 40, 200), 1.2, 0.6) + 0.2 * fade(n(1.2, 60, 1200), 1.0, 0.7),
        "warp-go": 0.6 * fade(tone(1.8, 45, 420), 0.9, 0.02) + 0.45 * fade(n(1.8, 60, 3500), 0.5),
        "warp-end": 0.5 * fade(tone(1.2, 380, 40), 0.5, 0.01) + 0.4 * fade(n(1.2, 40, 900), 0.35),
        "throw": 0.5 * fade(tone(0.7, 90, 420), 0.25, 0.03) + 0.3 * fade(n(0.7, 400, 4000), 0.12, 0.02),
        "whale": 0.55 * fade((tone(5, 62, 33) + 0.8 * tone(5, 65.5, 34.5) + 0.5 * tone(5, 124, 71) + 0.35 * tone(5, 187, 96))
                             * (0.6 + 0.4 * tone(5, 9, 4)), 1.6, 0.7) + 0.25 * fade(n(5, 40, 260), 1.4, 0.9),
        "fin": 0.6 * fade(n(1.6, 25, 220), 0.5, 0.4),
        "hiss": 0.3 * fade(n(0.5, 2500, 9000), 0.2, 0.03),
        "gnaw": 0.35 * join(*[fade(n(0.05, 900, 5000), 0.02) for _ in range(3)]),
        "squash": 0.5 * fade(n(0.4, 120, 1400), 0.1, 0.01) + 0.3 * fade(tone(0.4, 240, 60), 0.12),
        "swallow": 0.6 * fade(tone(1.2, 150, 28), 0.6, 0.15),
        "separate": 0.5 * fade(n(0.5, 200, 3500), 0.1) + 0.5 * fade(tone(0.5, 160, 60), 0.08),
        "missile": 0.6 * fade(n(0.9, 250, 4500), 0.3, 0.05),
        "lock": 0.25 * fade(tone(0.07, 1200), 0.03),
        "locked": 0.3 * join(*[fade(tone(0.08, 1700), 0.06)] * 3),
        "ping": 0.45 * fade(tone(1.1, 1050, 980), 0.3),
        "choir": 0.16 * sum(fade(tone(3.5, p * d), 1.8, 0.5) for p in (220, 277.2, 329.6, 440, 659.3) for d in (0.997, 1.004)),
        "thunder": 0.7 * fade(n(2.6, 900, 9000), 0.05) + 0.7 * fade(n(2.6, 30, 700), 0.7) + 0.35 * fade(tone(2.6, 70, 28), 0.8),
        "voice": 0.13 * sum(fade(tone(2.6, p * d), 1.1, 0.25) for p in (55, 82.4, 110, 165, 220) for d in (0.995, 1.006)),
        "contact": 0.35 * join(fade(tone(0.1, 760), 0.05), fade(tone(0.2, 600), 0.08)),
        "hole-go": 0.55 * fade(tone(1.4, 70, 900), 0.8, 0.02) + 0.4 * fade(n(1.4, 100, 2500), 0.4),
        "hole-out": 0.55 * fade(tone(1.0, 700, 45), 0.4, 0.01) + 0.4 * fade(n(1.0, 60, 1500), 0.25),
        "moo": 0.4 * fade(np.tanh(2.5 * (tone(1.1, 150, 118) + 0.5 * tone(1.1, 300, 236) + 0.35 * tone(1.1, 450, 354))), 0.7, 0.12),
        "help": 0.25 * fade(tone(0.5, 520, 900) + 0.4 * tone(0.5, 1040, 1800), 0.25, 0.04),
        "beamed-up": 0.3 * join(*[fade(tone(0.08, p), 0.06) for p in (520, 700, 940, 1260)]),
        "deny": 0.35 * join(fade(tone(0.1, 230), 0.08), fade(tone(0.18, 170), 0.1)),
        "beam": 0.3 * np.tanh(2 * fade(tone(1.2, 900, 120) + 0.7 * tone(1.2, 61), 0.5, 0.02)) + 0.3 * fade(n(1.2, 400, 6000), 0.45, 0.02),
        "alarm": 0.4 * np.tanh(2 * join(fade(tone(0.55, 420, 840), 2.0, 0.03), fade(tone(0.55, 420, 840), 2.0, 0.03))),
        "zap": 0.35 * np.tanh(2 * fade(tone(1.3, 180, 1500) * (0.6 + 0.4 * tone(1.3, 38)), 0.8, 0.03)) + 0.15 * fade(n(1.3, 1500, 8000), 0.5, 0.02),
        "ayy": 0.3 * join(fade(np.tanh(2 * (tone(0.75, 150, 215) + 0.6 * tone(0.75, 600, 430) + 0.35 * tone(0.75, 1800, 2400))), 0.8, 0.06),
                          fade(np.tanh(2 * (tone(0.28, 200, 180) + 0.5 * tone(0.28, 400, 720))), 0.3, 0.03),
                          fade(np.tanh(2 * (tone(0.6, 185, 105) + 0.6 * tone(0.6, 740, 420) + 0.3 * tone(0.6, 1110, 900))), 0.4, 0.03)),
        "machine": 0.3 * join(*[fade(np.tanh(3 * tone(0.16, p) * (0.6 + 0.4 * tone(0.16, 55))), 0.14, 0.01) for p in (95, 120, 95, 80, 130, 95, 110, 70, 70, 120, 90, 60)]),
        "incoming": 0.35 * join(*[fade(tone(0.09, 880), 0.08), fade(tone(0.09, 622), 0.08)] * 3),
        "goal": 0.3 * join(fade(tone(0.15, 440), 0.12), fade(tone(0.35, 660), 0.2)),
        "success": 0.3 * join(*[fade(tone(0.16, p), 0.14) for p in (392, 494, 587)], fade(tone(0.9, 784), 0.4)),
        "field-on": 0.4 * fade(tone(0.5, 110, 330), 0.3, 0.05),
        "field-off": 0.4 * fade(tone(0.5, 330, 90), 0.2, 0.02),
        "click": 0.2 * fade(tone(0.04, 900), 0.012),
        "place": 0.35 * ring(0.15, (280, 700), 0.05),
        "remove": 0.3 * fade(tone(0.12, 420, 210), 0.05),
        "launch": 0.35 * fade(tone(0.7, 180, 540), 0.4, 0.05),
    }


def make_loops(rng):
    n = lambda *a: hiss(rng, *a)
    t = clock(4)                   # whole-number pitches fit a 4 second loop exactly
    sine = lambda pitch: np.sin(2 * math.pi * pitch * t)
    slow = lambda times: np.sin(2 * math.pi * times * t / 4)
    return {
        "engine": 0.8 * n(4, 50, 700, 0.8),
        "jets": 0.45 * n(4, 900, 6000),
        "ion": 0.14 * (sine(220) + 0.6 * sine(331) + 0.3 * sine(662)) * (0.85 + 0.15 * slow(26)),
        "laser": 0.13 * (sine(440) + 0.7 * sine(443) + 0.4 * sine(1320)) + 0.08 * n(4, 2000, 7000),
        "arming": 0.16 * (sine(180) + 0.8 * sine(181.5) + 0.5 * sine(540)) + 0.05 * n(4, 2500, 6000),
        "warp": 0.22 * (sine(61.75) + 0.7 * sine(123.25) + 0.35 * sine(247)) * (0.8 + 0.2 * slow(40)) + 0.18 * n(4, 60, 1200),
        "tractor": 0.16 * (sine(74) + 0.6 * sine(111) + 0.35 * sine(222.5)) * (0.7 + 0.3 * sine(3)) + 0.05 * n(4, 300, 1200),
        "saucer": 0.14 * np.sin(2 * math.pi * 520 * t + 14 * slow(26)) + 0.08 * np.sin(2 * math.pi * 260 * t + 9 * slow(26)),
        "winch": 0.3 * n(4, 250, 2200) * (slow(56) > 0.2) + 0.1 * (sine(92) + 0.6 * sine(184)),
        "motor": 0.3 * n(4, 60, 500) * (0.6 + 0.4 * slow(48)) + 0.12 * (sine(74) + 0.6 * sine(148)),
        "field": 0.2 * (sine(98) + 0.6 * sine(147) + 0.3 * sine(294)) * (0.7 + 0.3 * slow(6)),
        "wind": 0.7 * n(4, 150, 1100, 0.6),
        "strain": 0.4 * n(4, 120, 420) * (0.55 + 0.45 * slow(5) * slow(3)),
        "hole": 0.8 * n(4, 30, 150, 0.8),
        "dread": 0.22 * (sine(55) + 0.8 * sine(58.25) + 0.5 * sine(116.5) + 0.35 * sine(155.5)) * (0.75 + 0.25 * slow(3)),
        "space": make_ambience(rng),
    }


def make_ambience(rng, seconds=40):
    """Quiet background: a low chord whose notes swell at different times, over a far-off wind."""
    t = clock(seconds)
    sides = []
    for _ in range(2):             # left and right drift apart slowly
        wave = 0.22 * hiss(rng, seconds, 60, 420, 1.0)
        for pitch, size in ((55, 0.16), (82.5, 0.12), (110, 0.10), (165, 0.06), (220, 0.035), (330, 0.02)):
            swell = 0.5 + 0.5 * np.sin(2 * math.pi * (rng.integers(1, 4) * t / seconds + rng.random()))
            wave += size * swell * np.sin(2 * math.pi * pitch * t)
        sides.append(wave)
    return np.stack(sides, -1)


# ------------------------------------------------------------ playing them

class Sound:
    def __init__(self):
        self.volume, self.muted = 0.7, False
        self.mix = dict.fromkeys(MIX, 1.0)
        self.options = False                   # whether the sound options are open, see soundmenu.py
        self.levels, self.last, self.time = {}, {}, 0.0
        self.effects, self.loops = {}, {}
        self.music = Music()
        self.recall()
        try:
            if pygame.mixer.get_init() != (RATE, -16, 2):
                pygame.mixer.quit()
                pygame.mixer.init(RATE, -16, 2, BUFFER, allowedchanges=0)
        except pygame.error:       # no sound card: the game simply runs silent
            return
        rng = np.random.default_rng(7)
        loops = make_loops(rng)
        pygame.mixer.set_num_channels(32)
        pygame.mixer.set_reserved(len(loops))
        self.effects = {name: self.load(wave) for name, wave in make_effects(rng).items()}
        for i, (name, wave) in enumerate(loops.items()):
            channel = pygame.mixer.Channel(i)
            channel.play(self.load(wave), loops=-1)
            channel.set_volume(0)
            self.loops[name], self.levels[name] = channel, 0.0

    @staticmethod
    def load(wave):
        if wave.ndim == 1:
            wave = np.stack([wave, wave], -1)
        return pygame.sndarray.make_sound((np.clip(wave, -1, 1) * 32767).astype(np.int16))

    @property
    def master(self):
        return 0.0 if self.muted else self.volume

    # ---------------------------------------- volume, kept between games

    def recall(self):
        try:
            volume, muted, *mix = (parts.SAVE_DIR / VOLUME_FILE).read_text().split()      # older files have no mix
            self.volume, self.muted = max(0.0, min(1.0, float(volume))), muted == "muted"
            self.mix.update({name: max(0.0, min(1.0, float(level))) for name, level in zip(MIX, mix)})
        except (OSError, ValueError):
            pass

    def change(self, key):
        """F3 and F4 turn everything down and up. Returns whether the key was one of these."""
        if key not in (pygame.K_F3, pygame.K_F4):
            return False
        self.set("volume", self.volume + (STEP if key == pygame.K_F4 else -STEP))
        self.remember()
        return True

    def set(self, name, level):
        """Set the volume of everything ("volume") or of one kind of sound."""
        level = round(max(0.0, min(1.0, level)), 2)
        self.muted = False
        if name == "volume":
            self.volume = level
        else:
            self.mix[name] = level

    def level_of(self, name):
        return self.volume if name == "volume" else self.mix[name]

    def set_options(self, on):
        self.options = on

    def mute(self):
        self.muted = not self.muted
        self.remember()

    def remember(self):
        parts.SAVE_DIR.mkdir(exist_ok=True)
        mix = " ".join(str(self.mix[name]) for name in MIX)
        (parts.SAVE_DIR / VOLUME_FILE).write_text(f"{self.volume} {'muted' if self.muted else 'on'} {mix}")

    # ---------------------------------------- effects and loops

    def play(self, name, loud=1.0, side=0.0):
        """Play an effect once. `side` runs from -1 (left) to 1 (right)."""
        loud *= self.master * self.mix["effects"]
        if name not in self.effects or loud < 0.02 or self.time - self.last.get(name, -1) < REPEAT_GAP:
            return
        channel = pygame.mixer.find_channel()
        if channel:
            self.last[name] = self.time
            channel.play(self.effects[random.choice(VARIANTS.get(name, [name]))])
            channel.set_volume(loud * min(1, 1 - side), loud * min(1, 1 + side))

    def play_from(self, ear, notes):
        """Play what the world noted down, as heard at `ear`. The loudest of each kind goes first."""
        heard = [(loud * nearness(ear, pos), name, pos) for name, pos, loud in notes]
        for loud, name, pos in sorted(heard, key=lambda h: -h[0]):
            self.play(name, loud, 0.7 * max(-1.0, min(1.0, (pos[0] - ear[0]) / HEARING)))

    def update(self, dt, targets, theme=None):
        """Move every loop towards its wanted volume (0 if not listed), and the music towards this theme."""
        self.time += dt
        kind = "levels" if (self.music.playing or theme) in CALM else "music"
        self.music.update(dt, theme, self.master * self.mix[kind])
        if self.music.playing:                 # make room for it
            targets = {**targets, **{name: 0.4 * targets.get(name, 0.0) for name in ("space", "dread")}}
        for name, channel in self.loops.items():
            level = self.levels[name]
            level += (min(1.0, targets.get(name, 0.0)) - level) * min(1.0, FADE * dt)
            self.levels[name] = level
            channel.set_volume(level * self.master * self.mix["ambience" if name in AMBIENCE else "effects"])


def nearness(ear, pos):
    return 1 / (1 + (math.hypot(pos[0] - ear[0], pos[1] - ear[1]) / HEARING) ** 2)


JETS = {"thruster": "engine", "side": "jets", "ion": "ion"}


def flight_loops(world, ear):
    """How loud each steady sound should be for what is happening in the world."""
    total = dict.fromkeys(("engine", "jets", "ion", "laser", "field"), 0.0)
    for craft in world.crafts:
        near = nearness(ear, craft.pos)
        for p in craft.parts:
            if p.firing and p.kind in JETS:
                total[JETS[p.kind]] += near * p.firing
        if craft.field_hits is not None:
            total["field"] += near * (1 + min(3, len(craft.field_hits)))
    for m in world.missiles:
        total["jets"] += 1.5 * nearness(ear, m.pos) * m.burning
    for points, _ in world.beams:
        total["laser"] += nearness(ear, points[0])
    loops = {name: x / (1 + x) for name, x in total.items()}      # many at once never get deafening
    loops["space"] = 0.6
    if world.doom and not world.doom.over:
        return {"dread": 0.9, "wind": 0.7}
    if world.player and len(world.player.stress):
        loops["strain"] = max(0.0, min(1.0, 2 * float(world.player.stress.max()) - 1))
    if world.player:
        loops["arming"] = max((p.armed for p in world.player.parts), default=0.0)
    if any(h.holding and h.part.on for h in world.hooks):
        loops["winch"] = 0.7
    ufos = [nearness(ear, c.pos) for c in world.crafts if c.command and c.command.saucer]
    if ufos:
        loops["saucer"] = 0.7 * max(ufos)
    if world.player and world.player.rolling:
        loops["motor"] = min(0.6, math.hypot(*world.player.vel) / 45 + 0.25 * bool(world.player.drive))
    if world.tractor:
        loops["tractor"] = 0.5 + 0.4 * world.tractor.effort
    if world.warp:
        loops["warp"] = world.warp.strength()
    boss = world.boss and world.boss.craft(world)
    if world.whale and not world.whale.dead:
        near = min(math.hypot(*(ear - b.pos)) - b.radius for b in world.whale.body)
        loops["dread"] = 1 / (1 + (max(0.0, near) / 200) ** 2)
    if world.kraken:
        near = min((math.hypot(*(ear - j.pos)) - j.radius for a in world.kraken.arms if a.alive for j in a.joints), default=math.inf)
        beast = world.kraken
        if beast.phase in ("swell", "throw", "beams"):
            near = math.hypot(*(ear - beast.hole.pos)) - beast.hole.radius
        loops["dread"] = 1 / (1 + (max(0.0, near) / (130 if beast.phase == "arms" else 500)) ** 2)
    beasts = [b.head for b in world.bugs if b.out and not b.dead] + [q.body[2].pos for q in (world.queen,) if q and not q.dead]
    if beasts:
        loops["dread"] = 0.7 / (1 + (min(math.hypot(*(ear - b)) for b in beasts) / 300) ** 2)
    if world.player and world.player.wind > 60:
        loops["wind"] = min(0.9, world.player.wind / 2500 + 0.1)
    if boss:
        loops["dread"] = 1 / (1 + (math.hypot(*(ear - boss.pos)) / 250) ** 2)
    body = world.nearest_body(ear)
    if body.hole:
        loops["hole"] = min(1.0, 3 * body.radius / max(math.hypot(*(ear - body.pos)), 1.0))
    return loops

