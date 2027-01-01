"""Small drawing helpers shared by the editor and the flight screen."""
import math

import pygame

INK, DIM, PANEL, LINE = (225, 230, 240), (140, 150, 170), (22, 26, 38), (52, 60, 82)
ACCENT, WARN, BAD = (90, 170, 255), (255, 200, 70), (255, 95, 85)

# Keys the game itself uses; everything else can be given to parts or to flying.
RESERVED = {"left", "right", "up", "down", "escape", "tab", "backspace", "f1", "f2", "f3", "f4", "f5"}

_fonts = {}


def text(surf, s, pos, color=INK, size=20, anchor="topleft"):
    if size not in _fonts:
        _fonts[size] = pygame.font.Font(None, size)
    img = _fonts[size].render(str(s), True, color)
    rect = img.get_rect(**{anchor: pos})
    surf.blit(img, rect)
    return rect


def pointer(draw, mid=(15, 15), color=(240, 244, 252)):
    """A mouse pointer: what `draw(surface, color)` draws on 31 x 31 pixels, with dark edges so that it shows on anything."""
    shape = pygame.Surface((31, 31), pygame.SRCALPHA)
    draw(shape, color)
    edge = pygame.mask.from_surface(shape).to_surface(setcolor=(0, 0, 0, 190), unsetcolor=(0, 0, 0, 0))
    s = pygame.Surface((31, 31), pygame.SRCALPHA)
    for x, y in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
        s.blit(edge, (x, y))
    s.blit(shape, (0, 0))
    return pygame.Cursor(mid, s)


def draw_cross(s, color, x=15, y=15, wide=1):
    for a, b in ((4, 11), (-11, -4)):
        pygame.draw.line(s, color, (x + a, y), (x + b, y), wide)
        pygame.draw.line(s, color, (x, y + a), (x, y + b), wide)
    s.fill(color, (round(x), round(y), 1, 1))


def draw_ring(s, color, x=15, y=15, wide=1):
    pygame.draw.circle(s, color, (x, y), 10, wide)
    pygame.draw.circle(s, color, (x, y), 2)


def draw_claws(s, color, x=15, y=15, turn=0.0, r=11.0):
    """Three hooked blades around an eye: the aim of a weapon nobody on Home has built."""
    for k in range(3):
        blade = [(x + q * r * math.cos(turn + a + 2.094 * k), y + q * r * math.sin(turn + a + 2.094 * k))
                 for q, a in ((1.0, -0.15), (1.0, 0.45), (0.8, 0.95), (0.36, 1.25), (0.62, 0.75), (0.76, 0.3))]
        pygame.draw.polygon(s, color, blade)
    pygame.draw.circle(s, color, (x, y), 1.5)


def draw_brackets(s, color):
    for a in (-1, 1):
        for b in (-1, 1):
            pygame.draw.lines(s, color, False, [(15 + a * 5, 15 + b * 11), (15 + a * 11, 15 + b * 11), (15 + a * 11, 15 + b * 5)], 2)
    pygame.draw.circle(s, color, (15, 15), 1.5)


def draw_hook(s, color):
    """A harpoon, its point at the top left."""
    pygame.draw.polygon(s, color, [(2, 2), (13, 6), (9, 9), (6, 13)])
    pygame.draw.line(s, color, (8, 8), (22, 22), 2)
    pygame.draw.circle(s, color, (24, 24), 4, 1)


def draw_pull(s, color):
    """Arrowheads that point to the middle."""
    for x, y in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        for far in (5, 10):
            tip, w = (15 + x * far, 15 + y * far), 4 if far == 10 else 3
            pygame.draw.lines(s, color, False, [(tip[0] + x * w + y * w, tip[1] + y * w + x * w), tip, (tip[0] + x * w - y * w, tip[1] + y * w - x * w)], 1)
    pygame.draw.circle(s, color, (15, 15), 1.5)


def pointers():
    """The mouse pointer for each kind of weapon; None is for a ship without any."""
    return {None: pointer(draw_cross), "gun": pointer(draw_cross), "rail": pointer(draw_ring), "missile": pointer(draw_brackets),
            "laser": pointer(lambda s, c: pygame.draw.circle(s, c, (15, 15), 3)),
            "plasma": pointer(lambda s, c: draw_claws(s, c, turn=-1.57), color=(236, 215, 255)),
            "harpoon": pointer(draw_hook, (2, 2)), "tractor": pointer(draw_pull)}


def wrapped(surf, s, pos, width, color=DIM, size=18):
    """Draw text over several lines; returns the y below it."""
    x, y = pos
    line = ""
    for word in s.split() + [None]:
        trial = f"{line} {word}".strip() if word else ""
        if word is None or _fonts.setdefault(size, pygame.font.Font(None, size)).size(trial)[0] > width:
            text(surf, line, (x, y), color, size)
            y += size
            line = word or ""
        else:
            line = trial
    return y


def load_color(f):
    """Green to yellow to red as a weld nears its limit."""
    f = max(0.0, min(1.0, f))
    if f < 0.5:
        return int(80 + 350 * f), 210, 90
    return 255, int(210 - 300 * (f - 0.5)), int(90 - 60 * (f - 0.5))


class Buttons:
    """Immediate-mode buttons: draw them every frame, then ask what was clicked."""

    def __init__(self):
        self.items = []

    def clear(self):
        self.items = []

    def add(self, surf, rect, label, action, active=False, color=INK, align="center"):
        rect = pygame.Rect(rect)
        hover = rect.collidepoint(pygame.mouse.get_pos())
        pygame.draw.rect(surf, (45, 75, 120) if active else (44, 51, 72) if hover else (32, 37, 54), rect, border_radius=5)
        pygame.draw.rect(surf, ACCENT if active else LINE, rect, 1, border_radius=5)
        if align == "center":
            text(surf, label, rect.center, color, 20, "center")
        else:
            text(surf, label, (rect.x + 10, rect.centery), color, 20, "midleft")
        self.items.append((rect, action))
        return rect

    def click(self, pos):
        for rect, action in self.items:
            if rect.collidepoint(pos):
                action()
                return True
        return False
