"""The archangel: another hidden ship. Name a ship "archangel" in the hangar to fly it.

It looks the way old books describe angels: wheels within wheels, their rims full of eyes, around one burning eye.
It flies like the droplet and cannot be harmed either (see droplet.py), but it is enormous, and slower to turn and stop.
It smites things with lightning, see lightning.py, and can slip into another dimension, see dimension.py. It also has a part in how the game ends, see ending.py."""
import math

import numpy as np
import pygame

NAME = "archangel"
RADIUS = 60.0                      # of its outermost wheel
WHEELS = (                         # radius, width of the rim, eyes on it, spin, and how its axis tumbles
    (1.0, 0.13, 22, 0.35, (0.23, 0.0, 0.31)),
    (0.83, 0.12, 18, -0.5, (-0.31, 1.3, 0.22)),
    (0.66, 0.11, 14, 0.65, (0.27, 2.5, -0.36)),
    (0.49, 0.10, 10, -0.8, (-0.38, 3.9, 0.29)),
)
CORE = 0.25
STEPS = 48                         # pieces that each rim is drawn in
GOLD, SHADE, EDGE = (222, 176, 84), (92, 62, 34), (255, 232, 170)
glows = {}


def glow(r):
    """Soft light, brightest in the middle."""
    size = max(8, int(r))
    if size not in glows:
        glows.clear()
        x = np.linspace(-1, 1, 128)
        light = np.clip(1 - np.sqrt(x[:, None] ** 2 + x[None] ** 2), 0, 1) ** 1.8
        small = pygame.surfarray.make_surface((light[..., None] * np.array([120, 84, 40])).astype("uint8"))
        glows[size] = pygame.transform.smoothscale(small, (2 * size, 2 * size))
    return glows[size]


def plane(angle, time, tumble):
    """Two directions that span a wheel, seen from the front. The third number of each is towards the viewer."""
    speed, start, other = tumble
    a, b = start + time * speed, start * 1.7 + time * other
    u = np.array([math.cos(a), math.sin(a), 0.0])
    tilt = 0.95 * math.sin(b) + 0.35
    v = np.array([-math.sin(a) * math.cos(tilt), math.cos(a) * math.cos(tilt), math.sin(tilt)])
    c, s = math.cos(angle), math.sin(angle)
    return tuple(np.array([c * w[0] - s * w[1], s * w[0] + c * w[1], w[2]]) for w in (u, v))


def eye(surf, x, y, r, gaze, lid=1.0, iris=(70, 140, 215)):
    """Looks along `gaze`, a direction on the screen."""
    if r < 1.5:
        surf.fill((250, 246, 235), (x, y, 2, 2))
        return
    high = max(1.0, 0.68 * r * lid)
    pygame.draw.ellipse(surf, SHADE, (x - r * 1.2, y - high * 1.25, 2.4 * r, 2.5 * high))
    if lid < 0.25:
        return
    pygame.draw.ellipse(surf, (250, 246, 235), (x - r, y - high, 2 * r, 2 * high))
    ix, iy, ir = x + gaze[0] * r * 0.38, y + gaze[1] * high * 0.3, min(0.55 * r, high * 0.85)
    pygame.draw.circle(surf, iris, (ix, iy), ir)
    pygame.draw.circle(surf, (8, 8, 14), (ix, iy), ir * 0.52)
    pygame.draw.circle(surf, (255, 255, 255), (ix - ir * 0.35, iy - ir * 0.35), max(1, ir * 0.2))


def draw(surf, x, y, r, angle, time, target=None, burning=0.0):
    """Around the point (x, y) on the screen. `target` is the place there that all its eyes look at."""
    light = glow(r * (1.45 + 0.05 * math.sin(2 * time)))
    surf.blit(light, light.get_rect(center=(x, y)), special_flags=pygame.BLEND_ADD)

    def gaze(px, py):
        if target is None:
            return math.cos(0.7 * time), 0.4 * math.sin(1.1 * time)
        dx, dy = target[0] - px, target[1] - py
        far = max(math.hypot(dx, dy), 1e-6)
        return dx / far * min(1, far / 20), dy / far * min(1, far / 20)

    behind, front = [], []                       # (depth, what to draw), to draw the far halves first
    for k, (size, wide, count, spin, tumble) in enumerate(WHEELS):
        u, v = plane(angle, time, tumble)
        turns = np.linspace(0, 2 * math.pi, STEPS + 1)[:, None]
        ring = np.cos(turns) * u + np.sin(turns) * v
        outer, inner = ring * size * r, ring * (size - wide) * r
        spot = lambda p: (x + p[0], y - p[1])
        for m in range(STEPS):
            depth = float(ring[m, 2] + ring[m + 1, 2]) / 2
            near = 0.5 + 0.5 * depth
            color = tuple(int(a + (b - a) * near) for a, b in zip(SHADE, GOLD))
            shape = [spot(outer[m]), spot(outer[m + 1]), spot(inner[m + 1]), spot(inner[m])]
            (front if depth > 0 else behind).append((depth * size, 0, color, shape))
        for m in range(count):
            a = 2 * math.pi * m / count + spin * time
            p = (math.cos(a) * u + math.sin(a) * v)
            place = spot(p * (size - wide / 2) * r)
            blink = 0.1 if math.sin(0.9 * time + 2.4 * m + 5 * k) > 0.985 else 1.0
            (front if p[2] > 0 else behind).append((p[2] * size + 0.02, 1, blink, place, wide * r * (0.42 + 0.1 * p[2])))

    def show(things):
        for depth, kind, *rest in sorted(things, key=lambda t: t[0]):
            if kind:
                eye(surf, *rest[1], rest[2], gaze(*rest[1]), rest[0])
            else:
                pygame.draw.polygon(surf, rest[0], rest[1])
                pygame.draw.aaline(surf, EDGE, rest[1][0], rest[1][1])
                pygame.draw.aaline(surf, SHADE, rest[1][2], rest[1][3])

    show(behind)
    for n in range(24):                          # flames around the middle
        a = 2 * math.pi * n / 24 + 0.2 * time
        far = CORE * r * (1.35 + 0.18 * math.sin(5 * time + 2.6 * n) + 0.35 * burning)
        tip = x + far * math.cos(a), y + far * math.sin(a)
        sides = [(x + CORE * r * 0.95 * math.cos(a + d), y + CORE * r * 0.95 * math.sin(a + d)) for d in (-0.14, 0.14)]
        pygame.draw.polygon(surf, (255, 170, 60) if n % 2 else (255, 225, 130), [tip, *sides])
    pygame.draw.circle(surf, (255, 236, 180), (x, y), CORE * r)
    eye(surf, x, y, CORE * r * 0.86, gaze(x, y), iris=(215, 120, 40))
    show(front)
