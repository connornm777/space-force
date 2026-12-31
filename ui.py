"""Small drawing helpers shared by the editor and the flight screen."""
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


def crosshair():
    """The mouse pointer while flying: four short lines around a dot, with dark edges so that it shows on anything."""
    size, mid = 25, 12
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    for color, wide in (((0, 0, 0, 190), 3), ((235, 240, 250, 255), 1)):
        edge = wide // 2
        for a, b in ((1, 8), (16, 23)):
            s.fill(color, (a - edge, mid - edge, b - a + 1 + 2 * edge, wide))
            s.fill(color, (mid - edge, a - edge, wide, b - a + 1 + 2 * edge))
        s.fill(color, (mid - edge, mid - edge, wide, wide))
    return pygame.Cursor((mid, mid), s)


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
