"""Drawings of the cows, people and barns on a planet's surface."""
import math

import pygame

HIDE, SPOTS, SNOUT = (238, 234, 226), (62, 50, 46), (232, 160, 150)
SKIN, HAIR = (232, 190, 160), (80, 56, 40)
SHIRTS = ((210, 80, 70), (80, 130, 215), (225, 180, 70), (120, 185, 110))


def draw_cow(surf, at, legs, way=1):
    """`at` turns a place around the cow's belly (feet at -0.8) into pixels; `legs` is how far its legs have swung."""
    scale = max(1.0, math.dist(at(0, 0), at(1, 0)))
    p = lambda x, y: at(x * way, y)
    for k, x in enumerate((-0.75, -0.5, 0.45, 0.7)):
        pygame.draw.line(surf, HIDE if k % 2 else SPOTS, p(x, -0.2), p(x + 0.25 * math.sin(legs + 2.2 * k), -0.8), max(1, int(0.16 * scale)))
    pygame.draw.aaline(surf, HIDE, p(-0.95, 0.25), p(-1.2, -0.25))
    pygame.draw.polygon(surf, HIDE, [p(-0.95, -0.25), p(-1.0, 0.3), (p(-0.8, 0.45)), p(0.75, 0.45), p(0.9, 0.2), p(0.8, -0.25)])
    pygame.draw.polygon(surf, SPOTS, [p(-0.7, 0.45), p(-0.15, 0.45), p(-0.25, 0.05), p(-0.6, 0.1)])
    pygame.draw.polygon(surf, SPOTS, [p(0.15, 0.1), p(0.5, 0.2), p(0.45, -0.2), p(0.2, -0.2)])
    pygame.draw.polygon(surf, HIDE, [p(0.75, 0.3), p(0.85, 0.75), p(1.15, 0.75), p(1.3, 0.4), p(1.1, 0.2)])
    pygame.draw.circle(surf, SNOUT, p(1.25, 0.42), max(1, 0.16 * scale))
    pygame.draw.circle(surf, SPOTS, p(0.87, 0.78), max(1, 0.12 * scale))


def draw_person(surf, at, legs, way, shirt, panic, patch=False):
    """The feet are at -0.8. In a panic the arms are up. The patch is for a man who has lost an eye."""
    scale = max(1.0, math.dist(at(0, 0), at(1, 0)))
    line = max(1, int(0.18 * scale))
    p = lambda x, y: at(x * way, y)
    for k in (-1, 1):
        pygame.draw.line(surf, (60, 70, 110), p(0, 0), p(0.32 * math.sin(legs) * k, -0.8), line)
        hand = p(0.4 * k, 1.15 + 0.12 * math.sin(3 * legs + k)) if panic else p(0.3 * k, 0.05)
        pygame.draw.line(surf, SKIN, p(0, 0.55), hand, max(1, line - 1))
    pygame.draw.line(surf, SHIRTS[shirt % len(SHIRTS)], p(0, 0), p(0, 0.6), max(2, int(0.36 * scale)))
    pygame.draw.circle(surf, HAIR, p(-0.04, 0.95), max(1, 0.24 * scale))
    pygame.draw.circle(surf, SKIN, p(0.05, 0.88), max(1, 0.2 * scale))
    if patch and scale > 5:
        black = (12, 12, 16)
        pygame.draw.line(surf, black, p(-0.13, 1.03), p(0.22, 0.86), max(1, int(0.04 * scale)))
        pygame.draw.circle(surf, black, p(0.0, 0.92), max(1, 0.07 * scale))
        pygame.draw.circle(surf, (250, 250, 250), p(0.15, 0.92), max(1, 0.05 * scale))
        pygame.draw.circle(surf, black, p(0.16, 0.92), max(1, 0.025 * scale))
        pygame.draw.circle(surf, (120, 40, 40), p(0.09, 0.78), max(1, 0.04 * scale))


