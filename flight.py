"""The flight screen: camera, map, instruments and pilot input."""
import math
import random

import numpy as np
import pygame

from parts import draw_part
from ui import ACCENT, BAD, INK, WARN, load_color, text
from world import DT, World

DIM = (185, 192, 208)   # brighter than the hangar grey, to stay readable over planets
WARPS = [1, 2, 4, 8]
ICON_ZOOM = 2.0     # below this many pixels per unit the ship is drawn as a marker
HELP = [("Left / Right", "turn with the command module"), ("Your own keys", "listed bottom left"),
        ("Mouse wheel", "zoom"), ("Tab", "map on or off; drag to look around"),
        ("Page Up / Down", "speed up or slow down time"), ("Backspace", "restart this flight"),
        ("Esc", "back to the hangar"), ("F1", "close this help")]


def make_stars():
    """Three repeating tiles, drawn at different scroll speeds for depth."""
    layers = []
    for count, drift, bright in ((220, 0.02, 90), (120, 0.06, 150), (50, 0.15, 230)):
        tile = pygame.Surface((1024, 1024))
        for _ in range(count):
            v = int(bright * random.uniform(0.6, 1.0))
            pygame.draw.circle(tile, (v, v, min(255, v + 15)), (random.randrange(1024), random.randrange(1024)),
                               1 if bright < 200 else random.choice((1, 1, 2)))
        tile.set_colorkey((0, 0, 0))
        layers.append((tile.convert(), drift))
    return layers


