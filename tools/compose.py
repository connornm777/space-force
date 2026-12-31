"""Makes the music of the levels and of the comet in music/: python tools/compose.py [track ...]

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
        self.voices, self.waves = {}, []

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

    def add(self, wave, level, pan=0.0, wet=0.25, delay=0.0, low=30, high=16000, wobble=0.0):
        """Put a sound in the mix."""
        wave = shape(wave, band(low, high))
        wave *= 10 ** ((level - loudness(wave)) / 20)
        if wobble:                                              # an amplifier's tremolo, a whole number of times per loop
            turns = round(self.n / RATE * wobble)
            wave *= 1 + 0.35 * np.sin(2 * np.pi * turns * np.arange(self.n) / self.n)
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

    def theremin(self, bar, text, level, **mix):
        """One gliding, trembling voice."""
        t = np.arange(self.n) / RATE
        want, loud = np.full(self.n, np.nan), np.zeros(self.n)
        beat = bar * 4
        for word in text.replace("|", " ").split():
            key, length = word.split(":")
            a, b = int(beat * self.beat * RATE), int((beat + float(length)) * self.beat * RATE)
            if key != "r":
                want[a:b], loud[a:b] = pitch(key), 1
            beat += float(length)
        good = np.flatnonzero(~np.isnan(want))
        want = want[good[np.clip(np.searchsorted(good, np.arange(self.n)), 0, len(good) - 1)]]
        def smooth(x, seconds):
            return shape(x, lambda f: np.exp(-(f * seconds * 2) ** 2))
        glide, loud = smooth(want, 0.09), np.clip(smooth(loud, 0.15), 0, 1)
        phase = 2 * np.pi * np.cumsum(hertz(glide + 0.28 * np.sin(2 * np.pi * 5.3 * t))) / RATE
        wave = loud * (np.sin(phase) + 0.22 * np.sin(2 * phase) + 0.07 * np.sin(3 * phase))
        self.add(np.stack([wave, wave]), level, **mix)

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
    """Level 1. D major, easy-going: a guitar, a flute and a horn under a big sky."""
    t = Track("10-level-home", 84, 48, echo=2.8, seed=1)
    t.voice("guitar", 24, -25, -0.25, 0.22, 0.10)
    t.voice("keys", 4, -28, 0.3, 0.25, 0.25, high=5000)
    t.voice("bass", 32, -25, 0, 0.05, high=1800)
    t.voice("flute", 73, -23.5, 0.1, 0.4, 0.2, swell=50, high=7000)
    t.voice("horn", 60, -25, -0.15, 0.5, swell=20)
    t.voice("strings", 48, -27, 0.1, 0.45, swell=10, high=6000)
    t.voice("stars", 9, -34, 0.4, 0.6, 0.5)
    t.voice("kit", 40, -27, 0, 0.12, drums=True, high=9000)
    A = ["D3 A3 E4 F#4", "D3 B3 E4 G#4", "G2 D3 B3 F#4", "D3 A3 D4 F#4", "B2 F#3 A3 D4", "F#2 C#3 A3 E4", "G2 D3 B3 D4", "A2 E3 A3 D4"]
    B = ["G2 D3 B3 F#4", "A2 E3 C#4 E4", "F#2 C#3 A3 E4", "B2 F#3 A3 D4", "E2 B2 G3 D4", "A2 E3 G3 C#4", "D3 A3 E4 F#4", "D3 A3 D4 F#4"]
    low = {"A": "D2 D2 G1 D2 B1 F#1 G1 A1", "B": "G1 A1 F#1 B1 E1 A1 D2 D2"}
    plan = "AAABBA"
    for part, form in enumerate(plan):
        first, chords = part * 8, A if form == "A" else B
        bars = range(first, first + 8)
        picked(t, "guitar", bars, chords, (0, 1, 2, 3, 2, 1, 3, 2), 62 if part != 4 else 50)
        t.pad([(b * 4, 4, " ".join(c.split()[1:])) for b, c in zip(bars, chords)], -29.5, bright=3, wet=0.4, high=3500) if part == 0 else None
        if part:
            for b, key in zip(bars, low[form].split()):
                t.note("bass", b * 4, key, 2.3, 78)
                if part != 4:
                    t.note("bass", b * 4 + 2.5, key, 0.9, 62)
                    t.note("bass", b * 4 + 3.5, pitch(key) + 7, 0.45, 52)
        if part in (1, 2, 3, 5):
            t.beatbox("kit", bars, {KICK: "o.....o.........".replace(".", " "), SNARE: "    .       .  .", HAT: ". . o . . . o . "})
            for b, c in zip(bars, chords):                      # electric piano between the beats
                for key in c.split()[1:]:
                    t.note("keys", b * 4 + 1.5, pitch(key) + 12 if pitch(key) < 57 else key, 1.2, 50)
    t.pad([(b * 4, 4, " ".join((A if plan[b // 8] == "A" else B)[b % 8].split()[1:])) for b in range(8, 48)], -30.5, bright=2.5, wet=0.4, high=3000)
    tune = ("D4:1 A4:1 E5:2 | E5:1 D5:1 B4:2 | B4:1 D5:1 F#5:2 | E5:1 D5:1 A4:2 | D5:1 F#5:1 A5:2 | E5:1.5 C#5:.5 A4:2 | "
            "B4:1 D5:1 G5:1.5 F#5:.5 | E5:3 r:1")
    t.line("flute", 8, tune, 78)
    t.line("flute", 16, "r:4 | r:2 G#4:1 B4:1 | F#5:3 r:1 | r:4 | r:2 F#5:1 D5:1 | C#5:3 r:1 | r:4 | D5:1 C#5:1 A4:1 r:1", 66)
    t.line("horn", 16, "D3:1 A3:1 E4:2 | E4:1 D4:1 B3:2 | B3:1 D4:1 F#4:2 | E4:1 D4:1 A3:2 | D4:1 F#4:1 A4:2 | E4:1.5 C#4:.5 A3:2 | "
                       "B3:1 D4:1 G4:1.5 F#4:.5 | E4:3 r:1", 70)
    t.line("strings", 24, "B4:3 D5:1 | C#5:2 E5:2 | A5:3 F#5:1 | D5:4 | G5:2 F#5:1 E5:1 | C#5:2 E5:2 | F#5:4 | A5:3 r:1", 72)
    t.line("strings", 24, "D4:4 | A4:4 | C#5:4 | A4:4 | B4:4 | G4:4 | A4:4 | D5:3 r:1", 58)
    t.line("horn", 32, "D4:2 A4:2 | E5:4 | r:4 | D5:2 A4:2 | B4:4 | r:4 | F#4:2 E4:2 | D4:4", 60)
    t.line("flute", 40, tune.replace("E5:3 r:1", "E5:2 A4:1 r:1"), 72)
    t.line("strings", 40, "F#4:4 | G#4:4 | F#4:4 | F#4:4 | F#4:4 | E4:4 | D4:4 | E4:3 r:1", 50)
    for bar, keys in ((1, "B5 E6"), (3, "F#5 D6"), (5, "E6 A5"), (7, "A5 D6"), (15, "E6 A6"), (23, "E6 A6"), (33, "F#6 D6 A5"), (35, "E6 D6 A5"),
                      (37, "D6 B5 G5"), (39, "A5 E6 A6"), (47, "A5 E6")):
        for i, key in enumerate(keys.split()):
            t.note("stars", bar * 4 + 1 + i * 0.75, key, 2, 55)
    return t


def rust():
    """Level 2. C minor, dusty: a lonely electric guitar over a slow engine, and something huge drifting by in the middle."""
    t = Track("11-level-rust-and-anvil", 100, 60, echo=2.6, dark=3800, seed=2)
    t.voice("guitar", 26, -23, -0.15, 0.35, 0.4, wobble=4.2, high=3500)
    t.voice("muted", 28, -31, 0.35, 0.12, 0.2, high=4000)
    t.voice("bass", 33, -24, 0, 0.05, high=1500)
    t.voice("cellos", 42, -26, -0.3, 0.4, swell=20, high=4000)
    t.voice("strings", 48, -28.5, 0.2, 0.5, swell=8, high=4500)
    t.voice("organ", 19, -29, 0.1, 0.5, high=2500)
    t.voice("choir", 52, -29, -0.1, 0.6, high=3500)
    t.voice("bell", 14, -36, 0.45, 0.7, 0.3, high=5000)
    t.voice("kit", 0, -26, 0, 0.18, drums=True, high=6500)
    chords = [("C2", "C4 Eb4 G4"), ("Db2", "C4 F4 Ab4"), ("Bb1", "Db4 F4 Bb4"), ("C2", "C4 D4 G4")]
    other = [("Ab1", "C4 Eb4 G4"), ("Eb2", "Bb3 Eb4 G4"), ("F2", "C4 F4 Ab4"), ("G1", "B3 D4 G4")]
    drift = [("C2", "G3 C4 Eb4 G4", "C5 Eb5 G5"), ("Ab1", "Ab3 B3 Eb4 Ab4", "B4 Eb5 Ab5"), ("E1", "G3 B3 E4 G4", "B4 E5 G5")]      # the mothership's three chords
    #   bars 0-7 opening, 8-15 tune, 16-23 other side, 24-35 drifting, 36-43 tune with cellos, 44-51 other side, 52-59 winding down
    plan = [(0, chords), (8, chords), (16, other), (36, chords), (44, other), (52, chords)]
    pads = []
    for first, row in plan:
        for i, (low, keys) in enumerate(row):
            bar = first + 2 * i
            pads.append((bar * 4, 8, keys))
            root = pitch(low)
            if first:
                for b in (bar, bar + 1):
                    for at, up, long, force in ((0, 0, 1.4, 82), (1.5, 0, 0.45, 60), (2.5, 12, 0.45, 56), (3, 7, 0.9, 64)):
                        t.note("bass", b * 4 + at, root + up, long, force)
            else:
                t.note("bass", bar * 4, root, 6, 70)
            for b in (bar, bar + 1):
                for i8 in range(8):
                    t.note("muted", b * 4 + i8 * 0.5, root + 24 + (0, 0, 7, 0, 0, 10, 7, 0)[i8], 0.3, 64 if i8 in (0, 5) else 46)
    for i in range(6):
        low, keys, high = drift[i % 3]
        bar = 24 + 2 * i
        pads.append((bar * 4, 8, keys))
        t.note("bass", bar * 4, pitch(low) if low != "E1" else pitch("E2"), 7, 62)
        for key in keys.split():
            t.note("organ", bar * 4, key, 7.8, 60)
        if i >= 3:
            for key in high.split():
                t.note("choir", bar * 4, key, 7.6, 58)
    t.pad(pads, -28.5, bright=3, wet=0.4, high=2600)
    beat = {KICK: "x         o     ", STICK: "        o       ", SHAKER: ". . o . . . o . "}
    t.beatbox("kit", [*range(8, 24), *range(36, 56)], beat)
    t.beatbox("kit", range(24, 36), {KICK: "o               "})
    t.beatbox("kit", [15, 23, 43, 51], {LOWTOM: "            o . ", TOM: "          .     "})
    for bar in (2, 6, 10, 14, 18, 22, 38, 42, 46, 50, 54, 58):                                # a hammer somewhere far away
        first, second = ("C5", "Ab4") if bar in (2, 10, 38, 54) else ("D5", "G4") if bar in (22, 50) else ("C5", "G4")
        t.note("bell", bar * 4 + 3, first, 2, 60)
        t.note("bell", bar * 4 + 3.5, second, 2, 44)
    tune = ("C4:1 G4:1 D5:5 r:1 | Db4:1 Ab4:1 Eb5:4 Db5:1 C5:1 | Bb3:1 F4:1 C5:4 Bb4:1 Ab4:1 | G4:3 Eb4:1 C4:3 r:1")
    side = ("Eb5:3 D5:1 C5:2 G4:2 | Bb4:3 C5:1 G4:4 | Ab4:2 C5:2 F5:3 Eb5:1 | D5:4 B4:2 G4:1 r:1")
    t.line("guitar", 0, "r:4 G4:.5 C5:.5 D5:3 | r:4 Ab4:.5 C5:.5 Eb5:3 | r:4 F4:.5 Bb4:.5 C5:3 | r:4 G4:.5 Eb4:.5 C4:3", 62)
    t.line("guitar", 8, tune, 80)
    t.line("guitar", 16, side, 78)
    t.line("strings", 16, "G4:8 | G4:8 | Ab4:8 | G4:7 r:1", 56)
    t.line("cellos", 26, "Eb3:4 B2:4 | r:8 | C3:2 G3:2 D4:3 C4:1 | Ab3:2 Eb3:2 Bb3:4 | E3:2 B3:2 F#4:3 r:1", 66)
    t.line("cellos", 36, tune, 72, up=-12)
    t.line("guitar", 36, "r:6 G4:.5 C5:.5 Eb5:1 | r:6 Ab4:.5 Db5:.5 F5:1 | r:6 F4:.5 Bb4:.5 Db5:1 | r:4 C5:1 D5:1 G5:2", 60)
    t.line("guitar", 44, side, 78)
    t.line("cellos", 44, "C3:4 Eb3:4 | Bb2:4 Eb3:4 | F3:4 Ab3:4 | G3:7 r:1", 58)
    t.line("guitar", 52, "C4:1 G4:1 D5:6 | r:8 | Bb3:1 F4:1 C5:6 | r:4 G4:4", 66)
    t.line("strings", 52, "Eb4:8 | F4:8 | F4:8 | G4:7 r:1", 50)
    return t


def roswell():
    """Level 3. E minor with a lazy swing: a farm at night, crickets, and somebody whistling up there."""
    t = Track("12-level-roswell", 100, 56, swing=1 / 6, echo=2.2, seed=3)
    t.voice("vibes", 11, -25, 0.25, 0.3, 0.12)
    t.voice("bass", 32, -23, 0, 0.06, high=2200)
    t.voice("guitar", 25, -28, -0.35, 0.2, 0.05, high=7000)
    t.voice("harmonica", 22, -26, -0.1, 0.4, 0.15, swell=50, high=4200)
    t.voice("kit", 40, -27.5, 0.05, 0.12, drums=True, high=9000)
    t.voice("wood", 12, -31, 0.4, 0.25, 0.2, high=6000)
    A = [("E2", "B1", "G3 B3 D4 F#4"), ("E2", "G2", "G3 B3 D4 E4"), ("G2", "D2", "G3 Bb3 D4 A4"), ("G2", "F#2", "G3 Bb3 D4 F4"),
         ("E2", "B1", "G3 B3 D4 F#4"), ("E2", "D2", "G3 B3 D4 E4"), ("Bb1", "F2", "F3 Bb3 D4 A4"), ("B1", "F#2", "F#3 A3 D#4 A4")]
    B = [("A1", "E2", "G3 C4 E4 B4"), ("A1", "C2", "G3 C4 E4 A4"), ("E2", "B1", "G3 B3 D4 F#4"), ("E2", "G2", "G3 B3 D4 E4"),
         ("F2", "C2", "F3 A3 C4 E4"), ("F2", "A2", "F3 A3 C4 F4"), ("B1", "F#2", "F#3 A3 C4 D#4"), ("B1", "D#2", "F#3 A3 B3 D#4")]
    plan = [A, A, A, B, A, B, A]
    pads = []
    for part, row in enumerate(plan):
        for i, (one, three, keys) in enumerate(row):
            bar = part * 8 + i
            pads.append((bar * 4, 4, keys))
            t.note("bass", bar * 4, one, 1.6, 82)
            t.note("bass", bar * 4 + 2, three, 1.3, 72)
            if part not in (0, 4):
                t.note("bass", bar * 4 + 3.5, pitch(row[(i + 1) % 8][0]) + (1 if i % 2 else -1), 0.4, 54)       # leans into the next bar
            if part:
                for at, long in ((1, 0.35), (3, 0.35)) if part != 4 else ((0, 3.5),):
                    for k, key in enumerate(keys.split()):
                        t.note("guitar", bar * 4 + at + k * 0.03, key, long, 58)
        bars = range(part * 8, part * 8 + 8)
        if part in (1, 2, 3, 5):
            t.beatbox("kit", bars, {KICK: "o       .       ", RIDE: "o   . . o   . . ", SNARE: "    .       .   "})
        elif part in (4, 6):
            t.beatbox("kit", bars, {RIDE: ".   .   .   . . "})
    t.pad(pads, -31, bright=2.5, wet=0.45, high=2600)
    tune = ("E4:1 B4:1 F#5:2 | E5:1 B4:1.5 G4:.5 E4:1 | D5:1 Bb4:.5 A4:.5 G4:2 | r:1 G4:.5 Bb4:.5 D5:1 F5:1 | "
            "E5:1 B4:1 F#5:2 | G5:1 F#5:.5 E5:.5 B4:2 | D5:1.5 Bb4:.5 F4:2 | D#5:1 B4:1 A4:.5 F#4:1.5")
    t.line("vibes", 0, "r:2 F#5:1 B4:1 | r:4 | r:2 D5:1 Bb4:1 | r:4 | r:2 F#5:1 E5:1 | r:4 | r:2 A4:1 D5:1 | D#5:1 A4:3", 58)
    t.line("vibes", 8, tune, 74)
    t.line("harmonica", 16, tune.replace("F#5:2 | E5:1 B4:1.5 G4:.5 E4:1", "F#5:2 | E5:1 B4:3"), 72)
    t.line("vibes", 16, "r:2.5 D5:.5 F#5:1 | r:4 | r:2.5 D5:.5 G5:1 | r:4 | r:2.5 D5:.5 B5:1 | r:4 | r:2.5 F5:.5 D5:1 | r:4", 52)
    t.line("vibes", 24, "C5:1.5 B4:.5 A4:2 | E5:3 r:1 | D5:1.5 B4:.5 G4:2 | B4:3 r:1 | A4:1.5 C5:.5 E5:2 | F5:2 E5:1 C5:1 | D#5:2 C5:1 A4:1 | B4:3 r:1", 70)
    t.theremin(32, "E5:4 | B5:3 r:1 | D5:4 | G5:3 r:1 | E5:4 | F#5:2 G5:2 | F5:4 | D#5:3 r:1", -26, pan=0.15, wet=0.7, delay=0.2, high=5000)
    t.line("harmonica", 40, "C5:1.5 B4:.5 A4:2 | E5:3 r:1 | D5:1.5 B4:.5 G4:2 | B4:3 r:1 | A4:1.5 C5:.5 E5:2 | F5:2 E5:1 C5:1 | D#5:2 C5:1 A4:1 | B4:3 r:1", 70)
    t.line("vibes", 48, tune, 62)
    for bar in range(8, 48):                                                                    # tiptoes
        if bar % 4 == 3 and bar // 8 != 4:
            for i, key in enumerate(("B4", "G4", "E4")):
                t.note("wood", bar * 4 + 2 + i * 0.5, key, 0.3, 56)
    t.crickets(-42, wet=0.2)
    return t


def hive():
    """Level 4. G minor, warm and dry: strings plucked over a drone and hand drums, a reed, and now and then small legs."""
    t = Track("13-level-the-hive", 88, 48, echo=2.6, dark=5000, seed=4)
    t.voice("oud", 24, -25, -0.2, 0.2, 0.12, high=6000)
    t.voice("santur", 15, -29, 0.35, 0.35, 0.25, high=8000)
    t.voice("reed", 69, -24, 0.05, 0.45, 0.12, swell=45, high=5000)
    t.voice("horns", 60, -27, -0.2, 0.55, swell=10, high=2500)
    t.voice("strings", 48, -29, 0.15, 0.5, swell=8, high=4000)
    t.voice("bass", 32, -25, 0, 0.08, high=1500)
    t.voice("drums", 48, -26, 0, 0.2, drums=True, high=6000)
    t.voice("shakers", 0, -35.5, -0.3, 0.2, drums=True, high=9000)
    t.voice("legs", 115, -38, 0.0, 0.4, 0.3, low=500, high=7000)
    A = [("G2", "G3 Bb3 D4 G4"), ("G2", "G3 A3 D4 G4"), ("Ab2", "Ab3 C4 Eb4 G4"), ("G2", "G3 Bb3 D4 G4"),
         ("G2", "G3 Bb3 D4 A4"), ("C2", "G3 C4 Eb4 G4"), ("Ab2", "Ab3 C4 Eb4 Ab4"), ("D2", "A3 C4 F#4 A4")]
    B = [("Eb2", "G3 Bb3 Eb4 G4"), ("F2", "A3 C4 F4 A4"), ("G2", "Bb3 D4 G4 Bb4"), ("G2", "A3 D4 G4 A4"),
         ("Eb2", "G3 Bb3 Eb4 Bb4"), ("F2", "A3 C4 F4 C5"), ("C2", "G3 C4 Eb4 G4"), ("D2", "A3 C4 F#4 A4")]
    plan = [A, A, B, A, B, A]
    pads = []
    for part, row in enumerate(plan):
        bars = range(part * 8, part * 8 + 8)
        for bar, (low, keys) in zip(bars, row):
            pads.append((bar * 4, 4, keys))
            if part:
                t.note("bass", bar * 4, low, 1.4, 80)
                t.note("bass", bar * 4 + 1.5, low, 0.9, 58)
                t.note("bass", bar * 4 + 3, pitch(low) + 7, 0.8, 62)
        order = (0, 2, 3, 2, 1, 2, 3, 1) if part % 2 else (0, None, 2, 3, None, 2, 1, None)
        picked(t, "oud", bars, [k for _, k in row], order, 66, length=0.9)
        if part in (2, 4):
            picked(t, "santur", bars, [" ".join(k.split()) for _, k in row], (3, 2, 1, 2) * 4, 48, each=0.25, length=0.8)
        if part:
            t.beatbox("drums", bars, {LOWTOM: "x     o   x     ", TOM: "   .    o    . o" if part != 3 else "        o       "})
            t.beatbox("shakers", bars, {SHAKER: ". . o . . . o ..", TAMB: "            .   "})
        else:
            t.beatbox("drums", bars, {LOWTOM: "o         .     "})
    t.pad(pads, -30, bright=2.5, wet=0.4, high=2400)
    t.pad([(b * 4, 16, "G2 D3") for b in range(0, 48, 4) if plan[b // 8] is A], -31, bright=5, attack=2.5, wet=0.3, high=1200)
    t.wind(-40, 300, 1100, wet=0.2)
    tune = ("G3:1 D4:1 A4:2 | G4:.5 A4:.5 Bb4:1 A4:.5 G4:.5 D4:1 | Eb4:1 C5:2 Bb4:.5 Ab4:.5 | G4:3 r:1 | "
            "G4:1 Bb4:1 D5:2 | Eb5:1 D5:.5 C5:.5 G4:2 | Ab4:1 C5:1 Bb4:1 Ab4:1 | F#4:1.5 G4:.5 D4:1 r:1")
    t.line("reed", 8, tune, 76)
    t.line("horns", 16, "G3:1.5 Bb3:.5 Eb4:2 | F4:3 C4:1 | D4:1.5 G3:.5 D4:2 | A4:3 r:1 | G4:1.5 Eb4:.5 Bb3:2 | C4:2 F4:2 | Eb4:2 D4:1 C4:1 | D4:3 r:1", 70)
    t.line("santur", 24, tune, 70, up=12)
    t.line("strings", 24, "D4:4 | D4:4 | Eb4:4 | D4:4 | D4:4 | Eb4:4 | Eb4:4 | D4:3 r:1", 54)
    t.line("reed", 32, "Bb4:2 G4:1 Eb4:1 | C5:3 A4:1 | D5:2 Bb4:1 G4:1 | A4:3 r:1 | Bb4:1 Eb5:2 D5:1 | C5:2 A4:2 | G4:1.5 Ab4:.5 G4:1 Eb4:1 | F#4:3 r:1", 74)
    t.line("horns", 32, "Eb3:4 | F3:4 | G3:4 | D3:3 r:1 | Eb3:4 | F3:4 | C4:4 | A3:3 r:1", 54)
    t.line("reed", 40, "G3:1 D4:1 A4:2 | r:4 | r:1 C5:2 Bb4:.5 Ab4:.5 | G4:3 r:1 | r:4 | Eb5:1 D5:.5 C5:.5 G4:2 | r:4 | F#4:1.5 G4:.5 D4:1 r:1", 66)
    for bar in (2, 6, 13, 19, 23, 27, 30, 37, 42, 46):                                          # something small, over there
        n = int(t.rng.integers(6, 11))
        for i in range(n):
            t.note("legs", bar * 4 + 2 + (i + 0.3 * t.rng.random()) * 0.11, int(t.rng.integers(76, 88)), 0.1, 40 + 25 * np.sin(np.pi * i / n))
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


TRACKS = {"comet": comet, "home": home, "rust": rust, "roswell": roswell, "hive": hive, "holes": holes}

if __name__ == "__main__":
    for name in sys.argv[1:] or TRACKS:
        print(TRACKS[name]().finish())
