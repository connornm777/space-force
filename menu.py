"""The level menu: every level and mission on a card of its own."""
import math

import pygame

import career
import levels
import missions
from cattle import draw_cow, draw_farmer, draw_gray
from ui import ACCENT, DIM, INK, LINE, PANEL, WARN, Buttons, text, wrapped

CARD, GAP, EDGE, PICTURE = (320, 142), 14, 24, 88
TOP, BOTTOM = 66, 70                  # height of the bars above and below the cards
DONE = (110, 225, 140)
# Missions that show something else than the place they start from.
PICTURES = {"rocks": "orbit", "lap": "lap", "trip": "trip", "comet": "comet", "rust": "rust", "mothership": "mothership",
            "saucers": "saucers", "farm": "farm", "shotgun": "shotgun", "crossing": "crossing", "feed": "feed", "flyby": "flyby", "gold": "gold", "carrier": "carrier", "whale": "whale", "spiders": "spiders", "queen": "queen"}


def picture(key):
    """A small drawing of a level."""
    n = 2 * PICTURE                   # drawn twice as large, then shrunk, for smooth edges
    s = pygame.Surface((n, n))
    s.fill((6, 8, 18))
    for k in range(26):
        s.fill((130, 135, 160), ((k * 71 + 13) % n, (k * k * 37 + 29) % n, 2, 2))
    def disc(x, y, r, color, width=0):
        pygame.draw.circle(s, color, (x, y), r, width)
    def hole(x, y, r):
        disc(x, y, r + 7, (90, 45, 18))
        disc(x, y, r + 3, (255, 205, 140))
        disc(x, y, r, (0, 0, 0))
    if key == levels.TEST:
        pygame.draw.polygon(s, INK, [(88, 58), (100, 84), (100, 114), (76, 114), (76, 84)])
        for x, y, r in ((34, 40, 9), (144, 58, 12), (130, 142, 7)):
            disc(x, y, r, (130, 125, 115))
    elif key == "pad":
        disc(88, 260, 150, (70, 130, 190))
        pygame.draw.polygon(s, INK, [(88, 44), (100, 72), (100, 104), (76, 104), (76, 72)])
        pygame.draw.polygon(s, (255, 170, 60), [(80, 106), (96, 106), (88, 136)])
    elif key == "saucers":
        for x, y, k in ((112, 52, 26), (44, 96, 15)):
            pygame.draw.polygon(s, (120, 230, 150), [(x - k * 0.3, y), (x + k * 0.3, y), (x + k * 0.9, y + 3.2 * k), (x - k * 0.9, y + 3.2 * k)], 2)
            disc(x, y - k * 0.3, k * 0.55, (150, 215, 230))
            pygame.draw.ellipse(s, (165, 170, 185), (x - 1.5 * k, y - 0.4 * k, 3 * k, 0.9 * k))
        disc(112, 128, 13, (130, 125, 115))
    elif key == "carrier":
        disc(88, 330, 210, (110, 135, 95))
        for x in (56, 88, 120):
            pygame.draw.polygon(s, (120, 230, 150), [(x - 4, 74), (x + 4, 74), (x + 14, 120), (x - 14, 120)], 2)
        for x in (34, 142):
            pygame.draw.line(s, (120, 125, 140), (x, 68), (x + (x - 88) // 8, 126), 4)
        disc(88, 42, 26, (150, 215, 230))
        pygame.draw.ellipse(s, (165, 170, 185), (8, 40, 160, 38))
        for x in range(28, 160, 20):
            disc(x, 60, 4, (255, 240, 140))
        for x in (62, 88, 112):
            draw_gray(s, lambda u, v: (x + 11 * u, 114 - 11 * v), 0.4, 1, 0.8)
    elif key in ("farm", "roswell"):
        disc(88, 330, 210, (110, 135, 95))
        pygame.draw.polygon(s, (120, 230, 150), [(80, 44), (112, 44), (134, 124), (58, 124)], 2)
        disc(96, 32, 15, (150, 215, 230))
        pygame.draw.ellipse(s, (165, 170, 185), (54, 30, 84, 24))
        pygame.draw.polygon(s, (165, 60, 50), [(16, 132), (16, 104), (31, 90), (46, 104), (46, 132)])
        for x, y in ((96, 92), (134, 120)):
            draw_cow(s, lambda u, v: (x + 13 * u, y - 13 * v), 0.0)
    elif key == "shotgun":
        disc(88, 330, 210, (110, 135, 95))
        pygame.draw.polygon(s, (30, 90, 58), [(124, 0), (148, 0), (166, 128), (106, 128)])
        for x, size in ((136, 26),):
            draw_gray(s, lambda u, v: (x + size * u, 100 - size * v), 0.5, -1, math.pi)
        draw_farmer(s, lambda u, v: (44 + 38 * u, 92 - 38 * v), 0.6, 1, 0.05, 0.0)
        disc(100, 84, 6, (110, 255, 215))
    elif key == "gold":
        disc(140, 220, 110, (214, 170, 105))
        disc(20, 190, 62, (105, 150, 110))
        pygame.draw.polygon(s, (196, 146, 50), [(14, 100), (66, 106), (62, 136), (16, 132)], 4)
        pygame.draw.polygon(s, (246, 200, 70), [(20, 116), (34, 108), (50, 114), (60, 112), (58, 132), (20, 130)])
        rock = [(88 + 34 * math.cos(a) * (0.86 + 0.14 * math.sin(3 * a)), 52 + 34 * math.sin(a) * (0.9 + 0.1 * math.cos(5 * a))) for a in (k * math.pi / 6 for k in range(12))]
        pygame.draw.polygon(s, (138, 104, 46), rock)
        for x, y, r in ((78, 42, 7), (100, 50, 9), (84, 66, 8), (104, 70, 4), (66, 56, 4)):
            disc(x, y, r, (246, 200, 70))
        pygame.draw.line(s, (255, 250, 215), (88, 50), (112, 50), 2)
        pygame.draw.line(s, (255, 250, 215), (100, 38), (100, 62), 2)
    elif key == "crossing":
        disc(18, 150, 52, (70, 130, 190))
        disc(146, 34, 38, (190, 95, 60))
        for k in range(7):
            disc(60 + 9 * k, 108 - 8 * k, 3, ACCENT)
    elif key == "feed":
        hole(66, 104, 21)
        hole(116, 74, 21)
        for x, y, r in ((22, 34, 9), (40, 48, 7), (150, 142, 10), (134, 126, 6)):
            disc(x, y, r, (150, 140, 125))
    elif key == "flyby":
        hole(96, 100, 32)
        pygame.draw.arc(s, ACCENT, (34, 34, 124, 124), math.radians(20), math.radians(215), 3)
    elif key == "lap":
        disc(88, 88, 42, (70, 130, 190))
        pygame.draw.arc(s, ACCENT, (20, 20, 136, 136), math.radians(100), math.radians(430), 3)
        pygame.draw.polygon(s, ACCENT, [(76, 12), (76, 30), (94, 21)])
        pygame.draw.polygon(s, INK, [(88, 28), (94, 36), (94, 47), (82, 47), (82, 36)])
    elif key == "trip":
        disc(34, 148, 48, (70, 130, 190))
        disc(140, 38, 20, (150, 150, 155))
        for k in range(6):
            disc(68 + 9 * k, 100 - 9 * k, 3, ACCENT)
            disc(82 + 9 * k, 116 - 9 * k, 3, INK)
    elif key in ("rust", "mothership"):
        disc(88, 300, 180, (190, 95, 60))
        if key == "rust":
            for x, y in ((48, 44), (122, 34), (100, 82)):
                pygame.draw.polygon(s, (235, 80, 70), [(x, y + 13), (x + 11, y - 11), (x, y - 4), (x - 11, y - 11)])
        else:
            pygame.draw.polygon(s, (150, 60, 62), [(18, 62), (44, 40), (132, 40), (158, 62), (132, 84), (44, 84)])
            pygame.draw.polygon(s, (90, 36, 42), [(60, 40), (74, 22), (102, 22), (116, 40)])
            for x in (44, 66, 88, 110, 132):
                disc(x, 62, 4, (255, 190, 120))
    elif key == "comet":
        disc(20, 172, 58, (70, 130, 190))
        for k in range(14):
            pygame.draw.line(s, (60 + 5 * k, 95 + 6 * k, 115 + 6 * k), (108 + (k * 37) % 28 - 14, 74 + (k * 23) % 28 - 14), (176, 4 + 5 * k), 3)
        disc(104, 76, 24, (90, 130, 150))
        disc(104, 76, 20, (165, 200, 215))
        for x, y, r in ((98, 70, 5), (112, 82, 4), (108, 66, 3)):
            disc(x, y, r, (120, 155, 172))
    elif key == "kraken":
        for r in range(86, 30, -4):
            disc(88, 88, r, tuple(int(c * (90 - r) / 60) + f for c, f in ((46, 6), (24, 8), (48, 18))))
        for grow, color in ((3, (120, 70, 44)), (0, (0, 0, 0))):      # one dark shape with one rim
            disc(88, 88, 40 + grow, (255, 205, 140) if grow else color)
            for k in range(6):
                for n in range(48):
                    r, turn = 26 + 1.35 * n, 2 * math.pi * k / 6 + 0.3 + 0.45 * math.sin(n / 7 + 2 * k)
                    disc(88 + r * math.cos(turn), 88 + r * math.sin(turn), max(1.5, 9 - 0.17 * n + 8 * math.exp(-n / 6)) + grow * (0.4 + 0.6 * math.exp(-n / 12)),
                         tuple(int(c * (0.55 + 0.45 * math.exp(-n / 12))) for c in color))
        pygame.draw.ellipse(s, (60, 18, 12), (62, 72, 52, 32))
        disc(88, 88, 13, (225, 60, 40))
        pygame.draw.ellipse(s, (0, 0, 0), (84, 76, 8, 24))
    elif key == "spiders":
        for x, y, r in ((44, 132, 34), (146, 40, 24), (150, 150, 14)):
            disc(x, y, r, (130, 125, 115))
        for x, y, k in ((66, 92, 13), (112, 70, 18)):
            for d in (-1, 1):
                for n in range(4):
                    pygame.draw.lines(s, (150, 80, 150), False, [(x, y), (x + d * k * (0.8 + 0.4 * n), y - 1.3 * k + n * 4), (x + d * k * (1 + 0.6 * n), y + k)], 2)
            disc(x, y - 4, 0.75 * k, (96, 44, 104))
            disc(x, y + 0.5 * k, 0.5 * k, (130, 64, 128))
            for n in (-1, 1):
                disc(x + 3 * n, y + 0.6 * k, 2, (255, 70, 60))
    elif key == "queen":
        disc(88, 300, 180, (214, 170, 105))
        for x in (84, 104, 124):
            pygame.draw.lines(s, (120, 66, 44), False, [(x, 100), (x + 16, 78), (x + 24, 126)], 4)
        for x, y, r in ((24, 104, 15), (44, 96, 22), (70, 94, 22), (96, 98, 16), (116, 98, 13), (134, 92, 11)):
            disc(x, y, r, (214, 150, 96))
        for x, y in ((40, 100), (52, 92), (66, 102), (78, 94)):
            disc(x, y, 4, (240, 214, 150))
        for x, y, w in ((24, 84, 26), (44, 72, 34), (70, 70, 34), (96, 80, 28), (116, 84, 22)):
            pygame.draw.ellipse(s, (92, 52, 84), (x - w // 2, y, w, 18))
            pygame.draw.arc(s, (190, 120, 170), (x - w // 2, y, w, 18), 0, math.pi, 2)
        for n in range(4):
            pygame.draw.line(s, (190, 120, 170), (134, 86), (124 + 9 * n, 64), 3)
        disc(139, 90, 3, (255, 60, 50))
        pygame.draw.lines(s, (190, 120, 170), False, [(142, 94), (154, 88), (160, 96)], 3)
        for x, y in ((30, 34), (112, 26)):
            disc(x, y, 8, (206, 214, 160))
            disc(x, y, 4, (120, 96, 60))
    elif key == "hive":
        disc(88, 210, 118, (214, 170, 105))
        pygame.draw.polygon(s, (112, 76, 44), [(38, 100), (138, 100), (88, 150)])
        for x, y, r in ((88, 112, 27), (88, 90, 26), (87, 70, 19), (85, 55, 11)):
            disc(x, y, r, (150, 112, 74))
            disc(x, y, r, (92, 62, 40), 1)
        for d in (-1, 1):
            pygame.draw.polygon(s, (152, 80, 40), [(84 + d * x, y) for x, y in ((8, 44), (26, 32), (25, 14), (9, 2), (17, 17), (17, 29), (3, 40))])
        pygame.draw.polygon(s, (178, 132, 84), [(70, 38), (98, 38), (100, 50), (92, 58), (76, 58), (68, 50)])
        for d in (-1, 1):
            disc(84 + 12 * d, 43, 2, (255, 90, 50))
        disc(144, 34, 12, (150, 140, 125))
    elif key == "whale":
        skin, rim = (30, 34, 46), (84, 96, 120)
        for d in (-1, 1):
            fin = [(88 + d * 30, 84), (88 + d * 82, 118), (88 + d * 78, 128), (88 + d * 28, 112)]
            pygame.draw.polygon(s, skin, fin)
            pygame.draw.polygon(s, rim, fin, 1)
        shape = [(88, 176), (62, 150), (50, 100), (54, 56), (70, 34), (106, 34), (122, 56), (126, 100), (114, 150)]
        pygame.draw.polygon(s, skin, shape)
        pygame.draw.polygon(s, rim, shape, 1)
        disc(88, 42, 26, (70, 14, 22))
        for k in range(16):
            a = 2 * math.pi * k / 16
            pygame.draw.polygon(s, (205, 198, 176), [(88 + f * math.cos(a + t), 42 + f * math.sin(a + t)) for f, t in ((26, -0.15), (17, 0), (26, 0.15))])
        disc(88, 42, 11, (2, 0, 3))
        for x, y, r in ((62, 84, 6), (114, 84, 6), (72, 98, 3), (104, 98, 3), (60, 106, 3), (116, 106, 3), (66, 122, 4), (110, 122, 4)):
            disc(x, y, r, (225, 60, 45))
        disc(88, 8, 2, INK)
    elif key == "orbit":
        disc(88, 88, 38, (70, 130, 190))
        disc(88, 88, 70, ACCENT, 2)
        disc(138, 39, 8, INK)
    elif key == "hole":
        disc(88, 88, 72, (30, 38, 66), 2)
        disc(88, 88, 56, (44, 54, 92), 2)
        hole(88, 88, 34)
    elif key == "twins":
        disc(88, 88, 52, (60, 74, 120), 2)
        hole(47, 120, 21)
        hole(129, 56, 21)
    elif key == "fort":
        disc(88, 300, 180, (140, 105, 95))
        pygame.draw.rect(s, (150, 160, 175), (68, 104, 40, 18))
        pygame.draw.rect(s, (110, 120, 135), (80, 90, 16, 16))
        pygame.draw.line(s, (120, 150, 195), (30, 134), (16, 108), 7)
        pygame.draw.line(s, (120, 150, 195), (146, 134), (160, 108), 7)
        pygame.draw.line(s, (235, 80, 70), (160, 106), (118, 20), 2)
        pygame.draw.polygon(s, INK, [(110, 8), (122, 26), (104, 26)])
    return pygame.transform.smoothscale(s, (PICTURE, PICTURE))


class LevelMenu:
    def __init__(self, editor, back, speaker):
        self.editor, self.back, self.speaker = editor, back, speaker    # the editor holds the choice and the ship
        self.buttons, self.pictures = Buttons(), {}
        self.sure = False                        # asked to start the career over, waiting for a yes
        self.scroll, self.hidden = 0, 0          # pixels scrolled, and how many there are to scroll

    def handle(self, e):
        if e.type == pygame.KEYDOWN:
            self.sure = False
            if e.key in (pygame.K_ESCAPE, pygame.K_TAB):
                self.back()
            elif e.key in (pygame.K_RETURN, pygame.K_SPACE):
                self.launch()
        elif e.type == pygame.MOUSEWHEEL:
            self.scroll = max(0, min(self.hidden, self.scroll - 60 * e.y))
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.buttons.click(e.pos):
            self.speaker.play("click")

    def launch(self):
        """Fly. If the ship still has locked parts, go back to the hangar, which says which ones."""
        self.back()
        self.editor.go()

    def start_over(self):
        if self.sure:
            self.editor.restart_career()
        self.sure = not self.sure

    def update(self, dt):
        self.speaker.update(dt, {"space": 0.4})

    def draw(self, surf):
        w, h = surf.get_size()
        progress = self.editor.career if self.editor.in_career else None
        done = progress.done if progress else missions.completed()
        surf.fill((12, 15, 24))
        self.buttons.clear()
        columns = max(1, min(4, (w - 2 * EDGE + GAP) // (CARD[0] + GAP)))
        left = (w - columns * (CARD[0] + GAP) + GAP) // 2
        view = pygame.Rect(0, TOP, w, h - TOP - BOTTOM)
        surf.set_clip(view)
        y = TOP - self.scroll
        pilot = self.editor.career
        free = [] if progress else [("Free flight", [level for level in levels.LEVELS if level.free and (pilot is None or pilot.reached(level.key))])]
        campaign = [(f"{c.name}: {c.place}", c.missions) for c in missions.CHAPTERS]
        if pilot:                                    # what is still to come stays a surprise
            campaign = [(title, seen) for title, items in campaign if (seen := [m for m in items if pilot.reached(m)])]
        for title, items in free + campaign:
            end = text(surf, title, (left, y + 6), INK, 26).right
            if items[0] in missions.MISSIONS:
                text(surf, f"{sum(m.key in done for m in items)}{'' if pilot and not pilot.finished else f' of {len(items)}'} done", (end + 14, y + 10), DIM)
            y += 34
            for i, item in enumerate(items):
                x, top = left + i % columns * (CARD[0] + GAP), y + i // columns * (CARD[1] + GAP)
                self.card(surf, view, pygame.Rect(x, top, *CARD), item, i, done)
            y += math.ceil(len(items) / columns) * (CARD[1] + GAP) + 4
        surf.set_clip(None)
        self.hidden = max(0, y + self.scroll - (h - BOTTOM))
        self.scroll = min(self.scroll, self.hidden)

        text(surf, "Career" if progress else "Choose a level", (left, 20), INK, 36)
        if progress:
            text(surf, "Every mission is open again" if progress.finished else "Win a mission to open the next one and unlock new parts", (left + 100, 31), DIM)
            self.buttons.add(surf, (w - left - 260, 20, 150, 28), "Lose all progress?" if self.sure else "Start over", self.start_over,
                             color=WARN if self.sure else INK)
        chosen = levels.title(self.editor.start)
        bar = h - BOTTOM + 12
        self.buttons.add(surf, (left, bar, 220, 46), "Back to the hangar (Esc)", self.back)
        self.buttons.add(surf, (left + 230, bar, 110, 46), "Sound (F2)", lambda: self.speaker.set_options(True))
        self.buttons.add(surf, (w - left - 320, bar, 320, 46), "LAUNCH (Enter)", self.launch, True)
        text(surf, f"{chosen},  flying {self.editor.design.name}", (left + 356, bar + 23), WARN, 22, "midleft")
        if self.hidden:
            text(surf, "Scroll for more", (w - left, 30), DIM, 18, "topright")

    def card(self, surf, view, rect, item, i, done):
        mission = isinstance(item, missions.Mission)
        start = item if mission else item.key
        seen = rect.clip(view)
        if not seen.height:
            return
        progress = self.editor.career if self.editor.in_career else None
        closed = bool(progress) and not progress.open(item)
        active, hover = self.editor.start == start, not closed and seen.collidepoint(pygame.mouse.get_pos())
        pygame.draw.rect(surf, (36, 56, 90) if active else (38, 44, 62) if hover else PANEL, rect, border_radius=8)
        pygame.draw.rect(surf, ACCENT if active else LINE, rect, 2 if active else 1, border_radius=8)
        key = PICTURES.get(item.key, item.start) if mission else item.key
        if key not in self.pictures:
            self.pictures[key] = picture(key)
        surf.blit(self.pictures[key], (rect.x + 10, rect.y + 10))
        x, wide = rect.x + PICTURE + 22, rect.width - PICTURE - 32
        text(surf, f"{i + 1}. {item.name}" if mission else item.name, (x, rect.y + 11), DIM if closed else INK, 22)
        wrapped(surf, item.brief, (x, rect.y + 33), wide, DIM, 17)
        if mission:
            if item.key in done:
                text(surf, "done", (rect.x + 10 + PICTURE // 2, rect.y + PICTURE + 17), DONE, 20, "midtop")
            if progress and item.key not in done:
                note = ""
            elif progress:
                gains = (career.LEFT_OUT,) if item is missions.MISSIONS[-1] else career.STEPS[item.key][0]
                note = "New: " + career.named(gains) if gains else ""
            else:
                ships = [s for s in item.ships if s in self.editor.names]
                note = "Good ships: " + ", ".join(ships) if ships else ""
            text(surf, note, (x, rect.bottom - 9), WARN, 16, "bottomleft")
        if closed:
            veil = pygame.Surface(rect.size, pygame.SRCALPHA)
            veil.fill((12, 15, 24, 130))
            surf.blit(veil, rect)
            return
        self.buttons.items.append((seen, lambda: self.editor.choose(start)))