class Flight:
    def __init__(self, parts_factory, start, leave):
        self.parts_factory, self.start, self.leave = parts_factory, start, leave
        self.stars = make_stars()
        self.restart()

    def restart(self):
        self.world = World(self.parts_factory(), self.start)
        self.held = set()
        self.zoom, self.map_zoom, self.shown_zoom = 14.0, 0.12, 14.0
        self.map, self.pan = False, np.zeros(2)
        self.warp, self.clock = 1, 0.0
        self.cam = self.world.player.pos.copy()
        self.messages, self.path, self.path_age = [], ([], None), 99
        self.help = False

    # ------------------------------------------------------------ input

    def handle(self, e):
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self.leave()
            elif e.key == pygame.K_BACKSPACE:
                self.restart()
            elif e.key == pygame.K_TAB:
                self.map, self.pan = not self.map, np.zeros(2)
            elif e.key == pygame.K_F1:
                self.help = not self.help
            elif e.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
                i = WARPS.index(self.warp) + (1 if e.key == pygame.K_PAGEUP else -1)
                self.warp = WARPS[max(0, min(len(WARPS) - 1, i))]
            else:
                name = pygame.key.name(e.key)
                self.held.add(name)
                if not self.help:
                    self.world.press(name)
        elif e.type == pygame.KEYUP:
            self.held.discard(pygame.key.name(e.key))
        elif e.type == pygame.WINDOWFOCUSLOST:
            self.held.clear()
        elif e.type == pygame.MOUSEWHEEL:
            if self.map:
                self.map_zoom = max(0.004, min(3.0, self.map_zoom * 1.2 ** e.y))
            else:
                self.zoom = max(0.5, min(40.0, self.zoom * 1.15 ** e.y))
        elif e.type == pygame.MOUSEMOTION and self.map and e.buttons[0]:
            self.pan += np.array([-e.rel[0], e.rel[1]]) / self.shown_zoom

    def update(self, dt):
        self.messages = [(m, t - dt) for m, t in self.messages if t > dt]
        if self.help:
            return
        keys = pygame.key.get_pressed()
        turn = int(keys[pygame.K_LEFT]) - int(keys[pygame.K_RIGHT])
        self.clock = min(self.clock + dt, 3 * DT)      # never fall into a catch-up spiral
        while self.clock >= DT * 0.99:
            self.clock -= DT
            for _ in range(self.warp):
                self.world.hold(self.held, turn)
                self.world.step()
        for event in self.world.events:
            self.messages.append((event, 3.0))
        self.world.events.clear()
        self.messages = self.messages[-4:]
        craft = self.world.player
        if craft:
            self.cam = craft.pos.copy()
            self.path_age += 1
            if self.path_age > 8:
                self.path, self.path_age = self.world.predict(craft, 205), 0
        target = self.map_zoom if self.map else self.zoom
        self.shown_zoom *= (target / self.shown_zoom) ** min(1.0, dt * 12)

    # ------------------------------------------------------------ drawing

    def px(self, p):
        return (self.mid[0] + (p[0] - self.eye[0]) * self.shown_zoom,
                self.mid[1] - (p[1] - self.eye[1]) * self.shown_zoom)

    def visible(self, p, radius):
        x, y = self.px(p)
        r = radius * self.shown_zoom
        return -r < x < self.size[0] + r and -r < y < self.size[1] + r

    def draw(self, surf):
        self.size = surf.get_size()
        self.mid = self.size[0] / 2, self.size[1] / 2
        self.eye = self.cam + self.pan
        surf.fill((4, 5, 12))
        for tile, drift in self.stars:
            ox, oy = int(-self.eye[0] * drift * 4) % 1024 - 1024, int(self.eye[1] * drift * 4) % 1024 - 1024
            for x in range(ox, self.size[0], 1024):
                for y in range(oy, self.size[1], 1024):
                    surf.blit(tile, (x, y))
        for b in self.world.bodies:
            self.draw_body(surf, b)
        self.draw_path(surf)
        for a in self.world.asteroids:
            if self.visible(a.pos, a.radius * 1.2):
                self.draw_asteroid(surf, a)
        for pos, _, _ in self.world.bullets:
            pygame.draw.circle(surf, (255, 240, 130), self.px(pos), max(1, 0.15 * self.shown_zoom))
        for craft in self.world.crafts:
            if self.visible(craft.pos, craft.radius + 3):
                self.draw_craft(surf, craft)
        for x, y, _, _, life in self.world.sparks:
            if self.visible((x, y), 1):
                pygame.draw.circle(surf, (255, int(120 + 120 * life), 60), self.px((x, y)), max(1, 0.12 * self.shown_zoom))
        self.draw_hud(surf)

    def draw_body(self, surf, b):
        x, y = self.px(b.pos)
        r = b.radius * self.shown_zoom
        if b.belt and self.shown_zoom < 0.6:
            for edge in b.belt:
                if edge * self.shown_zoom < 20000:
                    pygame.draw.circle(surf, (45, 45, 55), (x, y), edge * self.shown_zoom, 1)
        if self.visible(b.pos, b.radius * 1.6):
            if r > 4 * max(self.size):
                self.draw_ground(surf, b)
            else:
                if b.name == "Sun":
                    for k in (1.5, 1.3, 1.12):
                        pygame.draw.circle(surf, tuple(int(c * (0.62 - 0.36 * k)) for c in b.color), (x, y), r * k)
                pygame.draw.circle(surf, b.color, (x, y), max(r, 3))
                if b.name == "Maw":
                    pygame.draw.circle(surf, (255, 170, 80), (x, y), max(r * 1.08, 5), max(2, int(r * 0.08)))
                elif not b.deadly:
                    pygame.draw.circle(surf, tuple(int(c * 0.82) for c in b.color), (x, y), max(r * 0.985 - 2, 2))
        if self.shown_zoom < 0.6:
            text(surf, b.name, (x, y + max(r, 4) + 6), DIM, 18, "midtop")

    def draw_ground(self, surf, b):
        """Close to a big body, only draw the slice of its edge that is on screen."""
        rel = self.eye - b.pos
        facing = math.atan2(rel[1], rel[0])
        reach = 1.2 * math.hypot(*self.size) / self.shown_zoom / b.radius
        for color, depth in ((b.color, 0.0), (tuple(int(c * 0.82) for c in b.color), 0.6)):
            edge = [facing + reach * k / 30 for k in range(-30, 31)]
            pts = [self.px(b.pos + (b.radius - depth) * np.array([math.cos(a), math.sin(a)])) for a in edge]
            down = -np.array([math.cos(facing), math.sin(facing)]) * reach * b.radius * 1.5
            for a in (edge[-1], edge[0]):
                pts.append(self.px(b.pos + b.radius * np.array([math.cos(a), math.sin(a)]) + down))
            pygame.draw.polygon(surf, color, pts)

    def draw_path(self, surf):
        points, target = self.path
        if self.world.player is None or self.world.player.landed or len(points) < 2 or self.shown_zoom > 3:
            return
        dots = [self.px(p) for p in points]
        for a, b in zip(dots[::2], dots[1::2]):
            if max(map(abs, a + b)) < 20000:
                pygame.draw.line(surf, ACCENT, a, b)
        if target:
            x, y = dots[-1]
            if abs(x) < 20000 and abs(y) < 20000:
                pygame.draw.circle(surf, BAD, (x, y), 5, 2)

    def draw_asteroid(self, surf, a):
        if a.radius * self.shown_zoom < 2:
            surf.fill((a.shade,) * 3, (*self.px(a.pos), 2, 2))
            return
        pts = [self.px(a.pos + a.radius * k * np.array([math.cos(t + a.angle), math.sin(t + a.angle)]))
               for t, k in a.shape]
        pygame.draw.polygon(surf, (a.shade, a.shade, int(a.shade * 0.95)), pts)
        pygame.draw.polygon(surf, (int(a.shade * 0.6),) * 3, pts, 2)

    def draw_craft(self, surf, craft):
        if self.shown_zoom < ICON_ZOOM:
            x, y = self.px(craft.pos)
            if craft is self.world.player:
                c, s = math.cos(craft.angle), math.sin(craft.angle)
                pygame.draw.polygon(surf, INK, [(x + u * c - v * s, y - u * s - v * c) for u, v in ((0, 11), (-6, -7), (6, -7))])
            else:
                pygame.draw.circle(surf, DIM, (x, y), 2)
            return
        R, z = craft.rotation(), self.shown_zoom
        for p, centre in zip(craft.parts, craft.world_parts()):
            up = R @ np.array(p.facing, float) * z
            cx, cy = self.px(centre)
            flame = random.uniform(0.7, 1.2) * (0.6 if p.kind == "rcs" else 1.6) if p.firing else 0
            draw_part(surf, p, lambda u, v: (cx + u * up[1] + v * up[0], cy + u * up[0] - v * up[1]), flame)
        spots = craft.world_parts()
        for (a, b), load in zip(craft.joints, craft.stress):
            if load > 0.4:       # show welds that are working hard
                mid, along = (spots[a] + spots[b]) / 2, (spots[b] - spots[a]) * 0.35
                side = np.array([-along[1], along[0]])
                pygame.draw.line(surf, load_color(load), self.px(mid - side), self.px(mid + side), max(2, int(z * 0.14)))

    def bar(self, surf, label, value, y, color):
        text(surf, label, (16, y), DIM)
        pygame.draw.rect(surf, (40, 46, 62), (90, y + 1, 150, 12))
        pygame.draw.rect(surf, color, (90, y + 1, int(150 * max(0, min(1, value))), 12))

    def draw_hud(self, surf):
        w, h = self.size
        craft = self.world.player
        text(surf, f"Score {self.world.score}", (w - 16, 14), INK, 26, "topright")
        text(surf, f"Time x{self.warp}", (w - 16, 40), WARN if self.warp > 1 else DIM, 20, "topright")
        text(surf, "F1 help", (w - 16, 60), DIM, 18, "topright")
        if craft:
            b = self.world.nearest_body(craft.pos)
            rel = craft.pos - b.pos
            dist = np.hypot(*rel)
            low = craft.radius if not craft.landed else dist - b.radius
            text(surf, f"{b.name}: {max(0, dist - b.radius - low):,.0f} above ground", (16, 14), INK, 22)
            text(surf, f"Speed {np.hypot(*craft.vel):.0f}   Climb {craft.vel @ rel / dist:+.0f}", (16, 36), INK, 20)
            tanks = [p for p in craft.parts if p.kind == "tank"]
            fuel = sum(p.fuel for p in tanks) / max(1e-9, sum(p.type.fuel for p in tanks))
            self.bar(surf, "Fuel", fuel, 60, (245, 200, 80) if fuel > 0.2 else BAD)
            peak = craft.stress.max() if len(craft.stress) else 0
            self.bar(surf, "Stress", peak, 80, load_color(peak))
            if craft.landed and fuel < 0.999 and np.hypot(*craft.vel) < 1:
                text(surf, "Landed, refuelling", (16, 100), WARN)
            groups = {}
            for p in craft.parts:
                for k in p.keys:
                    if not p.used:
                        groups.setdefault(k, set()).add(p.type.name.lower())
            y = h - 14 - 20 * len(groups)
            for k, kinds in sorted(groups.items()):
                text(surf, k.upper(), (16, y), WARN if k in self.held else INK)
                text(surf, ", ".join(sorted(kinds)), (76, y), DIM)
                y += 20
        else:
            text(surf, "Ship lost", (w / 2, h / 2 - 60), BAD, 56, "center")
            text(surf, "Backspace to fly again, Esc for the hangar", (w / 2, h / 2 - 20), INK, 26, "center")
        for i, (m, _) in enumerate(self.messages):
            text(surf, m, (w / 2, 20 + 24 * i), WARN, 24, "midtop")
        if self.map:
            text(surf, "MAP   drag to look around, wheel to zoom, Tab to close", (w / 2, h - 14), DIM, 20, "midbottom")
        if self.help:
            box = pygame.Rect(0, 0, 520, 60 + 28 * len(HELP))
            box.center = w // 2, h // 2
            pygame.draw.rect(surf, (22, 26, 38), box, border_radius=8)
            text(surf, "Paused", (box.x + 24, box.y + 16), INK, 28)
            for i, (k, what) in enumerate(HELP):
                text(surf, k, (box.x + 24, box.y + 50 + 28 * i), WARN)
                text(surf, what, (box.x + 180, box.y + 50 + 28 * i), INK)
