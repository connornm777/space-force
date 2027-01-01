"""The hangar: build a ship on a grid and give its parts keys."""
import copy
import math

import numpy as np
import pygame

import archangel
import career
import levels
import missions
import warp
import weapons
from controls import ACTIONS, MANEUVERS, NEEDS, Controls
from craft import full_thrust_stress
from computer import aboard
from parts import DIRS, ENGINES, PART_TYPES, SECTIONS, Design, Part, draw_part
from ui import (ACCENT, BAD, DIM, INK, LINE, PANEL, RESERVED, WARN, Buttons, load_color, text, wrapped)

LEFT, RIGHT = 220, 290
WAYS = {"forward": (0, 1), "back": (0, -1), "left": (-1, 0), "right": (1, 0)}
GOOD = (110, 225, 140)               # finished missions
MODIFIERS = {"left shift", "right shift", "left ctrl", "right ctrl", "left alt", "right alt",
             "left meta", "right meta", "caps lock"}


def cell_mapper(centre, size, rot):
    """to_screen function for draw_part, for a part drawn upright on the grid."""
    fx, fy = DIRS[rot]
    cx, cy = centre
    return lambda u, v: (cx + (u * fy + v * fx) * size, cy - (-u * fx + v * fy) * size)


class Editor:
    def __init__(self, launch, speaker, open_levels=lambda: None, career=None):
        self.launch = launch               # called with (parts, start place)
        self.speaker = speaker
        self.open_levels = open_levels     # shows the level menu
        self.buttons = Buttons()
        self.tool, self.rot = None, 0
        self.mirror, self.show_stress = True, True
        self.start = "pad"                 # key of a level, or a Mission
        self.controls = Controls()
        self.keys_open = False             # the flight key list is open
        self.rebinding = None              # the flight action waiting for a new key
        self.peek = None                   # the flight action whose engines are lit up on the grid
        self.capture = self.typing = False  # waiting for a key to bind / a name
        self.old_name = "ship"            # before the pilot typed a new one
        self.drag = None                   # None, "paint", "erase", "pan" or a box start cell
        self.cell, self.view = 36.0, [0.0, -3.0]
        self.doomed = None                 # the saved ship waiting for a yes before it is deleted
        self.scroll = 0                    # first ship shown in the list
        self.note = ""
        self.briefing = 100                # height of the box with the next mission
        self.career = career               # None where there is only the sandbox
        self.parked = None                 # the sandbox's ship and level, while in the career
        self.open("scout")
        if self.in_career:
            self.enter_career()
        elif self.career and self.career.missing(self.design):
            self.open(career.FIRST_SHIP)

    # ------------------------------------------------------------ career and sandbox

    @property
    def in_career(self):
        return bool(self.career and self.career.on)

    def enter_career(self):
        self.parked = self.design, self.start
        self.show(self.career.current())
        self.start = self.career.next()

    def switch(self, on):
        """Go to the career or to the sandbox. Each keeps its own ship."""
        if on == self.in_career:
            return
        self.put_away()
        self.career.on, self.tool, self.scroll = on, None, 0
        self.career.save()
        if on:
            self.enter_career()
        else:
            design, self.start = self.parked
            if not self.career.reached(self.start):
                self.start = "pad"
            self.show(Design.load(career.FIRST_SHIP) if self.career.missing(design) else design)

    def put_away(self):
        """Remember the career ship as it is now."""
        if self.in_career:
            self.career.keep(self.design)

    def restart_career(self):
        self.career.restart()
        self.tool = None
        self.show(self.career.current())
        self.start = self.career.next()

    def locked(self, kind):
        return self.career is not None and kind not in self.career.unlocked()

    def pick(self, kind):
        """A click on the parts list."""
        if self.locked(kind):
            self.note = "You have not unlocked this part yet"
        else:
            self.tool, self.selected = kind, []

    def list_ships(self):
        self.names, self.saved = self.career.ships() if self.career else Design.names(), Design.saved()

    # ------------------------------------------------------------ design changes

    def open(self, name):
        self.show(Design(name) if name in (career.LEFT_OUT, archangel.NAME) else Design.load(name))

    def show(self, design):
        self.design = design
        self.selected, self.undo = [], []
        self.changed()

    def named(self):
        """The pilot is done typing the ship's name."""
        self.typing = False
        if self.career and self.design.name.strip().lower() == career.CHEAT:
            self.design.name = self.old_name
            self.cheat()
            return
        self.design.name = self.design.name.strip() or "ship"
        if self.design.droplet and self.career and not self.career.finished:
            self.design.name = "angel" if self.design.angel else "drop"
        if self.design.droplet:
            self.design = Design(self.design.name)
            self.selected, self.undo = [], []
            self.speaker.play("choir" if self.design.angel else "goal")
        self.changed()
        if self.design.droplet:
            self.note = "Be not afraid" if self.design.angel else "The droplet. Nothing can stop it"

    def rename(self):
        if not self.typing:
            self.typing, self.old_name = True, self.design.name

    def cheat(self):
        """Turn the test mode on or off: a sandbox with every part and level. The career does not change."""
        self.switch(False)
        self.career.cheat = not self.career.cheat
        self.career.save()
        if not self.career.reached(self.start):
            self.start = "pad"
        self.changed()
        self.list_ships()
        self.speaker.play("goal")
        self.note = "Test mode: every part and level is open" if self.career.cheat else "Test mode is off"

    def new(self):
        names, n = Design.names(), 1
        while f"ship-{n}" in names:
            n += 1
        self.design = Design(f"ship-{n}")
        self.selected, self.undo = [], []
        self.changed()

    def save(self):
        self.design.save()
        self.list_ships()
        self.note = f"Saved {self.design.name}"

    def ask_delete(self, name):
        self.doomed = name
        self.note = f"Bring back the original {name}?" if Design.starter(name) else f"Delete {name} for good?"

    def delete_ship(self, name):
        """Delete a ship the pilot saved. If it is open it stays on the grid, so Save can bring it back."""
        self.doomed = None
        self.speaker.play("remove")
        Design.delete(name)
        if name == self.design.name and Design.starter(name):
            self.open(name)
        self.list_ships()
        self.scroll = max(0, min(len(self.names) - 1, self.scroll))
        self.note = f"{name} is back to the original" if Design.starter(name) else \
            f"Deleted {name}" + (". Save brings it back" if name == self.design.name else "")

    def remember(self):
        self.undo = (self.undo + [copy.deepcopy(self.design.parts)])[-60:]

    def undo_last(self):
        if self.undo:
            self.design.parts = self.undo.pop()
            self.selected = []
            self.changed()

    def changed(self):
        self.note = ""
        self.design.number()
        self.craft, self.loads = full_thrust_stress(self.design.flight_parts())
        c = self.craft
        self.uses = {name: c.engines_for(way)[0] for name, way in WAYS.items()}     # engines each flight key fires
        self.uses |= {"turn left": c.engines_for_turn(1)[0], "turn right": c.engines_for_turn(-1)[0]}
        self.able = c.abilities()
        self.loose = len(self.design.parts) - len(self.craft.parts)
        self.list_ships()

    def twins(self, x, y, rot=0):
        spots = [(x, y, rot)]
        if self.mirror and x:
            spots.append((-x, y, (-rot) % 4))
        return spots

    def paint(self, x, y):
        for cx, cy, rot in self.twins(x, y, self.rot):
            self.design.place(self.tool, cx, cy, rot)
        self.speaker.play("place")
        self.changed()

    def erase(self, x, y):
        if (x, y) in self.design.parts:
            self.speaker.play("remove")
        for cx, cy, _ in self.twins(x, y):
            self.design.remove(cx, cy)
        self.selected = [p for p in self.selected if p in self.design.parts.values()]
        self.changed()

    def rotate(self):
        if self.selected:
            self.remember()
            for p in self.selected:
                if p.kind != "command":
                    p.rot = (p.rot + 1) % 4
            self.changed()
        else:
            self.rot = (self.rot + 1) % 4

    def delete_selected(self):
        self.speaker.play("remove")
        self.remember()
        for p in self.selected:
            self.design.remove(p.x, p.y)
        self.selected = []
        self.changed()

    def bindable(self):
        return [p for p in self.selected if p.usable]

    def bind(self, key):
        """Give the key to the selected parts, or take it away if they all have it."""
        self.remember()
        parts = self.bindable()
        for p in parts:
            if p.weapon and not p.chosen:        # the pilot's key replaces the automatic number
                p.keys, p.chosen = [], True
        everyone = all(key in p.keys for p in parts)
        for p in parts:
            if everyone:
                p.keys.remove(key)
            elif key not in p.keys:
                p.keys.append(key)
        self.changed()
        action = self.controls.action(key)
        if action and not everyone:
            self.note = f"{key.upper()} also flies the ship ({action}), so it will do both"

    def clear_keys(self):
        self.remember()
        for p in self.selected:
            p.keys, p.chosen = [], False         # weapons get their number back
        self.changed()

    def flip_toggle(self):
        self.remember()
        on = not all(p.toggle for p in self.bindable())
        for p in self.bindable():
            p.toggle = on
        self.changed()

    # ------------------------------------------------------------ input

    def grid_area(self):
        w, h = pygame.display.get_surface().get_size()
        return pygame.Rect(LEFT, 0, w - LEFT - RIGHT, h)

    def to_px(self, x, y):
        c = self.grid_area().center
        return c[0] + (x - self.view[0]) * self.cell, c[1] - (y - self.view[1]) * self.cell

    def to_cell(self, pos):
        c = self.grid_area().center
        return (math.floor((pos[0] - c[0]) / self.cell + self.view[0] + 0.5),
                math.floor(-(pos[1] - c[1]) / self.cell + self.view[1] + 0.5))

    def handle(self, e):
        if e.type in (pygame.KEYUP, pygame.MOUSEBUTTONUP):
            self.put_away()                  # a browser page can close without a warning
        if e.type == pygame.KEYDOWN:
            self.key_down(e)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 2, 3):
            self.mouse_down(e)
        elif e.type == pygame.MOUSEBUTTONUP:
            if isinstance(self.drag, tuple):
                (x0, y0), (x1, y1) = self.drag, self.to_cell(e.pos)
                self.selected = [p for p in self.design.parts.values()
                                 if min(x0, x1) <= p.x <= max(x0, x1) and min(y0, y1) <= p.y <= max(y0, y1)]
            self.drag = None
        elif e.type == pygame.MOUSEMOTION:
            if self.drag == "pan":
                self.view[0] -= e.rel[0] / self.cell
                self.view[1] += e.rel[1] / self.cell
            elif self.drag in ("paint", "erase") and self.grid_area().collidepoint(e.pos):
                cell = self.to_cell(e.pos)
                if self.drag == "paint" and cell not in self.design.parts:
                    self.paint(*cell)
                elif self.drag == "erase" and cell in self.design.parts:
                    self.erase(*cell)
        elif e.type == pygame.MOUSEWHEEL:
            if pygame.mouse.get_pos()[0] < LEFT:
                self.scroll = max(0, min(len(self.names) - 1, self.scroll - e.y))
            else:
                self.cell = max(14, min(70, self.cell * 1.1 ** e.y))

    def key_down(self, e):
        name = pygame.key.name(e.key)
        if self.rebinding:
            if name in MODIFIERS - {"left shift", "right shift"} or not name:
                return
            if name in RESERVED:
                self.note = "" if name == "escape" else f"{name} is used by the game, pick another"
            else:
                self.controls.change(self.rebinding, name)
            self.rebinding = None
        elif self.keys_open and e.key == pygame.K_ESCAPE:
            self.keys_open = False
        elif self.typing:
            if e.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                self.named()
            elif e.key == pygame.K_BACKSPACE:
                self.design.name = self.design.name[:-1]
            elif e.unicode and (e.unicode.isalnum() or e.unicode in " -_") and len(self.design.name) < 20:
                self.design.name += e.unicode
        elif self.capture:
            if name in MODIFIERS - {"left shift", "right shift"} or not name:
                return
            self.capture = False
            if name in RESERVED:
                self.note = "" if name == "escape" else f"{name} is used by the game, pick another"
            else:
                self.bind(name)
        elif e.key == pygame.K_z and e.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
            self.undo_last()
        elif e.key == pygame.K_s and e.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
            self.save()
        elif e.key == pygame.K_ESCAPE:
            self.tool, self.selected, self.doomed = None, [], None
        elif e.key == pygame.K_r:
            self.rotate()
        elif e.key in (pygame.K_q, pygame.K_m):
            self.mirror = not self.mirror
        elif e.key in (pygame.K_x, pygame.K_DELETE, pygame.K_BACKSPACE) and self.selected:
            self.delete_selected()
        elif e.key in (pygame.K_e, pygame.K_k) and self.bindable():
            self.capture = True
        elif e.key == pygame.K_TAB:
            self.open_levels()
        elif e.key == pygame.K_RETURN:
            self.go()
        elif e.key == pygame.K_t:
            self.go(levels.TEST)

    def mouse_down(self, e):
        if self.typing:
            self.named()
        self.capture = False
        self.rebinding = None
        doomed = self.doomed
        if e.button == 1 and self.buttons.click(e.pos):
            if self.doomed == doomed:            # clicked something else
                self.doomed = None
            self.speaker.play("click")
            return
        self.doomed = None
        if self.keys_open:
            self.keys_open = False
            return
        if not self.grid_area().collidepoint(e.pos):
            return
        cell = self.to_cell(e.pos)
        part = self.design.parts.get(cell)
        if e.button == 2:
            self.drag = "pan"
        elif e.button == 3:
            self.drag = "erase"
            self.remember()
            self.erase(*cell)
        elif part:
            if pygame.key.get_mods() & pygame.KMOD_SHIFT:
                self.selected = [p for p in self.selected if p is not part] if part in self.selected \
                    else self.selected + [part]
            else:
                self.selected = [part]
        elif self.tool:
            self.drag, self.selected = "paint", []
            self.remember()
            self.paint(*cell)
        else:
            self.drag = cell

    def go(self, start=None):
        """Launch into the chosen level, or into another one."""
        if self.career and self.career.missing(self.design):
            self.note = "This ship has parts that you have not unlocked yet"
            return
        on_foot = getattr(start or self.start, "key", None) == "shotgun"
        if self.in_career and not self.craft.droplet and not missions.works(self.craft) and not on_foot:
            self.note = "Your ship needs an engine first"
            return
        self.put_away()
        self.speaker.play("launch")
        self.launch(self.design.flight_parts(), start or self.start)

    def choose(self, start):
        self.start = start

    def set(self, name, value):
        setattr(self, name, value)

    # ------------------------------------------------------------ drawing

    def update(self, dt):
        self.speaker.update(dt, {"space": 0.4})

    def draw(self, surf):
        surf.fill((12, 15, 24))
        self.buttons.clear()
        self.draw_grid(surf)
        self.draw_left(surf)
        self.draw_right(surf)
        area = self.grid_area()
        self.buttons.add(surf, (area.right - 112, area.top + 10, 100, 26), "Sound (F2)", lambda: self.speaker.set_options(True))
        if self.keys_open:
            self.draw_flight_keys(surf)

    def draw_grid(self, surf):
        area = self.grid_area()
        surf.set_clip(area)
        x0, y1 = self.to_cell(area.topleft)
        x1, y0 = self.to_cell(area.bottomright)
        for x in range(x0, x1 + 2):
            px = self.to_px(x - 0.5, 0)[0]
            pygame.draw.line(surf, (24, 29, 42), (px, area.top), (px, area.bottom))
        for y in range(y0, y1 + 2):
            py = self.to_px(0, y - 0.5)[1]
            pygame.draw.line(surf, (24, 29, 42), (area.left, py), (area.right, py))
        if self.mirror:
            cx = self.to_px(0, 0)[0]
            pygame.draw.line(surf, (40, 60, 90), (cx, area.top), (cx, area.bottom))

        lit = {(self.craft.parts[i].x, self.craft.parts[i].y): 0.4 + 1.0 * u for i, u in self.uses.get(self.peek, {}).items()}
        attached = {(p.x, p.y) for p in self.craft.parts}
        for cell, p in self.design.parts.items():
            centre = self.to_px(*cell)
            draw_part(surf, p, cell_mapper(centre, self.cell, p.rot), lit.get(cell, 0))
            box = pygame.Rect(0, 0, self.cell, self.cell)
            box.center = centre
            if cell not in attached:
                pygame.draw.rect(surf, BAD, box, 2)
            if p in self.selected:
                pygame.draw.rect(surf, ACCENT, box.inflate(2, 2), 3)
        if self.show_stress:
            for (a, b), load in zip(self.craft.joints, self.loads):
                mid = (self.craft.xy[a] + self.craft.xy[b]) / 2
                along = self.craft.xy[b] - self.craft.xy[a]
                w = 0.32
                p, q = (self.to_px(mid[0] + s * w * along[1], mid[1] + s * w * along[0]) for s in (-1, 1))
                pygame.draw.line(surf, load_color(load), p, q, 4)
        for p in self.design.parts.values():   # key labels
            if p.keys:
                x, y = self.to_px(p.x, p.y)
                label = " ".join(k.upper() for k in p.keys)
                r = text(surf, label, (x, y), INK, 17, "center")
                pygame.draw.rect(surf, (10, 12, 20), r.inflate(6, 4), border_radius=3)
                text(surf, label, (x, y), WARN, 17, "center")

        for p in self.selected if len(self.selected) < 5 else ():
            self.draw_line_of_fire(surf, p)
        mouse = pygame.mouse.get_pos()
        if area.collidepoint(mouse):
            cell = self.to_cell(mouse)
            if isinstance(self.drag, tuple):
                a, b = self.to_px(*self.drag), self.to_px(*cell)
                r = pygame.Rect(min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1]))
                pygame.draw.rect(surf, ACCENT, r.inflate(self.cell, self.cell), 2)
            elif self.tool and cell not in self.design.parts:
                for x, y, rot in self.twins(*cell, self.rot):
                    self.draw_line_of_fire(surf, Part(self.tool, x, y, rot))
                    draw_part(surf, Part(self.tool, x, y, rot), cell_mapper(self.to_px(x, y), self.cell * 0.8, rot))
        help_line = ("Press the key to add or remove  (Esc cancels)" if self.capture else
                     "Left click: place or select    Right click: remove    Drag empty space: box select    "
                     "Wheel: zoom    Middle drag: pan")
        text(surf, help_line, (area.centerx, area.bottom - 14), WARN if self.capture else DIM, 18, "midbottom")
        top = self.draw_briefing(surf, area) if self.in_career else 16
        if self.note:
            text(surf, self.note, (area.centerx, top), WARN, 22, "midtop")
        if self.in_career and len(self.design.parts) == 1 and not self.craft.droplet:
            for k, line in enumerate(("This is your command module. Pick parts on the left and build your ship around it.",
                                      "To lift off, put a fuel tank below it and a main thruster under the tank. Add a gun for the asteroids.")):
                text(surf, line, (area.centerx, area.bottom - 96 + 26 * k), INK, 21, "center")
        surf.set_clip(None)

    def free_ways(self, part):
        """The directions, as angles, that a weapon can fire in without its own ship in the way."""
        if part.kind not in weapons.BLOCKABLE:
            return []
        others = [p for p in self.design.parts.values() if (p.x, p.y) != (part.x, part.y)]
        spots = np.array([(p.x, p.y) for p in [part, *others]], float)
        solid = np.array([p.kind != "strut" for p in [part, *others]])
        ways = [math.atan2(part.facing[1], part.facing[0])] if part.kind == "missile" else [2 * math.pi * k / 72 for k in range(72)]
        return [a for a in ways if weapons.line_clear(spots, solid, 0, np.array([math.cos(a), math.sin(a)]))]

    def draw_line_of_fire(self, surf, part):
        """Green rays where a weapon can fire, and nothing where its own ship is in the way."""
        x, y = self.to_px(part.x, part.y)
        near, far = 0.7 * self.cell, 2.2 * self.cell
        for a in self.free_ways(part):
            c, s = math.cos(a), math.sin(a)
            pygame.draw.aaline(surf, (70, 150, 95), (x + c * near, y - s * near), (x + c * far, y - s * far))

    def draw_briefing(self, surf, area):
        """The next mission, how to build for it, and what the last win unlocked. Returns the y below it."""
        m, fresh = self.start, self.career.fresh
        box = pygame.Rect(0, 10, min(620, area.width - 20), self.briefing)
        box.centerx = area.centerx
        pygame.draw.rect(surf, PANEL, box, border_radius=8)
        pygame.draw.rect(surf, LINE, box, 1, border_radius=8)
        x, y = box.x + 14, box.y + 10
        text(surf, levels.title(m), (x, y), INK, 24)
        if m.key in self.career.done:
            text(surf, "done", (box.right - 14, y + 2), GOOD, 20, "topright")
        y = wrapped(surf, career.STEPS[m.key][1], (x, y + 22), box.width - 28, DIM, 19)
        if fresh:
            y = wrapped(surf, career.news(fresh), (x, y + 4), box.width - 28, WARN, 19)
        self.briefing = y + 8 - box.y              # its height, for the next frame
        return box.bottom + 8

    def draw_left(self, surf):
        h = surf.get_height()
        pygame.draw.rect(surf, PANEL, (0, 0, LEFT, h))
        pygame.draw.line(surf, LINE, (LEFT, 0), (LEFT, h))
        if self.career:
            half = (LEFT - 30) // 2
            self.buttons.add(surf, (12, 8, half, 26), "Career", lambda: self.switch(True), self.in_career)
            self.buttons.add(surf, (18 + half, 8, half, 26), "Test mode" if self.career.testing else "Sandbox", lambda: self.switch(False), not self.in_career)
        else:
            text(surf, "Parts", (14, 14), INK, 26)
        y = 40
        self.buttons.add(surf, (12, y, LEFT - 24, 26), "Select (Esc)", lambda: self.set("tool", None),
                         self.tool is None)
        y += 31
        shown = {title: open_ones for title, kinds in SECTIONS.items() if (open_ones := [k for k in kinds if not self.locked(k)])}      # no spoilers
        row = max(15, min(21, (h - 267 - 16 * len(shown)) // sum(map(len, shown.values()))))    # leaves room for some ships
        for title, kinds in shown.items():
            text(surf, title, (14, y), DIM, 17)
            y += 13
            for kind in kinds:
                r = self.buttons.add(surf, (12, y, LEFT - 24, row - 1), f"       {PART_TYPES[kind].name.removesuffix(' flight computer')}",
                                     lambda kind=kind: self.pick(kind), self.tool == kind, INK, "left")
                draw_part(surf, Part(kind, 0, 0), cell_mapper((r.x + 20, r.centery), 16, self.rot if self.tool == kind else 0))
                if self.in_career and kind in self.career.fresh:
                    text(surf, "new", (r.right - 6, r.centery), WARN, 17, "midright")
                y += row
            y += 3
        y += 4
        half = (LEFT - 30) // 2
        self.buttons.add(surf, (12, y, half, 26), "Rotate (R)", self.rotate)
        self.buttons.add(surf, (18 + half, y, half, 26), "Mirror (Q)", lambda: self.set("mirror", not self.mirror), self.mirror)
        y += 30
        self.buttons.add(surf, (12, y, half, 26), "Undo", self.undo_last)
        self.buttons.add(surf, (18 + half, y, half, 26), "Stress", lambda: self.set("show_stress", not self.show_stress),
                         self.show_stress)
        y += 34
        text(surf, "Ships", (14, y + 3), INK, 26)
        self.buttons.add(surf, (80, y, 60, 26), "New", self.new)
        self.buttons.add(surf, (LEFT - 72, y, 60, 26), "Save", self.save)
        y += 2
        if y + 28 + 28 * len(self.names) > h - 18:
            h -= 16
            text(surf, "wheel scrolls the list", (LEFT / 2, h + 12), DIM, 16, "midbottom")
        for name in self.names[self.scroll:]:
            y += 28
            if y > h - 26:
                break
            if name == self.doomed:
                text(surf, "Undo changes?" if Design.starter(name) else "Delete it?", (16, y + 13), WARN, 20, "midleft")
                self.buttons.add(surf, (LEFT - 104, y, 44, 26), "Yes", lambda name=name: self.delete_ship(name), color=BAD)
                self.buttons.add(surf, (LEFT - 56, y, 44, 26), "No", lambda: (self.set("doomed", None), self.set("note", "")))
                continue
            mine = name in self.saved
            self.buttons.add(surf, (12, y, LEFT - (54 if mine else 24), 26), name, lambda name=name: self.open(name), name == self.design.name)
            if mine:
                self.buttons.add(surf, (LEFT - 38, y, 26, 26), "x", lambda name=name: self.ask_delete(name), color=DIM)

    def draw_right(self, surf):
        w, h = surf.get_size()
        x, wide = w - RIGHT + 14, RIGHT - 28
        pygame.draw.rect(surf, PANEL, (w - RIGHT, 0, RIGHT, h))
        pygame.draw.line(surf, LINE, (w - RIGHT, 0), (w - RIGHT, h))
        name = self.design.name + ("|" if self.typing else "")
        self.buttons.add(surf, (x, 12, wide, 32), name, self.rename, self.typing)

        # numbers for the whole ship
        c = self.craft
        lift = sum(p.type.thrust for i, p in enumerate(c.parts)
                   if p.rot == 0 and (p.keys or p.kind in ENGINES) and not c.blocked[i])
        level = levels.find(getattr(self.start, "start", self.start))
        ratio = lift / (c.mass * level.gravity)
        peak = self.loads.max() if len(self.loads) else 0
        idle = sum(1 for p in self.design.parts.values()
                   if not p.keys and p.usable and p.kind not in ENGINES)
        blocked = sum(1 for i, p in enumerate(c.parts) if p.type.thrust and c.blocked[i])
        dry = sum(1 for i, p in enumerate(c.parts) if p.kind in ENGINES and p.kind != "ion" and not c.supplied(i))
        rows = [("Mass", f"{c.mass:.1f}", INK),
                ("Lift at launch", f"{ratio:.1f}x weight", INK if ratio > 1.1 else WARN),
                ("Full burn lasts", f"{c.burn_time():.0f} s", INK),
                ("Peak stress", f"{peak * 100:.0f}%", load_color(peak))]
        if warp.drive(c):
            rate = warp.safe_rate(c)
            rows.append(("Safe turn at warp speed", f"{rate:.0f}\u00b0 per second", INK if rate > 15 else WARN))
        y = 54
        for label, value, color in rows:
            text(surf, label, (x, y), DIM)
            text(surf, value, (x + wide, y), color, 20, "topright")
            y += 21
        starved = any(p.type.needs_power for p in c.parts) and not c.batteries
        problems = [
            (starved, "Needs a battery for its powered parts", WARN),
            (c.batteries and not any(p.type.solar for p in c.parts), "No solar panel: batteries only charge when landed", WARN),
            (self.loose, f"{self.loose} loose part(s) will be left behind", BAD),
            (idle, f"{idle} part(s) have no key", WARN),
            (dry, f"{dry} engine(s) have no fuel tank joined on", WARN),
            (blocked, f"{blocked} engine(s) blocked by the part behind", WARN),
            (ratio <= 1 and level.grounded and not c.droplet and not c.wheels.any(), f"Too weak to lift off {level.name}, add thrusters", WARN),
            (peak > 1, "Red welds will snap at full thrust", BAD),
        ]
        for wrong, message, color in problems:
            if wrong:
                text(surf, message, (x, y), color, 18)
                y += 19

        y = self.draw_flying(surf, x, y + 6, wide)
        if self.selected:
            y = self.draw_selection(surf, x, y, wide)
        elif self.tool:
            text(surf, PART_TYPES[self.tool].name, (x, y), INK, 24)
            y = wrapped(surf, PART_TYPES[self.tool].blurb, (x, y + 24), wide) + 10

        text(surf, "Part keys", (x, y), INK, 26)
        text(surf, "click to select the parts", (x + wide, y + 4), DIM, 16, "topright")
        y += 26
        for key, parts in self.design.key_groups().items():
            if y > h - 164:
                break
            kinds = {}
            for p in parts:
                kinds[p.action] = kinds.get(p.action, 0) + 1
            label = f"{key.upper()}:  " + ", ".join(f"{n}x {k}" for k, n in kinds.items())
            if len(label) > 36:
                label = label[:34] + "..."
            self.buttons.add(surf, (x, y, wide, 26), label, lambda parts=parts: self.set("selected", list(parts)),
                             bool(self.selected) and set(map(id, parts)) == set(map(id, self.selected)), align="left")
            y += 30

        text(surf, levels.title(self.start), (x, h - 126), INK)
        half = (wide - 6) // 2
        self.buttons.add(surf, (x, h - 102, half, 34), "Test flight (T)", lambda: self.go(levels.TEST))
        self.buttons.add(surf, (x + half + 6, h - 102, half, 34), "Missions (Tab)" if self.in_career else "Levels (Tab)", self.open_levels)
        self.buttons.add(surf, (x, h - 60, wide, 46), "LAUNCH (Enter)", self.go, True)

    def draw_flying(self, surf, x, y, wide):
        """The keys that push and turn, red where nothing can do it. Pointing at one lights up its engines."""
        text(surf, "Flying", (x, y), INK, 26)
        self.buttons.add(surf, (x + wide - 130, y - 2, 130, 24), "Flight keys...",
                         lambda: self.set("keys_open", not self.keys_open), self.keys_open)
        y += 27
        half, self.peek = (wide - 6) // 2, None
        for i, name in enumerate(("forward", "back", "left", "right", "turn left", "turn right")):
            works = self.able["turn" if name in ("turn left", "turn right") else name] > 0 or self.craft.wheels.any() and name in ("left", "right", "back")
            r = self.buttons.add(surf, (x + i % 2 * (half + 6), y + i // 2 * 27, half, 24),
                                 f"{self.controls.keys[name].upper()}  {ACTIONS[name][0].lower()}",
                                 lambda name=name: self.select_engines(name), color=INK if works else BAD, align="left")
            if r.collidepoint(pygame.mouse.get_pos()):
                self.peek = name
        y += 83
        if self.locked("balance"):
            return y
        fitted = aboard(self.craft, "steady")
        on = self.controls.steady and fitted
        self.buttons.add(surf, (x, y, wide, 26), f"Auto-balance: {'on' if on else 'off' if fitted else 'no computer for it'}", self.flip_balance, on)
        return y + 36

    def flip_balance(self):
        self.controls.steady = not self.controls.steady
        self.controls.save()

    def select_engines(self, name):
        spots = {(self.craft.parts[i].x, self.craft.parts[i].y) for i in self.uses[name]}
        self.selected = [p for cell, p in self.design.parts.items() if cell in spots]

    def explain(self, name):
        """What a flight key will do on this ship, and whether that is a problem."""
        engines = [self.craft.parts[i] for i in self.uses.get(name, ())]
        kinds = {}
        for p in engines:
            kinds[p.type.name.lower()] = kinds.get(p.type.name.lower(), 0) + 1
        fires = ", ".join(f"{n}x {kind}" for kind, n in kinds.items())
        best = max(self.able[way] for way in WAYS)
        level = levels.find(getattr(self.start, "start", self.start))
        if name in WAYS:
            wheels = int(self.craft.wheels.sum())
            if wheels and name != "forward":
                return f"{'Brakes' if name == 'back' else 'Drives'} on the ground with {wheels}x wheel" + (f". In flight {fires}" if fires else ""), False
            if not engines:
                return "No automatic engine can push this way", True
            return f"{fires}  ({self.able[name] / self.craft.mass / level.gravity:.1f}x weight)", False
        if name in ("turn left", "turn right"):
            return "reaction wheel" + (f", {fires}" if fires else ""), False
        if name in NEEDS and not aboard(self.craft, name):
            return f"Needs a {PART_TYPES[NEEDS[name]].name.lower()} on the ship", True
        if name == "follow" and best == 0:
            return "Needs an engine on automatic", True
        if name == "hover" and best < 1.05 * self.craft.mass * level.gravity:
            return f"Too weak to hover at {level.name if level.grounded else 'Home'}. May work on small moons" if best else "Needs an engine on automatic", True
        return {"steady": f"Now {'on' if self.controls.steady else 'off'}. Stops the ship turning whenever you are not", "follow": "Put the mouse on a ship, rock or planet first. Ends when you push or turn",
                "hover": "Stops and holds still. Then forward climbs, back lands softly, sideways drifts"}[name], False

    def draw_flight_keys(self, surf):
        """Every flight key, what it does on this ship, and a button to change it."""
        area, row = self.grid_area(), 46
        names = [name for name in ACTIONS if not (name in NEEDS and self.locked(NEEDS[name]))]      # no spoilers
        box = pygame.Rect(0, 0, min(640, area.width - 20), 104 + row * len(names))
        box.center = area.center
        pygame.draw.rect(surf, PANEL, box, border_radius=8)
        pygame.draw.rect(surf, LINE, box, 1, border_radius=8)
        text(surf, "Flight keys", (box.x + 20, box.y + 16), INK, 28)
        self.buttons.add(surf, (box.right - 150, box.y + 12, 130, 28), "Usual keys", self.controls.reset)
        below = wrapped(surf, "The flight computer fires whichever engines can do what you ask. Give an engine its own key "
                        "to run it by hand instead. Click a key to change it.", (box.x + 20, box.y + 46), box.width - 40)
        for i, name in enumerate(names):
            y = below + 10 + row * i
            waiting = self.rebinding == name
            self.buttons.add(surf, (box.x + 20, y, 110, 34), "Press a key" if waiting else self.controls.keys[name].upper() or "none",
                             lambda name=name: self.set("rebinding", name), waiting)
            what, wrong = self.explain(name)
            text(surf, ACTIONS[name][0], (box.x + 146, y), INK)
            text(surf, what, (box.x + 146, y + 19), BAD if wrong else DIM, 17)
            if name not in MANEUVERS and pygame.Rect(box.x, y, box.width, row).collidepoint(pygame.mouse.get_pos()):
                self.peek = name

    def draw_selection(self, surf, x, y, wide):
        sel = self.selected
        kinds = {p.kind for p in sel}
        title = sel[0].type.name if len(sel) == 1 else f"{len(sel)} parts selected"
        text(surf, title, (x, y), INK, 24)
        y += 24
        if len(kinds) == 1:
            y = wrapped(surf, sel[0].type.blurb, (x, y), wide)
            if sel[0].runs_on:
                y = wrapped(surf, f"Runs on {sel[0].runs_on}.", (x, y), wide, INK)
        if len(sel) == 1 and sel[0].kind in weapons.BLOCKABLE:
            share = len(self.free_ways(sel[0])) / (1 if sel[0].kind == "missile" else 72)
            y = wrapped(surf, "Your own ship is in its way. Turn it or move it." if not share else "Nothing in its way." if share > 0.99 else
                        f"Can fire in {100 * share:.0f}% of directions, shown in green. Your own ship blocks the rest.", (x, y), wide, INK if share else BAD)
        y += 6
        half = (wide - 6) // 2
        parts = self.bindable()
        engines = [p for p in parts if p.kind in ENGINES]
        if engines:
            auto = sum(p.automatic for p in engines)
            text(surf, "Automatic: the flight computer runs it" if auto == len(engines) else
                 "Manual: only its own key fires it" if not auto else f"{auto} automatic, {len(engines) - auto} manual",
                 (x, y), ACCENT, 18)
            y += 20
        if parts:
            keys = sorted({k for p in parts for k in p.keys})
            text(surf, "Keys: " + (", ".join(k.upper() for k in keys) or "none"), (x, y), WARN if keys else DIM)
            y += 22
            self.buttons.add(surf, (x, y, half, 30), "Press a key..." if self.capture else "Add key (E)",
                             lambda: self.set("capture", True), self.capture)
            self.buttons.add(surf, (x + half + 6, y, half, 30), "Automatic" if all(p.kind in ENGINES or p.weapon for p in parts) else "Clear keys",
                             self.clear_keys)
            y += 36
            if any(not p.automatic for p in engines):
                on = all(p.toggle for p in parts)
                self.buttons.add(surf, (x, y, wide, 28), "Mode: tap on / tap off" if on else "Mode: hold to fire",
                                 self.flip_toggle, on)
                y += 34
        if kinds != {"command"}:
            self.buttons.add(surf, (x, y, half, 28), "Rotate (R)", self.rotate)
            self.buttons.add(surf, (x + half + 6, y, half, 28), "Delete (X)", self.delete_selected)
            y += 34
        return y + 8