def draw_farmer(surf, at, legs, way, gun, kick):
    """In dungarees and a straw hat. `gun` is the way the shotgun points, seen from the feet, and `kick` jerks it back after a shot."""
    scale = max(1.0, math.dist(at(0, 0), at(1, 0)))
    line, straw = max(1, int(0.2 * scale)), (226, 190, 110)
    p = lambda x, y: at(x * way, y)
    for k in (-1, 1):
        pygame.draw.line(surf, (52, 74, 130), p(0, 0), p(0.36 * math.sin(legs) * k, -0.85), line)
    pygame.draw.line(surf, (200, 66, 58), at(0, 0), at(0, 0.62), max(2, int(0.42 * scale)))
    pygame.draw.line(surf, (52, 74, 130), at(0, -0.05), at(0, 0.36), max(2, int(0.42 * scale)))
    c, s = math.cos(gun), math.sin(gun)
    along = lambda d, h=0.0: at((d - kick) * c - h * s, 0.38 + (d - kick) * s + h * c)
    pygame.draw.line(surf, (110, 70, 40), along(-0.25, -0.06), along(0.35), max(2, int(0.17 * scale)))
    pygame.draw.line(surf, (150, 156, 168), along(0.3, 0.03), along(1.45, 0.03), max(2, int(0.12 * scale)))
    pygame.draw.line(surf, SKIN, at(0, 0.5), along(0.55), line)
    pygame.draw.circle(surf, SKIN, p(0.04, 0.9), max(1, 0.24 * scale))
    pygame.draw.circle(surf, (20, 16, 14), p(0.16, 0.92), max(1, 0.045 * scale))
    pygame.draw.polygon(surf, straw, [p(-0.55, 1.02), p(0.62, 1.02), p(0.5, 1.12), p(0.24, 1.12), p(0.2, 1.36), p(-0.18, 1.36), p(-0.22, 1.12), p(-0.45, 1.12)])
    pygame.draw.line(surf, (150, 60, 50), p(-0.21, 1.14), p(0.23, 1.14), max(1, int(0.07 * scale)))


def draw_gray(surf, at, legs, way, gun):
    """Small, thin, with a large head. `gun` is the way its gun points, seen from its own feet."""
    scale = max(1.0, math.dist(at(0, 0), at(1, 0)))
    line, skin, dark = max(1, int(0.13 * scale)), (164, 184, 170), (96, 112, 106)
    p = lambda x, y: at(x * way, y)
    for k in (-1, 1):
        pygame.draw.line(surf, dark, p(0, 0), p(0.28 * math.sin(2 * legs) * k, -0.9), line)
    hand = 0.7 * math.cos(gun), 0.35 + 0.7 * math.sin(gun)
    pygame.draw.line(surf, skin, at(0, 0), at(0, 0.6), max(2, int(0.26 * scale)))
    pygame.draw.line(surf, skin, at(0, 0.4), at(*hand), line)
    pygame.draw.line(surf, (120, 240, 255), at(*hand), at(hand[0] * 1.6, 0.35 + (hand[1] - 0.35) * 1.6), max(2, int(0.2 * scale)))
    pygame.draw.circle(surf, skin, at(0, 1.15), max(2, 0.42 * scale))
    pygame.draw.circle(surf, skin, at(0, 0.88), max(1, 0.26 * scale))
    for x in (-0.05, 0.27):
        pygame.draw.circle(surf, (8, 8, 12), p(x, 1.08), max(1, 0.13 * scale))


def draw_barn(surf, at):
    red, dark, white = (165, 60, 50), (92, 34, 32), (232, 226, 214)
    pygame.draw.polygon(surf, red, [at(x, y) for x, y in ((-5, -0.5), (-5, 5), (-3.4, 7.6), (0, 9), (3.4, 7.6), (5, 5), (5, -0.5))])
    pygame.draw.lines(surf, dark, False, [at(x, y) for x, y in ((-5.4, 4.6), (-3.6, 7.8), (0, 9.3), (3.6, 7.8), (5.4, 4.6))], max(2, int(0.5 * math.dist(at(0, 0), at(1, 0)))))
    door = [at(x, y) for x, y in ((-1.8, 0), (-1.8, 4), (1.8, 4), (1.8, 0))]
    pygame.draw.polygon(surf, dark, door)
    pygame.draw.polygon(surf, white, door, 1)
    pygame.draw.aaline(surf, white, door[0], door[2])
    pygame.draw.aaline(surf, white, door[1], door[3])
    pygame.draw.polygon(surf, white, [at(x, y) for x, y in ((-0.8, 5.4), (-0.8, 7), (0.8, 7), (0.8, 5.4))])
