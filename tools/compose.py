"""Makes the music of the levels and of most bosses in music/: python tools/compose.py [track ...]

The game does not need this, only whoever wants to change the tunes. Every track is written out below as notes, played
by FluidSynth with the free FluidR3 sound bank plus a few sounds worked out here, and mixed so that its end runs into
its start. Each track shares its key, chords and main tune ("the call": root, fifth, ninth, octave, fifth) with the
boss music of its level.

Needs ffmpeg, fluidsynth and fluid-soundfont-gm from the system, and numpy, scipy and mido from pip.
"""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mido
import numpy as np
from scipy import fft

OUT = Path(__file__).resolve().parent.parent / "music"
BANK = "/usr/share/sounds/sf2/FluidR3_GM.sf2"
RATE = 44100
LOUDNESS, BOSS = -19.0, -15.6      # LUFS, for the levels and for the bosses
STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
KICK, STICK, SNARE, HAT, OPEN, TOM, LOWTOM, RIDE, TAMB, SHAKER = 36, 37, 38, 42, 46, 45, 41, 51, 54, 70


def pitch(name):
    letter, mark, octave = re.fullmatch(r"([A-G])([#b]?)(-?\d)", name).groups()
    return STEPS[letter] + {"#": 1, "b": -1, "": 0}[mark] + 12 * (int(octave) + 1)


def hertz(note):
    return 440.0 * 2 ** ((note - 69) / 12)


# ------------------------------------------------------------ sound, always treated as a circle so that it loops

def shape(wave, curve):
    """Multiply the spectrum by a function of the frequency."""
    f = fft.rfftfreq(wave.shape[-1], 1 / RATE)
    return fft.irfft(fft.rfft(wave) * curve(np.maximum(f, 1e-3)), wave.shape[-1])


def band(low, high):
    return lambda f: 1 / np.sqrt(1 + (low / f) ** 4) / np.sqrt(1 + (f / high) ** 4)


def heard(f):
    """Roughly the weighting that loudness is measured with."""
    return 1 / np.sqrt(1 + (60 / f) ** 4) * (1 + 0.58 * (f / 1500) ** 2 / (1 + (f / 1500) ** 2))


def loudness(wave):
    """In dB, of the parts that are not nearly silent."""
    w = shape(wave, heard)
    n = w.shape[-1] // 17640
    power = (w[:, :n * 17640] ** 2).reshape(2, n, -1).mean(-1).sum(0)
    return 10 * np.log10(power[power > power.max() * 0.02].mean() + 1e-12) - 0.7


def room(seconds, dark, seed):
    """The echo of a large space, as an impulse response in stereo."""
    rng = np.random.default_rng(seed)
    n = int(1.4 * seconds * RATE)
    t = np.arange(n) / RATE
    wave = rng.standard_normal((2, n)) * 10 ** (-3 * t / seconds) * np.minimum(1, t / 0.03)
    wave = shape(np.pad(wave, ((0, 0), (0, RATE))), band(180, dark))[:, :n]
    wave = np.pad(wave, ((0, 0), (int(0.02 * RATE), 0)))
    return wave / np.sqrt((wave ** 2).sum(-1, keepdims=True))


class Track:
    def __init__(self, name, bpm, bars, swing=0.0, echo=3.0, dark=4500, seed=1, loud=LOUDNESS):
        self.name, self.beats = name, bars * 4
        self.n = fft.next_fast_len(round(self.beats * 60 / bpm * RATE), True)      # a hair longer, and much faster to work with
        self.beat = self.n / RATE / self.beats
        self.loud = loud
        self.swing, self.room = swing, (echo, dark)
        self.rng = np.random.default_rng(seed)
        self.voices, self.waves, self.nest, self.made = {}, [], {}, {}

    # ---------------------------------------- writing notes down

    def voice(self, name, program, level, pan=0.0, wet=0.25, delay=0.0, low=30, high=16000, drums=False, swell=False, wobble=0.0):
        """An instrument from the bank. `level` is how loud it is in the mix, in dB."""
        self.voices[name] = dict(program=program, level=level, pan=pan, wet=wet, delay=delay, low=low, high=high,
                                 drums=drums, swell=swell, wobble=wobble, notes=[])

    def note(self, name, beat, key, length, force=80):
        key = pitch(key) if isinstance(key, str) else key
        half = beat % 1
        if self.swing and abs(half - 0.5) < 0.01:              # late off-beats
            beat += self.swing
        self.voices[name]["notes"].append((beat % self.beats, key, length, force))

    def line(self, name, bar, text, force=80, up=0):
        """A tune, such as "D4:1 A4:1 r:2": pitches and their lengths in beats. r is a rest."""
        beat = bar * 4
        for word in text.replace("|", " ").split():
            key, length = word.split(":")
            if key != "r":
                self.note(name, beat, pitch(key) + up, float(length) * 0.97, force)
            beat += float(length)
        return beat / 4

    def beatbox(self, name, bars, hits):
        """Drums. `hits` maps a drum to a pattern for one bar in sixteenths: x loud, o middling, . soft."""
        for bar in bars:
            for drum, pattern in hits.items():
                for i, c in enumerate(pattern):
                    if c in "xo.":
                        self.note(name, bar * 4 + i * 4 / len(pattern), drum, 0.4, {"x": 88, "o": 62, ".": 38}[c])

    # ---------------------------------------- playing them

    def play(self, voice):
        """An instrument's notes as sound, with what rings on past the end added to the start."""
        events = []
        for beat, key, length, force in voice["notes"]:
            start = max(0.0, beat * self.beat + self.rng.normal(0, 0.006))
            end = start + length * self.beat
            events += [(start, 1, key, int(np.clip(force + self.rng.normal(0, 4), 8, 127))), (end, 0, key, 0)]
            if voice["swell"]:                                  # breathe on every note
                steps = max(2, int((end - start) / 0.08))
                for i in range(steps):
                    x = i / (steps - 1)
                    events.append((start + x * (end - start), 0.5, 11, int(70 + 50 * np.sin(np.pi * min(1, 0.15 + x) ** 0.8))))
                    events.append((start + x * (end - start), 0.5, 1, int(voice["swell"] * min(1.0, max(0.0, x * (end - start) - 0.3)))))
        events.sort(key=lambda e: e[:2])
        song, part = mido.MidiFile(ticks_per_beat=960), mido.MidiTrack()
        song.tracks.append(part)
        channel, now = 9 if voice["drums"] else 0, 0
        part.append(mido.Message("program_change", channel=channel, program=voice["program"]))
        for seconds, kind, a, b in events:                      # at 120 beats a minute, so 1920 ticks a second
            tick = round(seconds * 1920)
            gap, now = tick - now, tick
            if kind == 0.5:
                part.append(mido.Message("control_change", channel=channel, control=a, value=min(127, max(0, b)), time=gap))
            else:
                part.append(mido.Message("note_on", channel=channel, note=a, velocity=b if kind else 0, time=gap))
        with tempfile.TemporaryDirectory() as folder:
            song.save(f"{folder}/a.mid")
            subprocess.run(["fluidsynth", "-ni", "-R", "0", "-C", "0", "-g", "0.5", "-r", str(RATE), "-T", "raw", "-O", "float",
                            "-F", f"{folder}/a.raw", BANK, f"{folder}/a.mid"], check=True, capture_output=True)
            wave = np.fromfile(f"{folder}/a.raw", np.float32).reshape(-1, 2).T.astype(float)
        return self.wrap(wave)

    def wrap(self, wave):
        out = np.zeros((2, self.n))
        for i in range(0, wave.shape[1], self.n):
            piece = wave[:, i:i + self.n]
            out[:, :piece.shape[1]] += piece
        return out

    def add(self, wave, level, pan=0.0, wet=0.25, delay=0.0, low=30, high=16000, wobble=0.0, duck=0.0):
        """Put a sound in the mix."""
        wave = shape(wave, band(low, high))
        wave *= 10 ** ((level - loudness(wave)) / 20)
        if wobble:                                              # an amplifier's tremolo, a whole number of times per loop
            turns = round(self.n / RATE * wobble)
            wave *= 1 + 0.35 * np.sin(2 * np.pi * turns * np.arange(self.n) / self.n)
        if duck:                                                # step back for the kick on every beat
            since = np.arange(self.n) * self.beats / self.n % 1
            wave *= 1 - duck * np.minimum(1, since / 0.02) * (1 - since) ** 2.5
        angle = (pan + 1) * np.pi / 4
        wave = wave * np.array([[np.cos(angle)], [np.sin(angle)]]) * np.sqrt(2)
        self.waves.append((wave, wet, delay))

    # ---------------------------------------- sounds that are worked out here

    def pad(self, chords, level, bright=6, attack=1.2, drift=0.004, **mix):
        """Soft, wide chords: a list of (beat, length in beats, pitches)."""
        out = np.zeros((2, self.n))
        turn = np.arange(2049) / 2048
        table = sum(np.sin(2 * np.pi * k * turn + k * k) * np.exp(-k / bright) / k for k in range(1, 24))
        for beat, length, keys in chords:
            n = int((length * self.beat + attack * 1.5) * RATE)
            t = np.arange(n) / RATE
            loud = np.minimum(1, t / attack) * np.minimum(1, (t[-1] - t) / (attack * 1.5))
            loud = np.sin(np.pi / 2 * loud) ** 2
            for key in keys.split():
                for voice in range(4):
                    f = hertz(pitch(key)) * (1 + drift * (voice - 1.5) / 1.5)
                    sound = loud * np.interp((f * t + self.rng.random()) % 1, turn, table)
                    side = np.array([[0.9], [0.3]]) if voice % 2 else np.array([[0.3], [0.9]])
                    start = int(beat * self.beat * RATE)
                    fits = min(n, self.n - start)
                    out[:, start:start + fits] += sound[:fits] * side
                    out[:, :n - fits] += sound[fits:] * side
        self.add(out, level, **mix)

    def ondes(self, bar, text, level, up=0, glide=0.07, depth=0.4, tone=(1, 0.32, 0.2, 0.09, 0.05, 0.02), strings=0.35, **mix):
        """An ondes Martenot: one voice that glides between notes, swells on each and starts to tremble as it is held. "E4>B4:2"
        slides all the way. `strings` is how much its second loudspeaker, strung like a lyre, rings along."""
        n, t = self.n, np.arange(self.n) / RATE
        want, loud, shake = np.full(n, np.nan), np.zeros(n), np.zeros(n)
        beat = bar * 4
        for word in text.replace("|", " ").split():
            key, length = word.split(":")
            a, b = round(beat * self.beat * RATE), min(n, round((beat + float(length)) * self.beat * RATE))
            if key != "r":
                ends = [pitch(k) + up for k in key.split(">")]
                first, last = ends[0], ends[-1]
                x, held = np.linspace(0, 1, b - a), np.arange(b - a) / RATE
                want[a:b] = first + (last - first) * (x - np.sin(2 * np.pi * x) / (2 * np.pi))
                loud[a:b] = 0.45 + 0.55 * np.sin(np.pi * np.minimum(1, 0.12 + 0.88 * x) ** 0.75)
                shake[a:b] = np.clip((held - 0.25) / 0.7, 0, 1)
            beat += float(length)
        good = np.flatnonzero(~np.isnan(want))
        want = want[good[np.clip(np.searchsorted(good, np.arange(n)), 0, len(good) - 1)]]      # in a rest the hand moves on to the next note
        def smooth(x, seconds):
            return shape(x, lambda f: np.exp(-(f * seconds * 2) ** 2))
        bend = depth * smooth(shake, 0.1) * np.sin(2 * np.pi * (5.6 * t + 0.25 * np.sin(2 * np.pi * 0.31 * t)))
        phase = 2 * np.pi * np.cumsum(hertz(smooth(want, glide) + bend)) / RATE
        wave = np.clip(smooth(loud, 0.06), 0, 1) * sum(a * np.sin(k * phase) for k, a in enumerate(tone, 1))
        ring = np.zeros(n)
        m = 4 * RATE
        for key in range(52, 77):
            ring[:m] += np.sin(2 * np.pi * hertz(key) * t[:m] + key * key) * np.exp(-t[:m] / 1.1) * np.minimum(1, t[:m] / 0.01)
        echo = fft.irfft(fft.rfft(wave) * fft.rfft(ring), n)
        wave = np.stack([wave, wave]) / wave.std() + strings * np.stack([echo, np.roll(echo, 700)]) / echo.std()
        self.add(wave, level, **mix)

    # ---------------------------------------- insects

    def put(self, name, beat, sound, pan=0.0):
        """Collect short sounds under a name. `settle` puts them in the mix."""
        out = self.nest.setdefault(name, np.zeros((2, self.n)))
        sound = sound * np.stack([np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)]).reshape(2, -1)
        start = round(beat % self.beats * self.beat * RATE)
        fits = min(sound.shape[1], self.n - start)
        out[:, start:start + fits] += sound[:, :fits]
        out[:, :sound.shape[1] - fits] += sound[:, fits:]

    def settle(self, name, level, pan=0.0, **mix):
        self.add(self.nest.pop(name), level, pan, **mix)

    def ticks(self, seconds):
        n = int(seconds * RATE)
        return np.arange(n) / RATE, np.linspace(0, 1, n)

    def click(self, name, beat, size=1.0, force=1.0, pan=0.0):
        """A mandible snapping shut. Large ones sound lower."""
        t, _ = self.ticks(0.05)
        f = 2100 / size * self.rng.uniform(0.94, 1.06)
        sound = np.sin(2 * np.pi * f * t) * np.exp(-t / (0.004 * size)) + 0.6 * np.sin(2 * np.pi * 2.63 * f * t) * np.exp(-t / (0.002 * size))
        self.put(name, beat, force * (sound + 0.5 * self.rng.standard_normal(len(t)) * np.exp(-t / 0.0015)), pan)

    def scuttle(self, name, beat, length, count, size=1.0, pan=0.0, force=1.0):
        """Many small legs, passing from one side to the other."""
        for i in range(count):
            x = i / count
            self.click(name, beat + length * (x + 0.25 * self.rng.random() / count), size * self.rng.uniform(0.7, 1.2),
                       force * (0.3 + 0.7 * np.sin(np.pi * x)) * self.rng.uniform(0.6, 1), pan * (2 * x - 1))

    def chirr(self, name, beat, length, f=4200, teeth=62, force=1.0, pan=0.0):
        """A wing drawn over a comb."""
        t, x = self.ticks(length * self.beat)
        comb = np.maximum(0, np.sin(2 * np.pi * teeth * t * (1 + 0.12 * x))) ** 3
        sound = np.sin(2 * np.pi * f * t + 2.2 * np.sin(2 * np.pi * f * 0.37 * t)) + 0.5 * np.sin(2 * np.pi * 1.52 * f * t)
        self.put(name, beat, force * sound * comb * np.sin(np.pi * x ** 0.6) ** 0.7, pan)

    def wings(self, name, beat, length, key="G3", turn=2.0, force=1.0, pan=0.9):
        """Something flies past. `turn` is how far its pitch drops, in semitones."""
        t, x = self.ticks(length * self.beat)
        note = pitch(key) - turn * np.tanh(6 * (x - 0.5)) / 2 + 0.35 * np.sin(2 * np.pi * 7.3 * t) + 0.2 * np.sin(2 * np.pi * 11.9 * t)
        phase = np.cumsum(hertz(note)) / RATE
        sound = sum(np.sin(2 * np.pi * k * phase + k * k) * a for k, a in ((1, 0.5), (2, 1), (3, 0.8), (4, 0.9), (5, 0.5), (7, 0.4), (9, 0.3), (12, 0.2)))
        side = pan * np.tanh(5 * (x - 0.5))
        near = np.sin(np.pi * x) ** 2
        self.put(name, beat, force * sound * near, side)

    def buzz(self, name, beat, length, keys, flutter=27.0, force=1.0):
        """A swarm holding a note: many wings, never quite together."""
        t, x = self.ticks(length * self.beat)
        edge = np.minimum(1, t / 0.02) * np.minimum(1, (t[-1] - t) / 0.05)
        for key in keys.split():
            for side in (-0.8, -0.3, 0.3, 0.8):
                f = hertz(pitch(key) + self.rng.normal(0, 0.12))
                phase = f * t + self.rng.random() + 0.12 * np.sin(2 * np.pi * self.rng.uniform(4, 9) * t)
                beatwing = 0.55 + 0.45 * np.sin(2 * np.pi * flutter * self.rng.uniform(0.94, 1.06) * t + side)
                self.put(name, beat, force * edge * beatwing * (2 * (phase % 1) - 1), side)

    def screech(self, name, beat, length, high="D6", low="G4", force=1.0, pan=0.0):
        t, x = self.ticks(length * self.beat)
        note = pitch(low) + (pitch(high) - pitch(low)) * np.sin(np.pi * x ** 0.45) + 0.7 * np.sin(2 * np.pi * 31 * t)
        phase = 2 * np.pi * np.cumsum(hertz(note)) / RATE
        sound = np.sin(phase + 1.8 * np.sin(1.41 * phase) + 0.8 * np.sin(2.77 * phase))
        self.put(name, beat, force * sound * np.sin(np.pi * x ** 0.5) * (0.7 + 0.3 * np.sin(2 * np.pi * 47 * t)), pan)

    # ---------------------------------------- machines

    def voltage(self, key, seconds, top, rest, fall, ring=3.0, hollow=False):
        """A note from an analog synthesizer: a buzzing wave through a filter that starts open at `top` and closes to `rest`, in hertz.
        `ring` is how much it whistles at its edge."""
        made = (key, round(seconds, 4), round(top, -1), round(rest, -1), fall, ring, hollow)
        if made not in self.made:
            t, _ = self.ticks(seconds)
            f, edge = hertz(key), rest + (top - rest) * np.exp(-t / fall)
            sound = np.zeros(len(t))
            for k in range(1, int(min(10000, 5 * max(top, rest)) / f) + 1, 2 if hollow else 1):
                r = k * f / edge
                sound += np.sin(2 * np.pi * k * f * t + 0.3 * k) / k / np.sqrt((1 - r * r) ** 2 + (r / ring) ** 2) / np.sqrt(1 + r * r)
            self.made[made] = sound * np.minimum(1, t / 0.003) * np.minimum(1, (t[-1] - t) / 0.012)
        return self.made[made]

    def synth(self, name, beat, keys, length, force=1.0, wide=0.0, **dials):
        for key in keys.split() if isinstance(keys, str) else [keys]:
            key = pitch(key) if isinstance(key, str) else key
            for side in (-1, 1) if wide else (0,):                 # two, slightly apart
                self.put(name, beat, force * self.voltage(key + side * 0.07 * wide, length * self.beat, **dials), side * min(0.9, wide))

    def sing(self, name, bar, text, up=0, force=1.0, **dials):
        """A tune on the synthesizer."""
        beat = bar * 4
        for word in text.replace("|", " ").split():
            key, length = word.split(":")
            if key != "r":
                self.synth(name, beat, pitch(key) + up, float(length) * 0.96, force, **dials)
            beat += float(length)

    def acid(self, name, bar, root, pattern, top, ring=7.0, force=1.0):
        """A bar of sixteenths that squelch. Each is a step above the root, "." is a rest, "!" marks a loud one and "_" one that runs on."""
        for i, step in enumerate(pattern.split()):
            if step != ".":
                loud, long = "!" in step, "_" in step
                self.synth(name, bar * 4 + i / 4, root + int(step.strip("!_")), 0.5 if long else 0.2, force * (1 if loud else 0.65),
                           top=top * (1.7 if loud else 1), rest=top * 0.22, fall=0.11 if loud else 0.06, ring=ring)

    def thump(self, name, beat, force=1.0, low=47, dirt=1.0):
        """A kick drum."""
        t, _ = self.ticks(0.42)
        phase = 2 * np.pi * (low * t + 150 * 0.028 * (1 - np.exp(-t / 0.028)) + 500 * 0.004 * (1 - np.exp(-t / 0.004)))
        self.put(name, beat, force * np.tanh(dirt * 1.6 * np.sin(phase) * np.exp(-t / 0.17)) * np.minimum(1, (t[-1] - t) / 0.02))

    def clank(self, name, beat, size=1.0, force=1.0, pan=0.0, length=0.25):
        """Metal on metal."""
        t, _ = self.ticks(length * 4)
        sound = sum(a * np.sin(2 * np.pi * f / size * t + f) * np.exp(-t / length * (1 + f / 3000))
                    for f, a in ((412, 0.7), (687, 1), (1123, 0.8), (1571, 0.7), (2297, 0.5), (3361, 0.35), (4703, 0.2)))
        self.put(name, beat, force * (sound + 1.5 * self.rng.standard_normal(len(t)) * np.exp(-t / 0.006)), pan)

    def hiss(self, name, beat, length, force=1.0, pan=0.0):
        """Steam, let off all at once."""
        t, x = self.ticks(length * self.beat)
        self.put(name, beat, force * self.rng.standard_normal(len(t)) * np.minimum(1, t / 0.02) * (1 - x) ** 2, pan)

    def servo(self, name, beat, length, start, end, force=1.0, pan=0.0):
        """A motor that runs up or down and stops dead."""
        t, x = self.ticks(length * self.beat)
        note = pitch(start) + (pitch(end) - pitch(start)) * np.clip(1.25 * x, 0, 1) ** 1.5
        phase = 2 * np.pi * np.cumsum(hertz(note)) / RATE
        self.put(name, beat, force * np.sin(phase + 1.5 * np.sin(3.01 * phase)) * np.minimum(1, t / 0.02) * np.minimum(1, (1 - x) * 12), pan)

    VOWELS = {"a": (720, 1150, 2600), "o": (430, 800, 2500), "e": (420, 1900, 2600), "u": (320, 700, 2300)}

    def robots(self, name, beat, keys, length, words="ao", gate="x", force=1.0):
        """People who have become machines: a choir without breath. `gate` cuts each beat's sound into pieces, in sixteenths."""
        t, x = self.ticks(length * self.beat)
        first, last = (np.array(self.VOWELS[w], float)[:, None] for w in (words[0], words[-1]))
        mouth = first + (last - first) * np.clip(x[::64] * 1.4 - 0.2, 0, 1)
        steps = np.array([c != " " for c in gate], float)
        cut = steps[(t / self.beat * 4).astype(int) % len(steps)]
        cut = np.convolve(cut, np.ones(400) / 400, "same") * np.minimum(1, t / 0.03) * np.minimum(1, (t[-1] - t) / 0.06)
        for key in keys.split():
            for side in (-0.6, 0.6):
                f, sound = hertz(pitch(key) + side * 0.09), np.zeros(len(t))
                for k in range(1, int(4200 / f) + 1):
                    gain = sum(a / (1 + ((k * f - m) / w) ** 2) for m, a, w in zip(mouth, (1, 0.6, 0.25), (90, 120, 160)))
                    sound += np.sin(2 * np.pi * k * f * t + k * k) * np.interp(t, t[::64], gain) / k ** 0.3
                self.put(name, beat, force * sound * cut * (0.85 + 0.15 * np.sin(2 * np.pi * 55 * t)), side)

    def falling(self, octaves, level, **mix):
        """Tones that sink for ever without getting lower: each fades in high up and out far below."""
        t = np.arange(self.n) / self.n
        out = np.zeros((2, self.n))
        for i in range(8):
            place = (i / 8 - t * octaves / 8) % 1               # 1 at the top, 0 at the bottom
            f = 36.7 * 2 ** (8 * place)
            for side in (0, 1):
                phase = 2 * np.pi * np.cumsum(f * (1 + 0.0015 * side)) / RATE
                out[side] += np.sin(phase) * np.sin(np.pi * place) ** 4 / (1 + 3 * place)
        self.add(out, level, **mix)

    def crickets(self, level, **mix):
        t = np.arange(self.n) / RATE
        out = np.zeros((2, self.n))
        for f, every, left in ((4180, 1.31, 0.9), (4630, 0.97, 0.15), (3890, 1.73, 0.5)):
            chirps = round(t[-1] / every)
            x = (t / t[-1] * chirps) % 1
            sound = np.sin(2 * np.pi * f * t) * np.maximum(0, np.sin(2 * np.pi * 26 * t)) ** 2 * (x < 0.3) * np.sin(np.pi * np.minimum(1, x / 0.3))
            out += sound * np.array([[left], [1 - left]])
        self.add(out, level, **mix)

    def wind(self, level, low, high, **mix):
        wave = shape(self.rng.standard_normal((2, self.n)), band(low, high))
        t = np.arange(self.n) / self.n
        self.add(wave * (0.55 + 0.3 * np.sin(2 * np.pi * 5 * t) + 0.15 * np.sin(2 * np.pi * 13 * t + 1)), level, **mix)

    # ---------------------------------------- the finished file

    def finish(self):
        with ThreadPoolExecutor(2) as pool:
            for voice, wave in zip(self.voices.values(), pool.map(self.play, self.voices.values())):
                self.add(wave, **{k: voice[k] for k in ("level", "pan", "wet", "delay", "low", "high", "wobble")})
        dry = sum(w for w, _, _ in self.waves)
        send = sum(w * wet for w, wet, _ in self.waves)
        echo = sum(w * delay for w, _, delay in self.waves)
        repeats = np.zeros_like(dry)
        for k in range(1, 6):                                   # dotted eighths, from side to side
            back = np.roll(echo, round(0.75 * k * self.beat * RATE), axis=-1)
            repeats += 0.5 ** (k - 1) * back * np.array([[1.0], [0.4]] if k % 2 else [[0.4], [1.0]])
        repeats = shape(repeats, band(250, 3500))
        send = send + 0.3 * repeats
        tail = np.zeros((2, self.n))
        space = room(*self.room, 5)
        tail[:, :space.shape[1]] = space
        wet = fft.irfft(fft.rfft(send) * fft.rfft(tail), self.n)
        mix = shape(dry + repeats + wet, lambda f: band(28, 17000)(f))
        mix *= 10 ** ((self.loud - loudness(mix)) / 20)
        mix = np.tanh(mix * 1.1) / 1.1                          # rounds off the odd peak
        path = OUT / f"{self.name}.ogg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "-", "-c:a", "libvorbis",
                        "-q:a", "4", str(path)], input=mix.T.astype(np.float32).tobytes(), check=True)
        return path


def picked(track, name, bars, chords, order, force=62, each=0.5, length=1.4):
    """Broken chords: one chord per bar, its notes played in this order."""
    for bar, chord in zip(bars, chords):
        keys = chord.split()
        for i, k in enumerate(order):
            if k is not None:
                track.note(name, bar * 4 + i * each, keys[k % len(keys)], length, force + (10 if i == 0 else 0) - 4 * (i % 2))


# ------------------------------------------------------------ the tracks

def home():
    """Level 1. D major, floating: Home seen from above, at night, with its lights on. Warm slow chords, a soft piano, stars that echo,
    and a tune that is in no hurry. The comet's music brings the same tune back."""
    t = Track("10-level-home", 72, 48, echo=6.5, dark=4200, seed=1)
    t.voice("piano", 0, -25.5, -0.15, 0.5, 0.2, high=2600)
    t.voice("keys", 4, -29, 0.25, 0.45, 0.45, high=3500)
    t.voice("choir", 52, -29, 0, 0.7, high=2800)
    t.voice("strings", 49, -27, 0.1, 0.6, swell=10, high=4000)
    t.voice("horn", 60, -28, -0.25, 0.7, swell=12, high=2200)
    t.voice("stars", 10, -29.5, 0.45, 0.8, 0.6, high=12000)
    t.voice("glass", 98, -32, -0.4, 0.8, 0.5, high=7000)
    t.voice("bass", 39, -22.5, 0, 0.1, high=600)
    t.voice("heart", 116, -33, 0, 0.3, low=35, high=300)
    A = [("D2", "D3 A3 E4 F#4 C#5"), ("D2", "D3 B3 E4 G#4 B4"), ("G1", "D3 B3 D4 F#4 A4"), ("F#1", "D3 A3 D4 F#4 A4"),
         ("B1", "D3 A3 D4 F#4 A4"), ("F#1", "C#3 A3 C#4 E4 A4"), ("G1", "D3 B3 D4 G4 A4"), ("A1", "E3 A3 B3 D4 E4")]
    B = [("G1", "D3 B3 D4 F#4 A4"), ("A1", "E3 A3 C#4 E4 B4"), ("F#1", "C#3 A3 C#4 E4 A4"), ("B1", "D3 A3 D4 F#4 A4"),
         ("E2", "D3 B3 D4 G4 B4"), ("A1", "E3 A3 D4 E4 B4"), ("D2", "D3 A3 E4 F#4 C#5"), ("D2", "D3 A3 D4 F#4 A4")]
    #       0 lights below, 1 tune, 2 tune with voices, 3 further out, 4 weightless, 5 tune, on the way back
    plan = [A, A, A, B, A, A]
    warm, glow = [], []
    for part, row in enumerate(plan):
        for i, (low, keys) in enumerate(row):
            bar, root, notes = part * 8 + i, pitch(low), keys.split()
            at = bar * 4
            warm.append((at, 4, " ".join(notes[:4])))
            if part in (2, 3, 4):
                glow.append((at, 4, " ".join(f"{k[:-1]}{int(k[-1]) + 1}" for k in notes[2:4])))
            t.note("bass", at, root + 12 if root < 33 else root, 3.9, 66)
            if part not in (0, 4):
                t.note("heart", at, 40, 1, 70)
                t.note("heart", at + 0.55, 38, 1, 46)
                for k, n in enumerate((1, 2, 4, 3, 2, 3) if part != 3 else (1, 3, 2, 4, 3, 2)):        # waves of six over four beats
                    t.note("piano", at + k * 2 / 3, notes[n], 2.5, 58 - 3 * k if k else 64)
                for k in range(8):                                                              # a slow pulse, like a light on a wing
                    t.synth("pulse", at + k / 2, notes[1 + (k % 2) * 2], 0.4, 1 if k % 4 == 0 else 0.55, hollow=True, top=900, rest=300, fall=0.12, ring=1.2)
            else:
                for k, n in ((0, 1), (1.5, 3), (2.5, 4)):
                    t.note("keys", at + k, pitch(notes[n]) + (12 if part == 4 else 0), 3, 54 - 5 * k)
            if part in (2, 4, 5):
                for key in notes[2:]:
                    t.note("choir", at, pitch(key) + (12 if part == 4 else 0), 3.9, 52)
            if i % 2 == 1:
                for k, n in enumerate((4, 2, 3) if i % 4 == 1 else (2, 4)):
                    t.note("stars", at + 1 + k * 0.75, pitch(notes[n]) + 24, 2, 56 - 8 * k)
            if i % 4 == 2:
                t.note("glass", at + 2, pitch(notes[3]) + 12, 3, 50)
    t.pad(warm, -22.5, bright=3.5, attack=2.0, drift=0.005, wet=0.5, high=1500)
    t.pad(glow, -31, bright=2, attack=2.5, drift=0.006, wet=0.9, high=3500)
    t.wind(-42, 250, 900, wet=0.4)
    tune = ("D4:1 A4:1 E5:2 | E5:1 D5:1 B4:2 | B4:1 D5:1 F#5:2 | E5:1 D5:1 A4:2 | D5:1 F#5:1 A5:2 | E5:1.5 C#5:.5 A4:2 | "
            "B4:1 D5:1 G5:1.5 F#5:.5 | E5:3 r:1")
    soft = dict(glide=0.06, depth=0.14, tone=(1, 0.28, 0.07, 0.03), strings=0.25, wet=0.6, delay=0.3, high=3500)
    t.ondes(0, "r:4 | r:4 | r:2 D5:1 F#5:1 | E5:4 | r:4 | r:4 | r:2 D5:1 B4:1 | A4:3 r:1", -29, pan=0.2, **soft)
    for bar, level in ((8, -23), (16, -23.5), (40, -23)):
        t.ondes(bar, tune, level, **soft)
    t.ondes(16, tune, -32, up=12, pan=0.4, **{**soft, "wet": 1.2})                              # its reflection
    t.ondes(32, "A5:4 | G#5:4 | F#5:4 | A5:2 D6:2 | C#6:4 | A5:4 | B5:2 A5:2 | E5:3 r:1", -28, pan=-0.2, **{**soft, "wet": 1.0})
    t.line("horn", 16, "F#3:4 | G#3:4 | A3:4 | F#3:4 | A3:4 | A3:4 | B3:4 | A3:3 r:1", 60)
    t.line("strings", 24, "B4:3 D5:1 | C#5:2 E5:2 | A5:3 F#5:1 | D5:4 | G5:2 F#5:1 E5:1 | E5:2 B4:2 | F#5:4 | A4:3 r:1", 70)
    t.line("strings", 24, "D4:4 | A4:4 | C#5:4 | A4:4 | B4:4 | A4:4 | A4:4 | F#4:3 r:1", 54)
    t.line("horn", 40, "D4:4 | B3:4 | D4:4 | A3:4 | F#4:4 | C#4:4 | D4:4 | B3:3 r:1", 56)
    t.settle("pulse", -33, 0.1, wet=0.35, delay=0.35, high=2500)
    return t


def rust():
    """Level 2. C minor techno at an easy pace: a factory that runs all night with nobody in it. A soft kick, echoing chords, metal,
    and a squelching line that opens and closes."""
    t = Track("11-level-rust-and-anvil", 112, 64, echo=3.0, dark=3600, seed=2)
    t.voice("hats", 25, -32, 0.2, 0.12, drums=True, low=300, high=10000)
    t.voice("clap", 25, -33, -0.1, 0.35, drums=True, high=6000)
    chords = [("C2", "G3 C4 Eb4 Bb4"), ("C2", "G3 C4 Eb4 Bb4"), ("Ab1", "G3 C4 Eb4 G4"), ("Ab1", "G3 C4 Eb4 G4"),
              ("F1", "Ab3 C4 Eb4 G4"), ("F1", "Ab3 C4 Eb4 G4"), ("Db2", "Ab3 C4 F4 Ab4"), ("Bb1", "Ab3 Db4 F4 C5")]
    drift = [("C2", "G3 C4 Eb4")] * 2 + [("Ab1", "Ab3 B3 Eb4")] * 2 + [("E2", "G3 B3 E4")] * 2 + [("C2", "G3 C4 Eb4")] * 2      # the mothership's chords
    squelch = ["0! . 0 12 . 0 3_ . 0! . 10 0 . 7 0 .", "0! . 0 12 . 0 3_ . 0! . 15 12 . 10_ . 7"]
    #       0 machines idling, 1 engines on, 2 the line, 3 tune, 4 nobody home, 5 on again, 6 tune and line, 7 winding down
    for part in range(8):
        row = drift if part == 4 else chords
        for i, (low, keys) in enumerate(row):
            bar = part * 8 + i
            at, root, notes = bar * 4, pitch(low), keys.split()
            if part not in (0, 4) or part == 0 and i >= 4:
                for k in range(4):
                    t.thump("kick", at + k, 1.0 if part else 0.7)
            elif part == 4:
                t.thump("kick", at, 0.6)
                t.thump("kick", at + 0.75, 0.4)
            # the factory: always the same four machines, each with its own round
            for k, size, force, side in ((3, 1.6, 0.8, -0.5), (6, 0.8, 0.4, 0.6), (11, 1.1, 0.55, 0.3), (14, 0.8, 0.35, 0.6)):
                if part not in (4,) or k == 3:
                    t.clank("metal", at + k / 4, size, force * (0.6 if part in (1, 7) else 1), side, 0.16)
            if i % 2:
                t.clank("press", at + 2, 3.4, 1, 0, 0.45)
                t.hiss("steam", at + 2.25, 1.6, 1, 0.7 if i % 4 == 1 else -0.7)
            if i in (3, 7):
                t.servo("servo", at + 1, 1.5, "C4", "G4" if i == 3 else "Eb3", 1, -0.5 if i == 3 else 0.5)
            # bass between the kicks, and the chords that echo away
            if part not in (0, 4):
                for k, up in ((0.5, 0), (1.5, 0), (2.5, 0), (3.25, 0), (3.5, 12)):
                    t.synth("bass", at + k, root + (12 if root < 31 else 0) + up, 0.3, 1 if up == 0 else 0.6, top=500, rest=160, fall=0.08, ring=1.2)
            else:
                t.synth("bass", at, root + (12 if root < 31 else 0), 3.9, 0.7, top=240, rest=160, fall=1, ring=1)
            if part != 4:
                for k in (0.75, 2.5) if i % 2 == 0 else (0.75,):
                    t.synth("stab", at + k, keys, 0.35, 1, wide=0.6, top=1900 if part in (2, 3, 6) else 1200, rest=350, fall=0.09, ring=1.5)
            if part in (1, 2, 3, 5, 6):
                t.beatbox("hats", [bar], {OPEN: "  o   o   o   o ", HAT: ". .. . .. . .. .".ljust(16)})
                t.beatbox("clap", [bar], {39: "    o       o   "})
            if part in (2, 3, 5, 6):
                opening = {2: 300 + 70 * i, 3: 550, 5: 400 + 60 * i, 6: 900 + 60 * i}[part]
                t.acid("acid", bar, root + (24 if root < 31 else 12), squelch[i % 2], opening, ring=5)
            if part in (5, 6):
                for k in range(16):                                                             # a sequencer, counting to three
                    t.synth("blips", at + k / 4, pitch(notes[k % 3 + (k // 3) % 2]) + 12, 0.16, 1 if k % 3 == 0 else 0.5, hollow=True, top=2200, rest=700, fall=0.05, ring=2)
            if part == 4 and i % 2 == 0:
                t.robots("robots", at, keys, 7.6, "uo", "x")
    tune = ("C4:1 G4:1 D5:2 | C5:.5 Bb4:.5 G4:2 r:1 | Ab4:1 Eb5:1 G5:2 | Eb5:1 C5:2 r:1 | "
            "C5:1 G4:1 Eb5:2 | C5:2 Ab4:1 r:1 | Ab4:1 C5:1 F5:2 | F5:1 Db5:1 C5:1 r:1")
    soft = dict(top=1700, rest=800, fall=0.5, ring=1.3)
    t.sing("lead", 24, tune, wide=0.7, **soft)
    t.sing("lead", 48, tune, wide=0.7, **soft)
    t.sing("lead", 32, "r:4 | r:2 G4:1 C5:1 | Eb5:4 | r:4 | r:4 | r:2 E4:1 B4:1 | G4:3 r:1 | r:4", 0, 0.7, wide=0.7, **soft)
    t.pad([((p * 8 + i) * 4, 4, k) for p in range(8) for i, (_, k) in enumerate(drift if p == 4 else chords)], -32, bright=3, attack=1.2, duck=0.5, wet=0.4, high=1600)
    t.settle("kick", -21, wet=0.03, high=4000)
    t.settle("bass", -25, wet=0.03, duck=0.5, high=1500)
    t.settle("stab", -24, wet=0.35, delay=0.55, duck=0.3, high=3500)
    t.settle("acid", -26, 0.15, wet=0.2, delay=0.15, high=5000)
    t.settle("blips", -30, -0.2, wet=0.3, delay=0.3, high=5000)
    t.settle("lead", -24.5, wet=0.4, delay=0.3, high=4500)
    t.settle("metal", -30, wet=0.35, high=7000)
    t.settle("press", -30, wet=0.5, high=3000)
    t.settle("steam", -35, wet=0.4, low=1500, high=8000)
    t.settle("servo", -31, wet=0.4, high=4000)
    t.settle("robots", -26.5, wet=0.6, high=3500)
    return t


def mothership():
    """Boss at Rust. D minor industrial techno for people who left Earth, and turned themselves into machines: a hard kick, an acid line,
    hammers, and a choir that no longer breathes. The chords still circle in major thirds and never come home."""
    t = Track("6-boss-machine-ship", 134, 80, echo=2.4, dark=4200, seed=8, loud=BOSS)
    t.voice("hats", 25, -25.5, 0.15, 0.1, drums=True, low=400, high=11000)
    t.voice("snare", 25, -24.5, 0, 0.25, drums=True, high=8000)
    t.voice("crash", 16, -29, 0.2, 0.4, drums=True, high=9000)
    chords = [("D2", "A3 D4 F4")] * 2 + [("Bb1", "Bb3 Db4 F4")] * 2 + [("F#1", "A3 C#4 F#4")] * 2 + [("D2", "A3 D4 F4"), ("A1", "A3 C#4 E4")]
    squelch = ["0! 0 12 0 . 0! 3_ . 0! 12 0 15! . 0 10 12", "0! 0 12 0 . 0! 3_ . 0! 12 0 19! . 15 12 7"]
    #       0 power up, 1 running, 2 heavier, 3 tune, 4 tune with choir, 5 they speak, 6 charging, 7 everything, 8 tune over everything, 9 cooling
    hard = (1, 2, 3, 4, 7, 8, 9)
    for part in range(10):
        for i, (low, keys) in enumerate(chords):
            bar = part * 8 + i
            at, root, notes = bar * 4, pitch(low), keys.split()
            deep = root + (12 if root < 33 else 0)
            if part in hard or part == 0 and i >= 4:
                for k in range(4):
                    t.thump("kick", at + k, 1 if part else 0.55 + 0.1 * i, 49, 2.2)
                if i % 4 == 3 and part in (2, 4, 7, 8):
                    t.thump("kick", at + 3.5, 0.8, 49, 2.2)
            elif part == 5:
                t.thump("kick", at, 1, 42, 2)
                t.thump("kick", at + 2.5, 0.7, 42, 2)
            elif part == 6:
                for k in np.arange(0, 4, 1 if i < 4 else 0.5 if i < 6 else 0.25):
                    t.thump("kick", at + k, 0.6 + 0.04 * i, 49, 2)
            # hammers
            for k, size, force, side in ((2, 1.3, 0.7, -0.6), (5, 0.8, 0.5, 0.6), (7, 1.0, 0.5, -0.2), (10, 1.3, 0.8, -0.6), (13, 0.8, 0.6, 0.6), (15, 0.7, 0.4, 0.3)):
                if part not in (5, 9) or k in (2, 10):
                    t.clank("metal", at + k / 4, size, force, side, 0.12)
            if part not in (1,) and i % 2 == 0:
                t.clank("press", at, 4.2, 1, 0, 0.6)
            if i % 4 == 3:
                t.hiss("steam", at + 2, 2, 1, 0.6 if i == 3 else -0.6)
                t.servo("servo", at + 2, 1.8, "D4", "D5" if i == 3 else "A3", 1, -0.6 if i == 3 else 0.6)
            # engine: sixteenths in the gaps of the kick
            if part in hard or part == 6:
                for k in range(16):
                    if k % 4:
                        t.synth("bass", at + k / 4, deep, 0.21, 1 if k % 4 == 2 else 0.7, top=900 if part in (7, 8) else 600, rest=170, fall=0.05, ring=1.5)
            else:
                t.synth("bass", at, deep, 3.9, 0.9, top=300, rest=200, fall=1, ring=1.2)
            if part not in (0, 5):
                opening = {1: 350 + 50 * i, 2: 800, 3: 600, 4: 700, 6: 400 + 260 * i, 7: 1700, 8: 1200, 9: 1100 - 110 * i}[part]
                t.acid("acid", bar, deep + 12, squelch[i % 2], opening, ring=7)
            if part in (2, 4, 7, 8):
                for k in (0, 0.75, 1.5, 2.75):
                    t.synth("stab", at + k, keys, 0.3, 1 if k == 0 else 0.75, wide=0.8, top=3200, rest=500, fall=0.08, ring=1.6)
            if part in hard[:-1]:
                t.beatbox("hats", [bar], {OPEN: "  x   x   x   x ", HAT: "o. oo. oo. oo. o"})
                t.beatbox("snare", [bar], {39: "    x       x   ", 40: "            o  ." if i % 2 else "                "})
            if part in (4, 5, 7, 8) and i % 2 == 0:
                length = 7.7 if chords[i + 1][0] == low else 3.8
                gate = "x" if part == 5 else "xx xx x xx xx x "
                t.robots("robots", at, keys, length, "ao" if i % 4 == 0 else "oe", gate)
                if length < 4:
                    t.robots("robots", at + 4, chords[7][1], 3.8, "ea", gate)
        if part in hard[:-1]:
            t.note("crash", part * 32, 49, 2, 84)
    for k in range(64):
        t.note("snare", 54 * 4 + k / 8, 40, 0.1, 30 + 1.3 * k)
    t.servo("siren", 48 * 4, 31.5, "D3", "D5", 1)
    t.servo("siren", 0, 15.5, "D2", "D3", 0.8)
    tune = ("D4:1 A4:1 E5:2 | D5:1 A4:1 F5:2 | Bb3:1 F4:1 C5:2 | Db5:1 C5:.5 Bb4:.5 F4:2 | F#4:1 C#5:1 G#5:2 | A5:1 G#5:.5 F#5:.5 C#5:2 | "
            "D5:1 A4:1 F5:2 | E5:1 C#5:1 A4:2")
    big = dict(wide=1.0, top=4200, rest=2200, fall=0.4, ring=1.3)
    for part in (3, 4, 8):
        t.sing("lead", part * 8, tune, **big)
        t.sing("lead", part * 8, tune, -12, 0.7, **big)
    t.sing("lead", 56, "D5:4 | F5:4 | Db5:4 | Bb4:4 | C#5:4 | A4:4 | D5:4 | E5:3 r:1", 0, 0.9, **big)
    t.sing("signal", 40, "r:2 D5:.5 A5:.5 E6:1 | r:4 | r:2 Bb4:.5 F5:.5 C6:1 | r:4 | r:2 F#5:.5 C#6:.5 G#6:1 | r:4 | r:2 D5:.5 A5:.5 F6:1 | r:4",
           hollow=True, top=2600, rest=1500, fall=0.3, ring=2)
    for bar in range(64, 72):                                                                   # the machine counts along
        notes = chords[bar % 8][1].split()
        for k in range(16):
            t.synth("blips", bar * 4 + k / 4, pitch(notes[k % 3]) + 12 + 12 * (k // 3 % 2), 0.17, 1 if k % 3 == 0 else 0.5, hollow=True, top=3200, rest=900, fall=0.05, ring=2)
    t.pad([((p * 8 + i) * 4, 4, k) for p in range(10) for i, (_, k) in enumerate(chords)], -30, bright=5, attack=0.6, duck=0.6, wet=0.35, high=2500)
    t.settle("kick", -17, wet=0.03, high=6000)
    t.settle("bass", -23.5, wet=0.03, duck=0.4, high=2500)
    t.settle("acid", -22, 0.1, wet=0.15, delay=0.12, high=7000)
    t.settle("stab", -24, wet=0.3, delay=0.25, duck=0.4, high=6000)
    t.settle("lead", -20.5, wet=0.35, delay=0.2, duck=0.2, high=7000)
    t.settle("robots", -21.5, wet=0.45, duck=0.3, high=4500)
    t.settle("metal", -26.5, wet=0.3, high=8000)
    t.settle("press", -24, wet=0.5, high=3500)
    t.settle("steam", -33, wet=0.4, low=1500, high=9000)
    t.settle("servo", -27, wet=0.4, high=5000)
    t.settle("siren", -25, wet=0.4, high=4000)
    t.settle("signal", -23, 0.3, wet=0.7, delay=0.5, high=6000)
    t.settle("blips", -28, -0.3, wet=0.25, delay=0.2, high=7000)
    return t


def roswell():
    """Level 3. E minor, at night on a farm. An ondes Martenot sings in the sky over plucked basses and a celesta, and the chords
    move in ways that chords from Earth do not."""
    t = Track("12-level-roswell", 92, 48, echo=3.6, dark=4200, seed=3)
    t.voice("pizz", 45, -24, -0.1, 0.25, high=5000)
    t.voice("bass", 32, -25, 0, 0.06, high=1600)
    t.voice("celesta", 8, -30, 0.4, 0.45, 0.35, high=7000)
    t.voice("harp", 46, -28, -0.4, 0.4, 0.15, high=6000)
    t.voice("shiver", 44, -30.5, 0.2, 0.5, high=4500)
    t.voice("clarinet", 71, -28, 0.15, 0.35, swell=10, high=3000)
    t.voice("kit", 40, -32, 0.1, 0.2, drums=True, high=8000)
    t.voice("gong", 14, -35, 0.3, 0.8, high=2500)
    A = [("E2", "G4 B4 D#5 E5"), ("E2", "G4 B4 D5 E5"), ("C2", "G4 C5 D5 Eb5"), ("C2", "G4 C5 Eb5 G5"),
         ("E2", "G4 B4 D#5 E5"), ("F2", "A4 C5 E5 F5"), ("B1", "F#4 A4 D#5 F#5"), ("B1", "F#4 A4 C5 D#5")]
    B = [("A1", "A4 C5 E5 G5"), ("F2", "Ab4 C5 F5 G5"), ("E2", "G4 B4 E5 F#5"), ("C#2", "G#4 C#5 E5 G#5"),
         ("A1", "A4 C5 E5 B5"), ("F2", "A4 C5 E5 F5"), ("Bb1", "F4 Bb4 D5 F5"), ("B1", "F#4 A4 B4 D#5")]
    plan = [A, A, A, B, A, A]           # 0 something is up there, 1 tune, 2 tune for two, 3 the far side, 4 they talk, 5 tune
    pads = []
    for part, row in enumerate(plan):
        bars = range(part * 8, part * 8 + 8)
        for bar, (low, keys) in zip(bars, row):
            root, notes = pitch(low), keys.split()
            pads.append((bar * 4, 4, " ".join(f"{k[:-1]}{int(k[-1]) - 1}" for k in (notes[0], notes[1], notes[3]))))
            if part in (0, 4):
                t.note("bass", bar * 4, root + 12 if root < 33 else root, 3.6, 62)
            else:                                                                               # on tiptoe
                for at, up, force in ((0, 12, 84), (1, 19, 58), (2, 12, 72), (3, 19, 58), (3.5, 18, 44)):
                    t.note("pizz", bar * 4 + at, root + up, 0.5, force)
                t.note("bass", bar * 4, root + 12 if root < 33 else root, 1.5, 70)
            if part in (1, 2, 5):
                for k, i in enumerate((3, 1, 2, 0)):
                    t.note("celesta", bar * 4 + 0.5 + k, pitch(notes[i]) + 12, 0.8, 52 - 4 * k)
            if part == 3:
                for k in range(8):
                    t.note("harp", bar * 4 + k / 2, pitch(notes[(0, 1, 2, 3, 2, 3, 1, 2)[k]]) - 12 * (k < 2), 0.9, 66 if k == 0 else 50)
            if part in (2, 3, 4):
                for key in (notes[0], notes[1], notes[3]):
                    t.note("shiver", bar * 4, pitch(key), 3.9, 56)
        if part in (1, 2, 3, 5):
            t.beatbox("kit", bars, {KICK: "o               ", RIDE: "    .       . . ", STICK: "            .   "})
    t.pad(pads, -30, bright=2.5, attack=1.5, wet=0.5, high=1800)
    tune = ("E4:1 B4:1 F#5:2 | E5:1.5 D#5:.5 B4:2 | C5:1 G4:1 D5:2 | C5>Eb5:2 G5:2 | "
            "E4:1 B4:1 G5:2 | F5:1.5 E5:.5 C5:2 | D#5:1 F#5:1 A5:2 | A5>D#5:3 r:1")
    far = "E5:1 C5:1 G5:2 | F5:1 C5:1 Ab5:2 | G5:1.5 F#5:.5 B4:2 | G#4>G#5:3 r:1 | E5:1 C5:1 B5:2 | A5:1.5 G5:.5 E5:2 | D5:1 F5:1 Bb5:2 | B5:3 r:1"
    talk = ["B4>B5:2 r:2 | r:4 | G5>Eb5:1.5 D5:1 r:1.5 | r:4 | F#5>B5:1 B5>E5:2 r:1 | r:4 | A5>F#5:1 F#5>A5:1 D#5:1 r:1 | r:4",
            "r:4 | E4>G4:1 G4>D4:2 r:1 | r:4 | Eb4>C5:2 G4:1 r:1 | r:4 | F4>C5:1 C5>A4:2 r:1 | r:4 | B3>B4:3 r:1"]
    sky = dict(wet=0.6, delay=0.15, high=6000)
    t.ondes(0, "r:4 | B4>E5:2 D#5:2 | r:4 | G4>D5:2 C5:2 | r:4 | C5>F5:2 E5:2 | r:2 F#4>D#5:2 | D#5:1 B4:2 r:1", -25, glide=0.12, pan=0.25, **sky)
    t.ondes(8, tune, -20.5, pan=0.05, **sky)
    t.ondes(16, tune, -21.5, up=12, depth=0.45, pan=0.2, tone=(1, 0.2, 0.08, 0.03), **sky)
    t.ondes(16, "B3:4 | G4:4 | Eb4:4 | G4:2 Eb4:2 | E4:4 | A4:4 | F#4:2 D#4:2 | F#4:3 r:1", -25.5, pan=-0.35, **sky)
    t.ondes(24, far, -20.5, pan=0.05, tone=(1, 0.1, 0.35, 0.05, 0.18, 0.02, 0.08), **sky)
    t.ondes(32, talk[0], -21.5, glide=0.05, depth=0.55, pan=0.5, **sky)
    t.ondes(32, talk[1], -22.5, glide=0.05, depth=0.5, pan=-0.5, tone=(1, 0.1, 0.4, 0.05, 0.22, 0.02, 0.1), **sky)
    t.ondes(40, tune.replace("A5>D#5:3 r:1", "A5>B4:3 r:1"), -20.5, pan=0.05, **sky)
    t.line("clarinet", 24, "C4:4 | C4:4 | B3:4 | E4:4 | C4:4 | C4:4 | D4:4 | D#4:3 r:1", 60)
    t.line("clarinet", 40, "G3:4 | B3:4 | Eb4:4 | C4:4 | B3:4 | C4:4 | A3:4 | F#3:3 r:1", 56)
    for bar in (0, 8, 24, 32, 40):
        t.note("gong", bar * 4, "E3", 6, 60)
    t.crickets(-43, wet=0.2)
    return t


CHARGE = ("G4:1 D5:1 A5:1.5 G5:.5 | G5:.5 F5:.5 Eb5:1 Bb4:2 | C5:1 F5:1 A5:1.5 G5:.5 | D5:3 r:1 | "
          "G4:1 D5:1 Bb5:1.5 A5:.5 | G5:1 Eb5:1 C5:2 | Eb5:1 C5:1 Ab5:1.5 G5:.5 | F#5:2 D5:1 r:1")             # the soldiers' tune
RANKS = [("G2", "G3 Bb3 D4"), ("Eb2", "G3 Bb3 Eb4"), ("F2", "A3 C4 F4"), ("G2", "G3 Bb3 D4"),
         ("G2", "G3 Bb3 D4"), ("C2", "G3 C4 Eb4"), ("Ab2", "Ab3 C4 Eb4"), ("D2", "A3 D4 F#4")]                # and its chords
MARCH = {SNARE: "x  .o .ox  .o.o."}


def hive():
    """Level 4. G minor. A patrol marches through the dark with a field drum and a horn, and the dark clicks, chirrs and answers."""
    t = Track("13-level-the-hive", 96, 48, echo=2.6, dark=4500, seed=4)
    t.voice("snare", 48, -29, 0.15, 0.3, drums=True, high=6500)
    t.voice("drum", 48, -27, 0, 0.25, drums=True, high=1500)
    t.voice("boots", 45, -26, -0.2, 0.2, high=3500)
    t.voice("bass", 43, -27, 0, 0.15, high=1200)
    t.voice("horn", 60, -23.5, -0.1, 0.45, swell=12, high=3500)
    t.voice("trumpet", 59, -25, 0.25, 0.5, 0.1, swell=15, high=4500)
    t.voice("fife", 72, -28.5, 0.35, 0.45, swell=15, high=7000)
    t.voice("low brass", 57, -28, -0.2, 0.4, high=1800)
    t.voice("strings", 48, -29, 0.1, 0.5, swell=8, high=3500)
    #       0 only insects, 1 a patrol and answers from the dark, 2 marching on, 3 surrounded, 4 pushing through, 5 a bugle at nightfall
    pads = []
    for part in range(6):
        bars = range(part * 8, part * 8 + 8)
        for i, bar in enumerate(bars):
            low, keys = RANKS[i]
            root, human = pitch(low), part in (2, 4) or part == 1 and i % 4 < 2 or part == 5 and i < 4
            if part in (0, 3):
                pads.append((bar * 4, 4, "G2 D3" if i % 4 < 2 else "G2 Db3"))
            else:
                pads.append((bar * 4, 4, keys))
            if human:
                for at, up, force in ((0, 0, 84), (1, 7, 62), (2, 0, 76), (3, 7, 62)):          # boots
                    t.note("boots", bar * 4 + at, root + up + (12 if root < 38 else 0), 0.5, force)
                t.note("bass", bar * 4, root, 1.8, 72)
                t.note("bass", bar * 4 + 2, root, 1.6, 62)
                t.beatbox("snare", [bar], MARCH if part != 5 else {SNARE: "o  .. ..o  .. . "})
                t.beatbox("drum", [bar], {KICK: "x       o       "})
            # the insects: clicks in groups of three against the march, chirring that answers, and wings
            busy = {0: 0.9, 1: 0.0 if human else 1.0, 2: 0.35, 3: 1.2, 4: 0.6, 5: 0.5 if human else 0.9}[part]
            if busy >= 0.6:
                for k in range(16):
                    if k % 3 == 0 or k in (10, 13):
                        t.click("jaws", bar * 4 + k / 4, 1.0 if k % 6 else 1.9, busy * (1 if k % 6 == 0 else 0.55), -0.5 if k % 2 else 0.45)
                for k, (at, f, side) in enumerate(((0.5, 3900, -0.7), (2, 4500, 0.7), (2.75, 4500, 0.7))):
                    if (bar + k) % 3 != 1:
                        t.chirr("song", bar * 4 + at, 0.7, f, 58 + 6 * k, busy, side)
            elif busy and i % 2:
                t.chirr("song", bar * 4 + 3, 0.9, 4200, 60, 0.7, 0.8 if i % 4 == 1 else -0.8)
            if i % 4 == 3 and busy:
                t.scuttle("legs", bar * 4 + 2, 1.9, 20, 0.8, 0.9 if i == 3 else -0.9)
        if part in (0, 3, 5):
            for at, key, side in ((6, "G3", 0.9), (21, "Ab3", -0.9)):
                t.wings("wings", part * 32 + at, 5, key, 3, 1, side)
        if part in (0, 3):                                                                      # a swarm, humming a half-step apart
            for at, keys in ((8, "G2"), (12, "Ab2"), (24, "G2"), (28, "Db3")):
                t.buzz("swarm", part * 32 + at, 3.6, keys, 21)
    t.screech("far cry", 28 * 4 + 1, 2.5, "Bb5", "G4", pan=0.5)
    t.screech("far cry", 30 * 4 + 2, 2, "A5", "D4", pan=-0.6)
    t.pad(pads, -30, bright=2.5, attack=0.8, wet=0.4, high=1700)
    t.wind(-40, 300, 1100, wet=0.2)
    t.settle("jaws", -29.5, wet=0.3, delay=0.1, high=8000)
    t.settle("song", -31, wet=0.35, high=8000)
    t.settle("legs", -30, wet=0.35, high=8000)
    t.settle("wings", -27, wet=0.4, high=3500)
    t.settle("swarm", -26, wet=0.35, high=1600)
    t.settle("far cry", -28, wet=0.9, high=3500)
    t.line("horn", 8, "G3:1 D4:1 A4:1.5 G4:.5 | G4:.5 F4:.5 Eb4:1 Bb3:2 | r:8 | G3:1 D4:1 Bb4:1.5 A4:.5 | G4:1 Eb4:1 C4:2 | r:8", 76)
    t.line("horn", 16, CHARGE, 78, up=-12)
    t.line("fife", 16, "r:4 | r:2 Bb5:.5 C6:.5 D6:1 | r:4 | D6:.5 C6:.5 Bb5:.5 A5:.5 G5:1 r:1 | r:4 | r:2 Eb6:.5 D6:.5 C6:1 | r:4 | A5:1 F#5:1 D5:1 r:1", 66)
    t.line("trumpet", 24, "r:4 | G4:.5 D5:1.5 r:2 | r:4 | r:4 | r:4 | r:1 G4:.5 Db5:1.5 r:1 | r:4 | r:4", 62)           # the tune, cut short
    t.line("trumpet", 32, CHARGE, 74, up=0)
    t.line("low brass", 32, "G2:4 | Eb3:4 | F3:4 | G3:4 | G2:4 | C3:4 | Ab2:4 | D3:3 r:1", 70)
    t.line("strings", 32, "D4:4 | Eb4:4 | F4:4 | D4:4 | D4:4 | Eb4:4 | C4:4 | D4:3 r:1", 64)
    t.line("trumpet", 40, "Bb4:1 D5:1 F5:2 | D5:1 Bb4:1 G4:2 | A4:1 C5:1 F5:2 | D5:3 r:1 | r:4 | r:2 G4:1 C5:1 | C5:2 Ab4:2 | A4:3 r:1", 64)
    return t


def queen():
    """Boss of level 4. G minor at war: brass and field drums on one side, jaws and wings on the other. First each has its turn, then
    they trade blows, then both go at once."""
    t = Track("9-boss-insect-queen", 132, 72, echo=2.0, dark=4500, seed=9, loud=BOSS)
    t.voice("snare", 48, -24.5, 0.15, 0.2, drums=True, high=8000)
    t.voice("drum", 48, -22, 0, 0.2, drums=True, high=2000)
    t.voice("taiko", 116, -23.5, -0.15, 0.25, high=2500)
    t.voice("kit", 16, -25, 0, 0.15, drums=True, high=8000)
    t.voice("bass", 38, -24, 0, 0.05, high=1200)
    t.voice("trombones", 57, -22.5, -0.3, 0.3, high=3500)
    t.voice("brass", 61, -20.5, 0.05, 0.35, swell=8, high=5500)
    t.voice("trumpets", 56, -23, 0.3, 0.35, swell=8, high=6500)
    t.voice("horns", 60, -23, -0.1, 0.4, swell=8, high=3500)
    t.voice("strings", 48, -25.5, 0.2, 0.4, swell=10, high=6000)
    t.voice("choir", 52, -26, 0, 0.5, high=4000)
    t.voice("bugle", 56, -25, 0.3, 0.9, 0.2, swell=20, high=3000)
    #       0 they stir, 1 soldiers, 2 soldiers in full, 3 the swarm strikes, 4 blow for blow, 5 the queen herself, 6 rally, 7 and 8 all at once
    sides = ["b" * 8, "s" * 8, "s" * 8, "b" * 8, "ssbbssbb", "q" * 8, "s" * 8, "w" * 8, "w" * 8]
    swarm = ["G2", "G2", "Ab2", "G2", "Db3", "Db3", "Ab2", "F#2"]
    pads = []
    for part, side in enumerate(sides):
        for i, who in enumerate(side):
            bar, (low, keys) = part * 8 + i, RANKS[i]
            at, root, notes = bar * 4, pitch(low), keys.split()
            pads.append((at, 4, keys if who in "sw" else {"G2": "G3 D4", "Ab2": "Ab3 D4", "Db3": "G3 Db4", "F#2": "F#3 C4"}[swarm[i]]))
            if who in "sw":
                quiet = part == 6 and i < 4
                t.beatbox("snare", [bar], {SNARE: "x  .o .ox .o.oxo" if i % 4 == 3 else "x  .o .ox  .o.o."})
                t.beatbox("drum", [bar], {KICK: "x   o   x   o  o" if not quiet else "x       o       "})
                for k in range(8):
                    t.note("bass", at + k / 2, root + (12 if k % 4 == 3 else 0), 0.4, 84 if k % 2 == 0 else 62)
                if not quiet:
                    for k, long in ((0, 0.8), (1, 0.3), (1.5, 0.3), (2, 0.8), (3, 0.3), (3.5, 0.3)):
                        for key in notes[:2] + [low if root > 38 else notes[2]]:
                            t.note("trombones", at + k, key, long, 84 if k in (0, 2) else 68)
            if who in "bw":
                force = 1.0 if who == "b" else 0.7
                for k in range(16):                                                             # threes against the soldiers' fours
                    strong = k in (0, 3, 6, 9, 12, 14)
                    if strong or k % 2 or who == "b" and part:
                        t.click("jaws", at + k / 4, 2.2 if strong else 0.9, force * (1 if strong else 0.4), (-0.6, 0.6, 0)[k % 3])
                if who == "b":
                    for k in (0, 1.5, 3) if part else (0,):
                        t.buzz("swarm", at + k, (0.9 if k == 3 else 1.35) if part else 3.7, swarm[i] + (" " + swarm[i].replace("2", "3") if part else ""), 33)
                    if part:
                        for k, force_ in ((0, 96), (0.75, 70), (1.5, 88), (2.25, 70), (3, 92), (3.5, 74)):
                            t.note("taiko", at + k, 43 if k in (0, 1.5, 3) else 50, 0.4, force_)
                        t.beatbox("kit", [bar], {KICK: "x     x     x   "})
                else:                                                                           # the swarm pushes in between the beats
                    for k in (0.75, 2.25, 3.5):
                        t.buzz("swarm", at + k, 0.45 if k == 3.5 else 0.7, low.replace("2", "3") + " " + notes[2], 33, 0.9)
                for k, side_ in ((0.75, -0.8), (2.25, 0.8), (3.5, -0.2)):
                    if who == "b" or k > 2:
                        t.chirr("song", at + k, 0.45, 3700 + 500 * (k > 2), 74, force, side_)
                if i % 4 == 3:
                    t.scuttle("legs", at + 1, 3, 34, 0.8, 0.9 if i == 3 else -0.9)
            if who == "q":                                                                      # slow, and very large
                t.buzz("swarm", at, 3.8, swarm[i] + " " + {"G2": "G1", "Ab2": "Ab1", "Db3": "Db2", "F#2": "F#1"}[swarm[i]], 17)
                t.note("taiko", at, 38, 1, 100)
                t.note("taiko", at + 2.5, 36, 1, 76)
                for k in (1, 1.5, 3):
                    t.click("jaws", at + k, 4.0, 1.3, 0.3 * (-1) ** i)
                if i % 2:
                    t.chirr("song", at + 2, 1.8, 3300, 46, 0.9, 0.7 * (-1) ** (i // 2))
        if part in (1, 2, 4, 7, 8):
            t.note("kit", part * 32, 49, 2, 86)
        if part in (7, 8):
            t.beatbox("kit", range(part * 8, part * 8 + 8), {SNARE: "    x       x   ", HAT: "o . o . o . o . "})
    for part, at, length, high, side in ((0, 10, 4, "D6", 0.5), (0, 26, 5, "F6", -0.5), (3, 1, 3, "D6", 0.6), (3, 15, 3, "Eb6", -0.6), (3, 28, 3.5, "G6", 0), (4, 9, 3, "D6", 0.6),
                                         (4, 25, 3, "F6", -0.6), (5, 4, 6, "Bb5", 0), (5, 20, 7, "Db6", 0), (7, 15, 2, "D6", 0.7), (8, 14, 2, "Eb6", -0.7), (8, 29, 3, "G6", 0)):
        t.screech("screech", part * 32 + at, length, high, "G4", pan=side)
    for part, at, key, side in ((0, 4, "G3", 0.9), (0, 18, "Bb3", -0.9), (3, 6, "D4", -0.9), (3, 20, "G3", 0.9), (4, 12, "Bb3", 0.9), (4, 28, "G3", -0.9), (8, 6, "D4", 0.9)):
        t.wings("wings", part * 32 + at, 4, key, 4, 1, side)
    for k in range(64):                                                                         # a drum roll, coming closer
        t.note("snare", 6 * 4 + k / 8, SNARE, 0.1, 24 + k)
        t.note("snare", 54 * 4 + k / 8, SNARE, 0.1, 30 + k)
    t.pad(pads, -28.5, bright=4, attack=0.4, wet=0.35, high=2800)
    t.settle("jaws", -23.5, wet=0.2, high=9000)
    t.settle("song", -25, wet=0.25, high=9000)
    t.settle("legs", -26.5, wet=0.3, high=9000)
    t.settle("swarm", -20.5, wet=0.2, low=45, high=3000)
    t.settle("screech", -22.5, wet=0.6, delay=0.1, high=5000)
    t.settle("wings", -22.5, wet=0.3, high=4500)
    t.line("brass", 8, CHARGE, 92, up=-12)
    t.line("brass", 16, CHARGE, 96)
    t.line("horns", 16, CHARGE, 84, up=-12)
    t.line("strings", 16, "D5:4 | Eb5:4 | F5:4 | G5:3 D5:1 | D5:4 | Eb5:4 | C5:2 Eb5:2 | D5:3 r:1", 76)
    t.line("trumpets", 24, "r:8 | r:2 Ab4:.5 Ab4:.5 Ab4:1 | r:4 | r:8 | r:2 Ab4:.5 Ab4:.5 Eb5:1 | r:4", 84)              # calling for help
    t.line("brass", 32, "G4:1 D5:1 A5:1.5 G5:.5 | G5:.5 F5:.5 Eb5:1 Bb4:2 | r:8 | G4:1 D5:1 Bb5:1.5 A5:.5 | G5:1 Eb5:1 C5:2 | r:8", 98)
    t.line("trumpets", 32, "D5:4 | G5:2 Eb5:2 | r:8 | D5:4 | Eb5:2 G5:2 | r:8", 84)
    t.line("bugle", 40, "r:4 | r:4 | r:4 | r:1 D5:1 G5:2 | r:4 | r:4 | r:4 | r:2 D5:.5 D5:.5 F#5:1", 70)                 # somebody is still out there
    t.line("horns", 48, "G3:1 D4:1 A4:2 | Bb4:2 G4:2 | A4:1 C5:1 F4:2 | D4:4 | G4:1 D5:1 Bb4:2 | C5:1 Eb5:1 G4:2 | Ab4:1 C5:1 Eb5:2 | F#4:1 A4:1 D5:2", 88)
    for part in (7, 8):
        t.line("brass", part * 8, CHARGE, 100)
        t.line("horns", part * 8, CHARGE, 86, up=-12)
        for i, (_, keys) in enumerate(RANKS):
            for key in keys.split():
                t.note("choir", part * 32 + i * 4, pitch(key) + 12, 3.8, 82)
    t.line("trumpets", 64, "D5:4 | Bb5:4 | F5:2 C6:2 | Bb5:4 | D5:2 G5:2 | C6:4 | C6:2 Eb5:2 | A5:3 r:1", 84)
    t.line("strings", 56, "D6:4 | G5:4 | A5:4 | Bb5:4 | D6:4 | C6:4 | C6:2 Ab5:2 | A5:3 r:1", 80)
    return t


def holes():
    """Level 5. D minor, very slow: a piano in an enormous room, tones that sink for ever, and a clock that is running down."""
    t = Track("14-level-black-holes", 64, 40, echo=6.0, dark=3500, seed=5)
    t.voice("piano", 0, -24, -0.1, 0.5, 0.25, high=6000)
    t.voice("celesta", 8, -33, 0.35, 0.6, 0.5, high=7000)
    t.voice("cello", 42, -24, 0.1, 0.5, swell=35, high=3500)
    t.voice("strings", 49, -28, -0.15, 0.5, swell=8, high=4000)
    t.voice("choir", 52, -29, 0.1, 0.6, high=3000)
    t.voice("bass", 43, -27, 0, 0.3, swell=5, high=900)
    t.voice("heart", 116, -29, 0, 0.35, low=35, high=400)
    t.voice("clock", 115, -37, 0.3, 0.6, 0.3, low=400, high=5000)
    A = [("D2", "D3 A3 F4 A4 E5"), ("Bb1", "D3 A3 D4 F4 A4"), ("Eb2", "Eb3 Bb3 D4 F4 A4"), ("C2", "Eb3 G3 Eb4 G4 D5")]
    B = [("Bb1", "D3 F3 C4 D4 A4"), ("G1", "D3 G3 D4 F4 Bb4"), ("Eb2", "Eb3 Bb3 C#4 F4 A4"), ("A1", "E3 G3 C#4 F4 Bb4")]
    #   eight bars each: piano alone, cello, choir and strings, piano and cello, thinning out
    plan = [A, A, B, A, B]
    pads = []
    for part, row in enumerate(plan):
        for i, (low, keys) in enumerate(row):
            bar = part * 8 + i * 2
            pads.append((bar * 4, 8, " ".join(keys.split()[1:4])))
            t.note("bass", bar * 4, pitch(low) + (12 if pitch(low) < 33 else 0), 7.6, 66)
            t.note("piano", bar * 4, low, 7.5, 62)
            row_of = keys.split()
            for b in (0, 1):                                                                    # triplets that thin out
                for k, at in enumerate((0, 2 / 3, 4 / 3, 2, 8 / 3) if part in (1, 2, 3) else (0, 4 / 3, 8 / 3)):
                    key = row_of[(k + (2 * b if part != 0 else b)) % 5]
                    t.note("piano", (bar + b) * 4 + at + (0 if b or k else 0.02), key, 3, 56 - 5 * k)
            if part in (2, 4):
                for key in keys.split()[2:]:
                    t.note("choir", bar * 4, pitch(key), 7.7, 56)
                for k, key in enumerate(keys.split()[1:4]):
                    t.note("strings", bar * 4, pitch(key), 7.7, 52)
            for k in range(3):
                t.note("celesta", bar * 4 + 4 + k * 4 / 3, pitch(row_of[4 - k]) + 12, 2, 50 - 6 * k)
        if part:
            for bar in range(part * 8, part * 8 + 8):
                t.note("heart", bar * 4, 40, 1, 78)
                t.note("heart", bar * 4 + 0.6, 38, 1, 56)
    t.pad(pads, -27.5, bright=3, attack=2.5, wet=0.5, high=2200)
    t.falling(5, -33, wet=0.4, high=2500)
    for part in range(5):                                                                       # every eight bars it slows down again
        at, gap = 0.0, 0.5
        while at < 31:
            t.note("clock", part * 32 + at, 79 if gap < 1 else 76, 0.2, 58)
            at, gap = at + gap, gap * 1.13
    tune = "D3:2 A3:2 E4:3 F4:1 | D4:2 A3:2 F3:3 r:1 | Eb3:2 Bb3:2 F4:4 | Eb4:2 C4:2 D4:3 r:1"
    t.line("cello", 8, tune, 74)
    t.line("piano", 16, "r:4 D5:1 A5:1 F5:2 | r:4 F5:1 D5:1 Bb4:2 | r:4 Eb5:1 Bb5:1 F5:2 | r:4 E5:1 C#5:1 A4:2", 60)
    t.line("cello", 24, tune, 74)
    t.line("strings", 24, "F4:8 | F4:8 | Bb4:8 | G4:7 r:1", 54)
    t.line("piano", 24, "r:4 A5:1 E5:1 D5:2 | r:8 | r:4 A5:1 F5:1 Eb5:2 | r:8", 56)
    t.line("cello", 32, "r:8 | Bb3:2 D4:2 A3:4 | r:8 | C#4:3 Bb3:1 A3:3 r:1", 62)
    return t


def comet():
    """The boss of level 1. Home's key turned to D minor and half as fast again: racing strings, brass and war drums. In the middle
    Home's own tune comes through, which is what there is to lose."""
    t = Track("15-boss-comet", 126, 72, echo=2.6, dark=4200, seed=6, loud=BOSS)
    t.voice("racing", 45, -25, 0.3, 0.25, 0.1, high=7000)
    t.voice("chug", 48, -25, -0.3, 0.2, high=5000)
    t.voice("bass", 38, -22, 0, 0.05, high=1400)
    t.voice("brass", 61, -21, -0.1, 0.35, swell=10, high=5000)
    t.voice("horns", 60, -22.5, 0.2, 0.45, swell=10, high=3500)
    t.voice("low brass", 57, -25, -0.2, 0.35, high=2500)
    t.voice("strings", 48, -24, 0.15, 0.45, swell=15, high=7000)
    t.voice("choir", 52, -26, 0, 0.55, high=4500)
    t.voice("flute", 73, -23, 0.1, 0.5, 0.2, swell=50, high=7000)
    t.voice("bells", 14, -31, 0.35, 0.6, 0.2, high=6000)
    t.voice("timpani", 47, -24, 0.1, 0.3, high=3000)
    t.voice("taiko", 116, -23, -0.1, 0.3, high=2500)
    t.voice("kit", 16, -23.5, 0, 0.18, drums=True, high=9000)
    A = [("D2", "D4 F4 A4"), ("Bb1", "D4 F4 Bb4"), ("F2", "C4 F4 A4"), ("C2", "C4 E4 G4"),
         ("D2", "D4 F4 A4"), ("Bb1", "D4 F4 Bb4"), ("G1", "D4 G4 Bb4"), ("A1", "C#4 E4 A4")]
    B = [("Bb1", "D4 F4 Bb4"), ("C2", "E4 G4 C5"), ("D2", "F4 A4 D5"), ("F2", "F4 A4 C5"),
         ("G1", "D4 G4 Bb4"), ("Bb1", "D4 F4 Bb4"), ("A1", "D4 E4 A4"), ("A1", "C#4 E4 A4")]
    calm = [("D2", "D4 F#4 A4"), ("D2", "E4 G#4 B4"), ("G1", "D4 G4 B4"), ("D2", "D4 F#4 A4"),
            ("Bb1", "D4 F4 Bb4"), ("Bb1", "D4 F4 Bb4"), ("A1", "D4 E4 A4"), ("A1", "C#4 E4 A4")]
    still = [("D2", "D4 F4 A4")] * 4 + [("Bb1", "D4 F4 Bb4")] * 2 + [("A1", "D4 E4 A4"), ("A1", "C#4 E4 A4")]
    #        sighting it, engines on, tune, tune again, reaching out, what there is to lose, gathering, tune with choir, last push
    plan = [still, A, A, A, B, calm, still, A, B]
    pads = []
    for part, row in enumerate(plan):
        bars = range(part * 8, part * 8 + 8)
        for i, (low, keys) in enumerate(row):
            bar, root, notes = bars[i], pitch(low), keys.split()
            pads.append((bar * 4, 4, keys))
            if part == 5:
                t.note("bass", bar * 4, root + 12, 3.6, 60)
            else:
                for k in range(8):                                                              # a gallop underneath
                    if part or i >= 4:
                        t.note("bass", bar * 4 + k / 2, root + (12 if k in (3, 6) else 0), 0.4, 88 if k in (0, 3, 6) else 66)
                for k in range(16):
                    t.note("racing", bar * 4 + k / 4, pitch(notes[(0, 1, 2, 1)[k % 4]]) + (12 if k % 8 > 3 else 0), 0.3, 84 if k in (0, 3, 6, 8, 11, 14) else 54)
                for k in (0, 0.75, 1.5, 2, 2.75, 3.5) if part else ():
                    for key in notes[:2]:
                        t.note("chug", bar * 4 + k - 0.12, pitch(key) - 12, 0.45, 78)       # early, as bows are slow to speak
            if part in (3, 4, 7, 8):
                for key in (root, root + 12):
                    t.note("low brass", bar * 4, key + (12 if root < 33 else 0), 3.5, 76)
            if part in (4, 7, 8):
                for key in notes:
                    t.note("choir", bar * 4, pitch(key) + (12 if part > 4 else 0), 3.8, 80)
        if part in (1, 2, 3, 4, 7, 8):
            t.beatbox("kit", bars, {KICK: "x     o x     o ", SNARE: "    x       x  .", HAT: "o . o . o . o . "})
            t.beatbox("kit", bars[-1:], {LOWTOM: "        x x x x ", TOM: "         o o o o"})
            for bar in bars:
                for at, force in ((0, 92), (1.5, 70), (2.5, 78), (3.5, 60)):
                    t.note("taiko", bar * 4 + at, 45, 0.5, force)
            t.note("kit", part * 32, 49, 2, 84)                                                 # a crash to begin with
        for i in range(8) if part in (0, 6) else ():                                            # drums that come closer
            for k in range(4 if i < 4 else 8):
                t.note("timpani", bars[i] * 4 + k * (1 if i < 4 else 0.5), "D2" if i < 6 else "A2", 0.6, 46 + 5 * i + (12 if k % 4 == 0 else 0))
        if part == 6:
            for k in range(32):
                t.note("kit", bars[6] * 4 + k / 4, SNARE, 0.2, 34 + 1.7 * k)
    for part in (5,):
        for bar in range(part * 8, part * 8 + 8):                                               # only a heartbeat is left
            t.note("taiko", bar * 4, 40, 0.8, 66)
            t.note("taiko", bar * 4 + 0.5, 38, 0.8, 48)
    t.pad(pads, -28, bright=5, attack=0.5, wet=0.4, high=3500)
    t.falling(36, -32, wet=0.4, high=5000)
    t.wind(-37, 900, 5000, wet=0.3)
    tune = ("D4:1 A4:1 E5:2 | F5:1.5 E5:.5 D5:2 | C5:1 A4:1 F5:2 | E5:3 r:1 | D4:1 A4:1 F5:2 | G5:1 F5:1 D5:2 | "
            "Bb4:1 D5:1 G5:1.5 F5:.5 | E5:2 C#5:2")
    reach = "D5:2 F5:2 | E5:2 G5:2 | F5:2 A5:2 | C6:3 A5:1 | Bb5:2 G5:2 | F5:2 D5:2 | E5:3 D5:1 | C#5:3 r:1"
    t.line("horns", 8, "D4:1 A4:1 E5:2 | r:4 | r:4 | r:2 C4:1 E4:1 | D4:1 A4:1 F5:2 | r:4 | r:4 | A3:1 E4:1 A4:2", 84)
    for part in (2, 3, 7):
        t.line("brass", part * 8, tune, 96)
        t.line("horns", part * 8, tune, 84, up=-12)
    t.line("strings", 24, "A5:4 | Bb5:4 | A5:2 C6:2 | G5:4 | F5:2 A5:2 | Bb5:4 | D6:2 Bb5:2 | A5:3 r:1", 78)
    t.line("strings", 56, "A5:4 | D5:2 F5:2 | A5:4 | G5:2 C6:2 | A5:2 D6:2 | D6:4 | Bb5:2 G5:2 | A5:3 r:1", 80)
    for part in (4, 8):
        t.line("horns", part * 8, reach, 90, up=-12)
        t.line("strings", part * 8, reach, 84)
    t.line("brass", 64, "F4:4 | G4:4 | A4:4 | A4:4 | G4:4 | F4:4 | E4:4 | E4:3 r:1", 84)
    t.line("flute", 40, "D4:1 A4:1 E5:2 | E5:1 D5:1 B4:2 | B4:1 D5:1 F#5:2 | E5:1 D5:1 A4:2 | D5:2 F5:2 | r:4 | r:4 | r:4", 82)      # Home's tune, and then the comet's shadow
    t.line("horns", 44, "r:4 | Bb3:2 D4:2 | E4:4 | C#4:4", 70)
    for bar in (0, 2, 4, 6, 48, 50, 52, 54):                                                    # the alarm
        for at, key in ((0, "D5"), (0.75, "A5")):
            t.note("bells", bar * 4 + at, key, 2, 74)
    return t


TRACKS = {"comet": comet, "home": home, "rust": rust, "mothership": mothership, "roswell": roswell, "hive": hive, "queen": queen, "holes": holes}

if __name__ == "__main__":
    for name in sys.argv[1:] or TRACKS:
        print(TRACKS[name]().finish())
