"""The flight screen: camera, map, instruments and pilot input."""
import copy
import math
import random
from types import SimpleNamespace

import numpy as np
import pygame

import air
import comet
import doom
import archangel
import arrival
import career
import controls
import fort
import kraken
import cattle
import droplet
import ending
import harpoon
import intro
import lightning
import tractor
import visitors
import missiles
import mining
import missions
import music
import rail
import sights
import sound
import warp
import whale
import weapons
from base import PAD
from computer import SIDES, Computer, aboard
from craft import perp
from levels import TEST, make_world
from parts import WEAPONS, draw_part
from queen import PIECES
from spiders import Egg, Thread, Weaver, Web
from ui import ACCENT, BAD, INK, WARN, Buttons, draw_claws, draw_cross, draw_ring, load_color, text
from world import DT

SMOOTH = pygame.BLEND_ALPHA_SDL2      # for see-through pictures: looks the same as without, but is four times as fast in a browser
DIM = (185, 192, 208)   # brighter than the hangar grey, to stay readable over planets
PICK_PIXELS = 45    # how close to a target the mouse must be to lock on
CLOSEST = 16.0      # pixels per unit when zoomed in all the way
PLASMA = (225, 120, 255)
HOLE_RIM, GOLD = (255, 170, 90), (246, 200, 70)
GOOD, WARP_BLUE = (110, 225, 130), (120, 205, 255)
ALERT, LAST_CALL = 9.0, 45.0      # the comet warning shows for this long at the start, and again when this is left
ANGEL_ZOOM = 2.4    # the archangel does not fit on the screen otherwise
ICON_ZOOM = 2.0     # below this many pixels per unit the ship is drawn as a marker
HELP = [("Engines", "run by the flight computer, unless you gave one its own key"),
        ("Left mouse", "fire the chosen weapons at the mouse"),
        ("Weapon keys", "choose which weapons the mouse fires"),
        ("Red mark", "point there and the shot meets its target, if neither of you changes course"),
        ("F", "fly to what the mouse is on and stay with it (default key)"),
        ("Missiles", "hold the click on a target to lock, let go to launch"), ("Rail gun", "hold the click to arm it, let go to fire; the longer, the faster"),
        ("Your part keys", "listed bottom left"),
        ("Harpoon", "click to shoot, hold the click to wind in, right click to let go"),
        ("Archangel", "hold the click to smite with lightning"),
        ("Tractor beam", "hold the click to pull something in, click elsewhere to throw it, right click to let go"),
        ("T", "warp drive (default key): warms up, then click where to go. Touch nothing, and turn gently"),
        ("Mouse wheel", "zoom"), ("Compass", "arrows point to planets, put the mouse on it for their names. The button under it turns the view"),
        ("Warnings", "whatever is going to hit you is marked with the seconds left, at the screen's edge if it is further out"),
        ("Tab", "map on or off; drag to look around, wheel to zoom"),
        ("F5", "start this mission again"),
        ("F2, F3 / F4", "sound options, volume down / up"), ("Space", "at the hangar: go in and change your ship"), ("Esc", "pause, with a menu"), ("F1", "close this help")]
HELP_FOR = {"Missiles": "missile", "Rail gun": "rail", "Harpoon": "harpoon", "Tractor beam": "tractor", "T": "warpdrive", "F": "trajectory"}      # only shown to ships that have one


def make_stars():
    """Three repeating tiles, drawn at different scroll speeds for depth.
    Star positions are kept too, so a black hole can bend them one by one."""
    layers = []
    for count, drift, bright in ((420, 0.02, 95), (180, 0.06, 150), (60, 0.15, 230)):
        tile = pygame.Surface((1024, 1024))
        stars = []
        for _ in range(count):
            v = int(bright * random.uniform(0.6, 1.0))
            color, spot = (v, v, min(255, v + 15)), (random.randrange(1024), random.randrange(1024))
            pygame.draw.circle(tile, color, spot, 1 if bright < 200 else random.choice((1, 1, 2)))
            stars.append((*spot, color))
        tile = tile.convert()
        tile.set_colorkey((0, 0, 0), pygame.RLEACCEL)       # skips the empty space between the stars, which is nearly all of it
        layers.append((tile, drift, stars))
    return layers


CLOUD_CELL, CLOUD_DRIFT = 4, 0.015     # pixels per point of the clouds, and how fast they scroll


def make_clouds(n=256):
    """Faint wisps of gas behind the stars, as a repeating picture. Their threads show how space bends."""
    dice = np.random.default_rng(5)
    kx, ky = np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n, indexing="ij")
    k = np.maximum(np.hypot(kx, ky), 1)
    def noise(power, least):
        wave = np.fft.ifft2(np.fft.fft2(dice.normal(size=(n, n))) * (k >= least) / k ** power).real
        return wave / wave.std()
    threads = np.exp(-(noise(1.9, 3) / 0.22) ** 2) + 0.6 * np.exp(-(noise(1.7, 6) / 0.2) ** 2)
    patches = np.clip(0.7 + 0.3 * noise(2.2, 1), 0.3, 1.2)
    hue = np.clip(0.5 + 0.4 * noise(2.2, 1), 0, 1)[..., None]
    glow = (patches * (0.25 + threads))[..., None] * (hue * (34, 18, 50) + (1 - hue) * (10, 28, 46))
    return np.clip(glow + (4, 5, 12), 0, 90).astype(np.uint8)


NEXT_WAIT = 6.0                        # seconds between a win and the next mission of the same level


class Flight:
    def __init__(self, parts_factory, start, leave, speaker, keys=None, won=None, reached=lambda mission: True):
        self.controls = keys or controls.Controls()
        self.parts_factory, self.start, self.leave = parts_factory, start, leave
        self.speaker, self.won = speaker, won      # won(mission) returns the parts a career win unlocks
        self.reached = reached                     # whether the pilot may fly a mission yet
        self.stars, self.clouds = make_stars(), make_clouds()
        size = [CLOUD_CELL * n for n in self.clouds.shape[:2]]
        self.cloud_tile = pygame.transform.smoothscale(pygame.surfarray.make_surface(self.clouds), size).convert()
        self.armed = None          # key of the weapon group last chosen for the mouse
        self.restart()

    def restart(self):
        self.world = make_world(self.parts_factory(), self.start)
        self.intro = intro.begin(self.world)       # the scene before a boss fight
        self.computer = Computer(self.controls)
        self.sight = sights.Sight()
        self.held, self.trigger, self.smiting = set(), False, False
        self.zoom_before = None                    # the pilot's own zoom, while the ending is played
        self.shown_zoom = self.zoom = self.world.zoom
        if self.world.player.angel:
            self.shown_zoom = self.zoom = min(self.zoom, ANGEL_ZOOM)
        self.pressed = 0.0                         # how long the button has been held, when flying the droplet or in warp
        self.warping, self.lid = False, 0.0
        self.dark = None           # see draw_dread
        self.map_zoom = self.world.map_zoom
        self.map, self.pan = False, np.zeros(2)
        self.clock = 0.0
        self.cam = self.world.player.pos.copy()
        self.lean = float(self.controls.ship_up or self.world.player.walker)   # 0 when north is up, 1 when the ship points up, in between while that changes
        self.heading = self.world.player.angle
        self.turn_view(0.0)
        self.messages, self.path, self.path_age = [], ([], None), 99
        self.gains, self.theme = (), None          # theme: the music that is wanted, see music.py
        self.help = self.recorded = False          # recorded: this flight's mission is saved as done
        self.saved, self.docked = None, True       # the world at the last landing at the hangar, and whether the ship has stayed there since
        self.paused, self.choices = False, Buttons()       # the menu on Esc
        self.next_wait, self.flash = 0.0, 0.0      # seconds until the next mission starts, and of white light after a change of place

    def comes_next(self, run):
        """The mission that follows in the same level. In the sandbox there is none if it is still locked."""
        m = missions.follows(run.mission)
        return m if m and self.reached(m) else None

    def save_point(self):
        """Remember the world as it is now, with the ship at the hangar. Leaving anywhere else goes back to this."""
        self.saved = copy.deepcopy(self.world)

    def watch_landings(self):
        """Every landing at the hangar saves the flight."""
        world = self.world
        if self.start == TEST:
            return
        if self.at_hangar and not self.docked:
            self.docked = True
            if world.peril and world.peril.threats:            # it might be too late to stop it from here
                world.events.append("The flight is not saved while the comet is coming")
            else:
                self.save_point()
                world.events.append("Flight saved")
        elif self.docked and not (world.player and world.base and world.away(world.base.pos) < 200):
            self.docked = False

    def go_home(self):
        """After a win, from wherever the ship is or was lost: a whole one waits at the hangar."""
        self.paused = False
        world = self.world
        world.crafts = [c for c in world.crafts if c is world.player or c.command or math.hypot(*(c.pos - world.base.pos)) > PAD]
        world.refit(self.parts_factory())
        world.player.landed = True
        self.settle()
        self.leave()

    def settle(self):
        """The ship is suddenly at the hangar."""
        self.zoom_before, self.warping, self.dark, self.docked = None, False, None, True
        self.cam = self.world.player.pos.copy()

    @property
    def can_go_home(self):
        """Whether the mission is won, so that Space leads to the hangar from anywhere."""
        run = self.world.mission
        return bool(run and run.done and self.recorded and self.world.base and not self.world.doom and not self.scene)

    def record(self):
        """Save the win of the mission that is done."""
        run = self.world.mission
        self.recorded = True
        missions.complete(run.mission)
        if self.won:
            self.gains = self.won(run.mission)
        if self.comes_next(run):
            self.start, self.next_wait = self.comes_next(run), NEXT_WAIT

    def enter(self):
        """Into the hangar that the ship stands at. This saves a mission that is won."""
        run = self.world.mission
        if run and not self.world.doom:
            run.touch_down(self.world)
            if run.done and not self.recorded:
                self.record()
        self.leave()

    def give_up(self):
        """Back to how everything was at the last landing at the hangar. Without one, the mission starts again."""
        self.paused = False
        if self.saved:
            self.world, self.saved, self.intro = self.saved, None, None
            self.next_wait = float(bool(self.world.mission and (self.world.mission.done or self.world.mission.mission is not self.start)))      # then the next one was about to start
            self.settle()
        self.leave()

    @property
    def lost(self):
        return self.world.player is None or self.world.doom is not None and self.world.doom.over

    def pause(self, on=True):
        self.paused, self.help = on, False
        self.drop_keys()

    def pause_menu(self):
        """What the menu offers: (label, what it does), and a line about what the last one costs."""
        run = self.world.mission
        items = [("Keep flying (Esc)", lambda: self.pause(False)), ("Keys and help (F1)", lambda: (self.pause(False), setattr(self, "help", True))),
                 ("Sound (F2)", lambda: self.speaker.set_options(True)),
                 ("Start this mission again (F5)" if run else "Start again (F5)", self.restart)]
        if self.start == TEST:
            return items + [("End the test flight", self.leave)], ""
        if self.at_hangar:
            return items + [("Into the hangar", self.enter)], ""
        if self.can_go_home:
            return items + [("To the hangar", self.go_home)], "Your win is saved."
        if self.saved:
            return items + [("Back to your last hangar visit", self.give_up)], "You lose everything since you last landed there."
        return items + [("Back to the hangar", self.give_up)], "You have not landed there yet, so nothing of this flight is kept."

    def go_on(self):
        """Start the next mission of the level, usually right where the last one ended."""
        if self.start.start == self.world.mission.mission.start:
            self.world.mission = missions.Run(self.start, self.world)
            if self.at_hangar:
                self.save_point()
        else:
            self.saved = None
            walked = self.world.player.walker
            parts = self.parts_factory() if walked else self.world.player.parts        # the same ship, with whatever is left of it
            old, self.world = self.world, make_world(parts, self.start)
            if hasattr(self.world, "join"):                  # the same place, so nothing seems to happen
                self.world.join(old)
            else:
                self.world.score, self.flash = old.score, 1.0
                self.computer, self.map, self.map_zoom = Computer(self.controls), False, self.world.map_zoom
                self.trigger = self.smiting = False
            if walked:
                self.zoom = self.world.zoom
            self.path_age = 99
        self.recorded, self.gains, self.next_wait = False, (), 0.0
        self.intro = intro.begin(self.world)
        self.world.events.append(f"{missions.label(self.start)}: {self.start.name}")

    def drop_keys(self):
        """Forget the keys that are held, when something else is about to take the input."""
        self.held.clear()
        self.trigger = self.smiting = False

    @property
    def at_hangar(self):
        """Whether the ship can go into the hangar and come out again without losing this flight."""
        return self.world.player is not None and self.world.at_base() and not self.world.doom and not self.world.player.walker

    def come_out(self, parts_factory):
        """Fly on with a ship that was changed in the hangar."""
        self.parts_factory = parts_factory
        self.world.refit(parts_factory())
        if self.next_wait > 0:
            self.next_wait = 0.0
            self.go_on()
        self.computer = Computer(self.controls)
        self.sight = sights.Sight()
        self.held.clear()
        self.trigger = self.smiting = self.map = False
        self.pan, self.path_age = np.zeros(2), 99
        self.docked = False                  # it is saved again as soon as it stands there

    # ------------------------------------------------------------ input

    def handle(self, e):
        if self.paused:
            if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                self.pause(False)
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_F5:
                self.restart()
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_F1:
                self.pause(False)
                self.help = True
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                self.choices.click(e.pos)
        elif e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self.pause()
            elif e.key == pygame.K_SPACE and self.start != TEST and not self.help and (self.lost or self.at_hangar or self.can_go_home):
                self.enter() if self.at_hangar else self.go_home() if self.can_go_home else self.give_up()
            elif e.key in (pygame.K_F5, pygame.K_BACKSPACE):
                self.restart()
            elif e.key == pygame.K_TAB:
                self.map, self.pan = not self.map, np.zeros(2)
            elif e.key == pygame.K_F1:
                self.help = not self.help
            else:
                name = pygame.key.name(e.key)
                self.held.add(name)
                if not self.help:
                    self.fly_key(self.controls.action(name))
                    self.choose_weapons(name)
                    self.world.press(name)
        elif e.type == pygame.KEYUP:
            self.held.discard(pygame.key.name(e.key))
        elif e.type == pygame.WINDOWFOCUSLOST:
            self.held.clear()
            self.trigger = self.smiting = False
            self.world.targeting = None
            rail.disarm(self.world.player)
        elif e.type == pygame.MOUSEBUTTONDOWN and self.scene:
            self.scene.skip(self.world)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.world.player and not self.world.player.walker and self.view_button().collidepoint(e.pos):
            self.controls.ship_up = not self.controls.ship_up
            self.controls.save()
            self.speaker.play("click")
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and (not self.map or self.world.warp and self.world.player):
            if self.world.player and self.world.player.angel:
                self.smiting = True
            elif self.world.player and (self.world.player.droplet or self.world.warp):
                self.set_pick_radius()
                self.seek()
                self.trigger, self.pressed = True, 0.0
            else:
                self.trigger = True
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 3:
            self.let_go()
        elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
            self.trigger = self.smiting = False
        elif e.type == pygame.MOUSEWHEEL and self.map:
            least = self.world.least_zoom
            self.map_zoom = max(least, min(max(3.0, 5 * least), self.map_zoom * 1.2 ** e.y))
        elif e.type == pygame.MOUSEWHEEL:
            self.zoom = max(self.widest(), min(max(CLOSEST, self.world.zoom), self.zoom * 1.15 ** e.y))
        elif e.type == pygame.MOUSEMOTION and self.map and e.buttons[0] and not self.trigger:
            self.pan += self.unturned((-e.rel[0], e.rel[1])) / self.shown_zoom

    @property
    def scene(self):
        """The scene before or after the last fight, while it is played."""
        return next((s for s in (self.intro, self.world.doom, self.world.arrival, self.world.sting, self.world.ending) if s and not s.over), None)

    def play_scene(self):
        """Move the view to where the ending takes place, and back afterwards."""
        scene = self.scene
        if scene is None:
            if self.zoom_before:
                self.zoom, self.zoom_before, self.pan = self.zoom_before, None, np.zeros(2)
            return
        self.zoom_before = self.zoom_before or self.zoom
        self.map = self.trigger = self.smiting = False
        near = pygame.display.get_surface().get_height() / (260 if scene is self.world.ending else getattr(scene, "span", 640))
        self.zoom = self.zoom_before * (near / self.zoom_before) ** scene.focus
        self.pan = (scene.middle - self.cam) * scene.focus

    def fly_key(self, action):
        """A flight key went down. Pushing and turning act for as long as it is held, see update."""
        if self.world.player and self.world.player.walker:
            return
        if action in controls.MANEUVERS:
            self.computer.choose(self.world, action, self.under_mouse() if action == "follow" else None)
            self.speaker.play("click")
        elif action in SIDES and self.world.player and self.computer.mode != "hover":
            drives = action != "forward" and self.world.player.wheels.any() and self.world.player.landed
            if not drives and self.computer.able(self.world, self.world.player)[action] == 0:
                self.world.events.append(f"No working automatic engine pushes {action}")

    def under_mouse(self):
        """What the mouse is on or near: a ship or rock, as radar.token, or a planet."""
        self.set_pick_radius()
        aim, reach = self.pointer(), self.world.pick_radius
        track = self.world.radar.pick(aim, reach)
        planet = min(self.world.bodies, key=lambda b: math.hypot(*(b.pos - aim)) - b.radius)
        if track is None and math.hypot(*(planet.pos - aim)) < planet.radius + reach:
            return planet
        return track and track.token

    @property
    def weapon(self):
        """The kind of weapon the mouse aims now, for its pointer and marks."""
        craft = self.world.player
        if craft is None or craft.droplet or craft.angel or self.map or self.world.warp:
            return None
        key = self.chosen_weapons()
        return sights.kind_of({p.kind for p in craft.parts if p.weapon and key in p.keys})

    def weapon_groups(self):
        """The keys that select weapons, and the kinds of weapon each one selects."""
        groups = {}
        for p in self.world.player.parts if self.world.player else ():
            for k in p.keys if p.weapon else ():
                groups.setdefault(k, set()).add(WEAPONS[p.kind])
        return dict(sorted(groups.items()))

    def chosen_weapons(self):
        """Key of the group the mouse fires, or None on an unarmed ship."""
        groups = self.weapon_groups()
        return self.armed if self.armed in groups else next(iter(groups), None)

    def choose_weapons(self, key):
        if key in self.weapon_groups() and key != self.chosen_weapons():
            self.armed = key
            self.world.targeting = None        # changing weapons never fires anything
            rail.disarm(self.world.player)
            self.speaker.play("click")

    def let_go(self):
        """The right button: works the tractor beam if that is chosen, otherwise lets go of whatever is held."""
        world, key = self.world, self.chosen_weapons()
        if world.player is None or world.warp:
            return
        if any(key in p.keys for p in tractor.beams(world.player)):
            self.set_pick_radius()
            tractor.hold(world, self.pointer())
        else:
            harpoon.release(world)
            world.tractor = None

    def seek(self):
        """Send the droplet, or a ship in a warp bubble, to where the mouse is."""
        if self.world.warp:                        # to the place itself, not into what is there
            place = self.pointer()
            if self.map:   # but on the map a planet is a dot, so stop next to it
                hit = min(self.world.bodies, key=lambda b: math.hypot(*(b.pos - place)) - b.radius)
                if math.hypot(*(hit.pos - place)) < hit.radius + 12 / self.shown_zoom:
                    place = warp.stop_short(self.world, hit, self.world.player.pos)
            self.world.course = droplet.Course(place)
        else:
            droplet.seek(self.world, self.pointer())

    def set_pick_radius(self):
        self.world.pick_radius = PICK_PIXELS / self.shown_zoom

    def update(self, dt):
        self.messages = [(m, t - dt) for m, t in self.messages if t > dt]
        if self.help or self.paused:
            self.speaker.update(dt, {"space": 0.6}, self.theme)
            return
        stick = {self.controls.action(key) for key in self.held}
        self.set_pick_radius()
        if self.world.course:
            self.pressed += dt
            if stick - {None, "steady"} and not self.world.warp:             # flown by hand again
                self.world.course = None
            elif self.trigger and self.pressed > 0.25 and not self.map:        # the button is held: keep after the mouse
                self.seek()
        if self.intro:                                 # the world waits
            self.intro.update(self.world, dt)
            self.world.time += dt
            for s in self.world.sparks:
                s[0], s[1], s[4] = s[0] + s[2] * dt, s[1] + s[3] * dt, s[4] - dt
            self.world.sparks = [s for s in self.world.sparks if s[4] > 0]
            self.clock = 0.0
            if self.intro.over:
                self.intro = None
        self.clock = min(self.clock + (0.0 if self.intro else dt), 3 * DT)      # never fall into a catch-up spiral
        while self.clock >= DT * 0.99:
            self.clock -= DT
            riding = self.world.whale and self.world.whale.saddle
            if self.world.warp and not self.world.warp.warming or riding:
                self.computer.mode = self.computer.heading = None
            elif self.warping and not self.world.warp:                                # the click that steered it must not fire a weapon now
                self.trigger = False
            self.warping = self.world.warp is not None
            if riding or self.world.player and self.world.player.walker:
                ways = ("right" in stick or "turn right" in stick) - ("left" in stick or "turn left" in stick), int("forward" in stick)
                push, turn = (0.0, 0.0) if riding else ways, None
            else:
                push, turn = self.computer.fly(self.world, stick)
            if self.world.player and self.world.player.walker:
                self.world.player.trigger = self.trigger
            self.world.hold(self.held, turn, self.pointer(), self.chosen_weapons() if self.trigger else None, push)
            if self.smiting and self.world.player and self.world.player.angel:
                lightning.smite(self.world, self.world.player, self.pointer())
            self.world.step()
        run = self.world.mission
        if run and run.done and not self.recorded:
            self.record()
            if self.world.player and self.world.player.walker:       # through the door of the hangar, to the ship builder
                self.speaker.play_from(self.cam, self.world.noises)
                self.leave()
                return
        self.sight.update(self.world, self.weapon, self.chosen_weapons(), self.pointer(), self.world.pick_radius, dt)
        self.watch_landings()
        self.flash = max(0.0, self.flash - dt)
        if self.next_wait > 0 and self.world.player and run.mission.flows:        # otherwise it starts from the hangar
            self.next_wait -= dt
            if self.next_wait <= 0:
                self.go_on()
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
            if craft.walker or self.world.warp and not self.world.warp.warming:
                self.path, self.path_age = ([], None), 99
        self.play_scene()
        self.theme = music.theme(self.world)
        self.speaker.update(dt, sound.flight_loops(self.world, self.cam), self.theme)
        self.speaker.play_from(self.cam, self.world.noises)
        self.world.noises.clear()
        target = self.map_zoom if self.map else self.zoom
        self.shown_zoom *= (target / self.shown_zoom) ** min(1.0, dt * 12)
        self.turn_view(dt)

    def turn_view(self, dt):
        """Turn the picture with the ship if the pilot wants that. The map and the ending always have north up."""
        on_foot = self.world.player is not None and self.world.player.walker         # the ground stays level on foot
        ship_up = (self.controls.ship_up or on_foot) and not self.map and not self.scene
        self.lean = min(1.0, self.lean + 4 * dt) if ship_up else max(0.0, self.lean - 4 * dt)
        if self.world.player:
            self.heading = self.world.player.angle
        self.turn = -math.remainder(self.heading, 2 * math.pi) * ending.smooth(self.lean)      # how far the world is turned on the screen
        if self.intro and self.intro.upright is not None:
            self.turn += math.remainder(math.pi / 2 - self.intro.upright, 2 * math.pi) * self.intro.focus

    # ------------------------------------------------------------ drawing

    def turned(self, v):
        """A direction in the world as it is on the screen, with y still pointing up."""
        c, s = math.cos(self.turn), math.sin(self.turn)
        return np.array([c * v[0] - s * v[1], s * v[0] + c * v[1]])

    def unturned(self, v):
        """The other way round: a direction on the screen as it is in the world."""
        c, s = math.cos(self.turn), math.sin(self.turn)
        return np.array([c * v[0] + s * v[1], c * v[1] - s * v[0]])

    def px(self, p):
        x, y, z = p[0] - self.eye[0], p[1] - self.eye[1], self.shown_zoom
        if self.turn:
            c, s = math.cos(self.turn), math.sin(self.turn)
            x, y = c * x - s * y, s * x + c * y
        return self.mid[0] + x * z, self.mid[1] - y * z

    def centre(self):
        """The point in the world in the middle of the screen."""
        return (self.world.player.pos if self.world.player else self.cam) + self.pan

    def pointer(self):
        """The point in the world under the mouse, moving with the ship."""
        x, y = pygame.mouse.get_pos()
        w, h = pygame.display.get_surface().get_size()
        return self.centre() + self.unturned((x - w / 2, h / 2 - y)) / self.shown_zoom

    def widest(self):
        """The zoom at which the screen is as high as what radar follows."""
        h = pygame.display.get_surface().get_height()
        return h / 2 / self.world.radar_range

    def visible(self, p, radius):
        x, y = self.px(p)
        r = radius * self.shown_zoom
        return -r < x < self.size[0] + r and -r < y < self.size[1] + r

    def draw(self, surf):
        self.size = surf.get_size()
        self.mid = self.size[0] / 2, self.size[1] / 2
        self.eye = self.cam + self.pan
        beast = max((b for b in (self.world.whale, self.world.kraken, self.world.queen, *self.world.bugs) if b), key=lambda b: b.roar, default=None)
        if beast and beast.roar > 0:                             # its call shakes everything
            self.eye = self.eye + np.random.uniform(-1, 1, 2) * 3 * beast.roar / self.shown_zoom
        surf.fill((4, 5, 12))
        holes = [b for b in self.world.bodies if b.hole and b.radius * self.shown_zoom > 2
                 and self.visible(b.pos, b.radius * 12)]
        bubble = self.world.warp
        if bubble and self.world.player:           # it bends light too
            holes.append(SimpleNamespace(pos=self.world.player.pos, radius=0.8 * (self.world.player.radius + warp.GAP) * bubble.strength()))
        self.draw_clouds(surf, holes)
        for tile, drift, stars in self.stars:
            ox, oy = int(-self.eye[0] * drift * 4) % 1024 - 1024, int(self.eye[1] * drift * 4) % 1024 - 1024
            wide, high = (math.hypot(*self.size) - v if self.turn else 0 for v in self.size)      # a turned screen reaches further
            corners = [(x, y) for x in range(ox - 1024 * math.ceil(wide / 2048), int(self.size[0] + wide / 2) + 1, 1024)
                       for y in range(oy - 1024 * math.ceil(high / 2048), int(self.size[1] + high / 2) + 1, 1024)]
            if holes or self.turn:
                self.draw_moved_stars(surf, holes, stars, corners, 1 if drift < 0.1 else 2)
            else:
                for corner in corners:
                    surf.blit(tile, corner)
        for b in self.world.bodies:
            if b.air:
                self.draw_air(surf, b)
            self.draw_body(surf, b)
        lost = self.world.doom
        if self.world.base and not (lost and lost.planet is self.world.base.body and lost.reached(self.world.base.pos)):
            self.draw_base(surf, self.world.base)
        if lost:
            doom.draw(surf, lost, self)
        self.draw_path(surf)
        self.draw_fates(surf)
        world = self.world
        if world.whale:
            self.draw_whale(surf)
        if world.herd:
            self.draw_herd(surf, world.herd)
        for owner in (world.boss, world.raid):
            if getattr(owner, "crew", None):
                self.draw_crew(surf, owner.crew)
        if world.mine:
            self.draw_bins(surf, world.mine)
        ripple = getattr(world, "ripple", math.inf)
        if ripple < 5:                             # two holes have just become one, and space rings like a bell
            for k in range(4):
                far = 420 * (ripple - 0.35 * k)
                if far > 0:
                    pygame.draw.circle(surf, tuple(int(c * (1 - ripple / 5)) for c in (170, 200, 255)), self.px(np.zeros(2)),
                                       far * self.shown_zoom, max(1, 5 - k))
        if world.kraken:
            self.draw_kraken(surf, world.kraken)
        for b in world.bugs:
            self.draw_bug(surf, b)
        if world.queen:
            self.draw_queen(surf, world.queen)
        for a in self.world.asteroids:
            if a.ice:
                self.draw_tail(surf, a)
            if not a.whale and self.visible(a.pos, a.radius * 1.2):
                self.draw_asteroid(surf, a)
        for craft in self.world.crafts:
            if craft.field_hits is not None and self.visible(craft.pos, craft.radius + weapons.FIELD_DEPTH):
                self.draw_field(surf, craft)
        for b in self.world.bullets:
            if not self.visible(b.pos, 5):
                continue
            if b.touched is not None:
                self.draw_plasma(surf, b)
                continue
            color = (255, 110, 90) if b.hostile else (255, 240, 130)
            streak = (b.vel - (world.player.vel if world.player else 0) * world.scale(b.pos)) * 0.012
            pygame.draw.line(surf, color, self.px(b.pos - streak), self.px(b.pos), max(1, int(0.15 * self.shown_zoom)))
        for s in self.world.slugs:
            if self.visible(s.pos, 40):
                streak = (s.vel - (world.player.vel if world.player else 0) * world.scale(s.pos)) * 0.03
                pygame.draw.line(surf, (215, 70, 50) if s.hostile else (90, 150, 190), self.px(s.pos - streak), self.px(s.pos), max(1, int(s.radius * self.shown_zoom)))
                pygame.draw.circle(surf, (255, 215, 195) if s.hostile else (225, 245, 255), self.px(s.pos), max(2, s.radius * self.shown_zoom))
        for points, hostile in self.world.beams:
            line = [self.px(p) for p in points]
            if max(abs(v) for p in line for v in p) < 60000:
                pygame.draw.lines(surf, (160, 30, 40) if hostile else (40, 130, 70), False, line, 4)
                pygame.draw.lines(surf, (255, 170, 160) if hostile else (190, 255, 200), False, line, 1)
                pygame.draw.circle(surf, INK, line[-1], random.uniform(1, 4))
        for craft in self.world.crafts:
            if self.visible(craft.pos, craft.radius + 3):
                if craft.wind > 600:
                    self.draw_heat(surf, craft)
                self.draw_craft(surf, craft)
        if world.swarm:
            self.draw_crawlers(surf, world.swarm)
        scene = self.scene if not self.help else None
        if self.scene and self.scene is world.arrival:
            self.draw_black_ship(surf, world.arrival)
            self.draw_greed(surf, world.arrival)
        elif self.scene and self.scene is world.ending:
            burning = ending.smooth(1 - min(abs(self.scene.time - t) for t in (ending.CURSE, ending.SMITE)) / 1.2)
            self.draw_curse(surf, self.scene)
            archangel.draw(surf, *self.px(self.scene.pos), archangel.RADIUS * self.shown_zoom, self.turn, world.time,
                           self.px(self.scene.target if self.scene.target is not None else world.player.pos if world.player else self.scene.place), burning)
        for bolt in world.bolts:
            self.draw_bolt(surf, bolt)
        for hook in world.hooks:
            self.draw_hook(surf, hook)
        self.draw_tractor(surf)
        for x, y, _, _, life in self.world.sparks:
            if self.visible((x, y), 1):
                pygame.draw.circle(surf, (255, int(120 + 120 * life), 60), self.px((x, y)), max(1, 0.12 * self.shown_zoom))
        for pos, age in self.world.blasts:
            r = missiles.BLAST_RADIUS * world.scale(pos) * min(1, age * 4) * self.shown_zoom
            if self.visible(pos, missiles.BLAST_RADIUS):
                pygame.draw.circle(surf, (255, int(230 - 340 * age), int(140 - 270 * age)), self.px(pos), max(2, r),
                                   max(1, int(r * (0.6 - age))))
        for m in self.world.missiles:
            self.draw_missile(surf, m)
        self.draw_warp(surf)
        self.draw_sights(surf)
        course = world.course
        if course and not course.passed:
            pygame.draw.aaline(surf, (90, 130, 160), self.px(self.cam), self.px(course.pos))
            pygame.draw.circle(surf, (190, 235, 255), self.px(course.pos), 9, 2)
        if scene:
            self.draw_scene(surf, scene)
            return
        self.draw_dread(surf)
        self.slug_path = self.aim_rail()
        self.draw_warnings(surf)
        self.draw_hud(surf)
        self.draw_arming(surf)
        self.draw_mark(surf)
        self.draw_obstructed(surf)
        self.draw_goal(surf)
        self.draw_targeting(surf)
        if self.flash > 0:
            veil = pygame.Surface(self.size)
            veil.fill((255, 255, 255))
            veil.set_alpha(int(255 * self.flash))
            surf.blit(veil, (0, 0))

    def bend(self, hole, points):
        """Where the main and the second image of each screen point appear, and how stretched."""
        centre = np.array(self.px(hole.pos))
        e = 2 * hole.radius * self.shown_zoom
        rel = points - centre
        d = np.maximum(np.sqrt((rel ** 2).sum(-1, keepdims=True)), 1e-3)
        out, root = rel / d, np.sqrt(d * d + 4 * e * e)
        near, far = (d + root) / 2, (root - d) / 2
        return centre + out * near, centre - out * far, near / d, out

    def bend_all(self, holes, points):
        """Main images after passing several holes: their shifts simply add up, which is close enough."""
        shifted, stretch, out = points, 0.0, None
        for hole in holes:
            main, _, more, way = self.bend(hole, points)
            shifted = shifted + main - points
            out = way if out is None else np.where(more > stretch, way, out)
            stretch = np.maximum(stretch, more)
        return shifted, stretch, out

    def draw_clouds(self, surf, holes):
        """The gas in the background. Near holes, each point shows what the light that ends there came from."""
        w, h = self.size
        ox, oy = self.eye[0] * CLOUD_DRIFT * 4, -self.eye[1] * CLOUD_DRIFT * 4
        if not holes and not self.turn:
            n = self.cloud_tile.get_width()
            for x in range(int(-ox) % n - n, w, n):
                for y in range(int(-oy) % n - n, h, n):
                    surf.blit(self.cloud_tile, (x, y))
            return
        x = np.arange(0, w + CLOUD_CELL, CLOUD_CELL, dtype=np.float32)[:, None]
        y = np.arange(0, h + CLOUD_CELL, CLOUD_CELL, dtype=np.float32)[None, :]
        from_x, from_y = x, y
        for hole in holes:
            cx, cy = self.px(hole.pos)
            dx, dy = x - np.float32(cx), y - np.float32(cy)
            pull = np.float32((2 * hole.radius * self.shown_zoom) ** 2) / np.maximum(dx * dx + dy * dy, 1)
            from_x, from_y = from_x - dx * pull, from_y - dy * pull
        if self.turn:
            c, s, dx, dy = np.float32(math.cos(self.turn)), np.float32(math.sin(self.turn)), from_x - np.float32(w / 2), from_y - np.float32(h / 2)
            from_x, from_y = np.float32(w / 2) + c * dx - s * dy, np.float32(h / 2) + s * dx + c * dy
        n = len(self.clouds)
        from_x, from_y = from_x + np.float32(ox % (CLOUD_CELL * n)), from_y + np.float32(oy % (CLOUD_CELL * n))
        seen = self.clouds[np.floor(from_x / CLOUD_CELL).astype(np.int32) % n, np.floor(from_y / CLOUD_CELL).astype(np.int32) % n]
        cols, rows = seen.shape[:2]
        surf.blit(pygame.transform.smoothscale(pygame.surfarray.make_surface(seen), (cols * CLOUD_CELL, rows * CLOUD_CELL)), (0, 0))

    def draw_moved_stars(self, surf, holes, stars, corners, size):
        """The stars one by one: turned with the view, and bent around holes."""
        places = np.array([(x, y) for x, y, _ in stars], float)
        spots = np.concatenate([places + corner for corner in corners])
        colors = [c for _, _, c in stars] * len(corners)
        if self.turn:
            c, s, rel = math.cos(self.turn), math.sin(self.turn), spots - self.mid
            spots = np.stack([c * rel[:, 0] + s * rel[:, 1], c * rel[:, 1] - s * rel[:, 0]], -1) + self.mid
        if not holes:
            w, h = self.size
            for n in np.flatnonzero((spots[:, 0] > -2) & (spots[:, 0] < w) & (spots[:, 1] > -2) & (spots[:, 1] < h)).tolist():
                surf.fill(colors[n], (*spots[n], size, size))
            return
        main, stretch, out = self.bend_all(holes, spots)
        arc = np.stack([-out[:, 1], out[:, 0]], -1) * (np.minimum(stretch, 25) - 1)
        w, h = self.size
        for (x, y), (ax, ay), c in zip(main.tolist(), arc.tolist(), colors):
            if -30 < x < w + 30 and -30 < y < h + 30:
                pygame.draw.line(surf, c, (x - ax, y - ay), (x + ax, y + ay))
        for hole in holes:
            if 2 * hole.radius * self.shown_zoom < 200:            # a small one shows next to nothing of these
                continue
            second = self.bend(hole, spots)[1]
            edge = np.sqrt(((second - self.px(hole.pos)) ** 2).sum(-1)) > hole.radius * self.shown_zoom
            for (x, y), c in zip(second[edge].tolist(), [c for c, k in zip(colors, edge) if k]):
                if 0 <= x < w and 0 <= y < h:
                    surf.set_at((int(x), int(y)), tuple(v // 2 for v in c))

    def draw_hole(self, surf, b):
        x, y = self.px(b.pos)
        r = b.radius * self.shown_zoom
        if self.visible(b.pos, b.radius * 2.1) and r < 6000 and not (self.world.kraken and b is self.world.kraken.hole):       # see draw_kraken
            for k, color in ((1.14, (70, 34, 14)), (1.09, (150, 80, 30)), (1.04, (255, 205, 140))):
                pygame.draw.circle(surf, color, (x, y), max(r * k, r + 1))
            pygame.draw.circle(surf, (0, 0, 0), (x, y), max(r, 2))
        if self.shown_zoom < 0.6:
            pygame.draw.circle(surf, (120, 60, 50), (x, y), max(3 * r, 4), 1)
            text(surf, b.name, (x, y + max(3 * r, 4) + 6), DIM, 18, "midtop")

    def draw_bolt(self, surf, bolt):
        left = 1 - bolt.age / lightning.LASTS
        for k, line in enumerate(bolt.lines):
            points = [self.px(p) for p in line]
            if max(abs(v) for p in points for v in p) < 60000:
                wide = bolt.width * left * (1 if k == 0 else 0.5)
                pygame.draw.lines(surf, (90, 110, 230), False, points, max(1, int(9 * wide)))
                pygame.draw.lines(surf, (240, 244, 255), False, points, max(1, int(4 * wide)))

    def draw_scene(self, surf, scene):
        """The flash of the strike, and what the archangel says."""
        w, h = self.size
        if scene is self.world.doom:
            white = 1 - scene.time / 0.8
            if white > 0:
                surf.fill((int(255 * white),) * 3, special_flags=pygame.BLEND_ADD)
            if scene.time > 1:
                text(surf, "Click to skip", (w / 2, h - 30), DIM, 18, "center")
            return
        last = scene is self.world.ending
        if scene is self.intro:
            intro.draw(surf, scene, self)
        flash = 0.0 if scene is self.intro or scene is self.world.sting else 1 - (scene.time - ((ending.SMITE if scene.struck > 1 else ending.CURSE) if last else arrival.WAKES)) / 0.7
        if 0 < flash <= 1:
            surf.fill((int(190 * flash),) * 3 if last else (int(120 * flash), 0, int(170 * flash)), special_flags=pygame.BLEND_ADD)
        if scene.words:
            shade = pygame.Surface((w, 110), pygame.SRCALPHA)
            shade.fill((0, 0, 0, 150))
            surf.blit(shade, (0, h - 150))
            k = min(1.0, scene.shown / 0.5)
            text(surf, scene.words, (w / 2, h - 100), tuple(int(v * k) for v in (255, 226, 150)), 60 if last and scene.line == 0 else 30, "center")
            text(surf, "Click to go on" if last else "Click to skip", (w / 2, h - 56), DIM, 18, "center")

    def draw_black_ship(self, surf, scene):
        """A galleon of black magic: torn sails, violet fire at the stern, and the pirate on deck."""
        if scene.gone:
            return
        time, z = scene.time, self.shown_zoom * scene.size
        x, y = self.px(scene.pos)
        a = scene.heading + self.turn
        c, s = math.cos(a), math.sin(a)
        up = 1 if c >= 0 else -1                                      # it never flies upside down
        at = lambda u, v: (x + (u * c - v * up * s) * z, y - (u * s + v * up * c) * z)
        for k in range(26, 0, -1):                                     # the trail it leaves behind
            px, py = self.px(scene.spot(max(0.0, time - 0.07 * k)))
            r = z * 0.24 * (1 - k / 27) * random.uniform(0.7, 1.1)
            pygame.draw.circle(surf, (int(75 - 2.2 * k), 10, int(120 - 3.4 * k)), (px, py), max(1, r))
        aura = pygame.Surface((int(4 * z) + 4,) * 2, pygame.SRCALPHA)
        for k in range(8, 0, -1):
            pygame.draw.circle(aura, (110, 30, 170, 7), (2 * z + 2, 2 * z + 2), z * (0.7 + 0.14 * k + 0.03 * math.sin(5 * time + k)))
        surf.blit(aura, (x - 2 * z - 2, y - 2 * z - 2), special_flags=SMOOTH)
        for k in range(5):
            v, long = -0.16 + 0.08 * k, random.uniform(0.25, 0.6)
            pygame.draw.polygon(surf, (150, 50, 220) if k % 2 else (225, 150, 255), [at(-0.95, v - 0.06), at(-0.95 - long, v), at(-0.95, v + 0.06)])
        rim, hull, sail = (170, 80, 235), (16, 10, 24), (38, 22, 54)
        for mast, tall in ((-0.45, 0.85), (0.05, 1.05), (0.5, 0.8)):
            pygame.draw.line(surf, (70, 50, 90), at(mast, 0.1), at(mast, tall), max(1, int(0.035 * z)))
            for low, high, wide in ((0.32, 0.62, 0.3), (0.66, 0.95, 0.22)):
                low, high = low * tall, high * tall
                belly = 0.13 + 0.03 * math.sin(4 * time + 5 * mast)
                torn = [at(mast + belly * 0.5 - wide * (n / 6 - 0.5) * 0.9, low + (0.07 if n % 2 else 0.0)) for n in range(7)]
                cloth = [at(mast - wide * 0.4, high), at(mast + wide * 0.4, high), at(mast + wide * 0.45 + belly, (low + high) / 2)] + torn
                pygame.draw.polygon(surf, sail, cloth)
                pygame.draw.polygon(surf, (105, 50, 150), cloth, 1)
        shape = [at(*p) for p in ((-0.95, 0.38), (-0.6, 0.36), (-0.55, 0.12), (0.6, 0.12), (0.75, 0.22), (1.25, 0.42), (0.9, 0.0), (0.6, -0.24), (-0.6, -0.26), (-0.9, -0.08))]
        pygame.draw.polygon(surf, hull, shape)
        pygame.draw.lines(surf, rim, True, shape, max(1, int(0.025 * z)))
        for k in range(6):                                             # runes along the side
            glow = 0.55 + 0.45 * math.sin(6 * time - k)
            pygame.draw.circle(surf, tuple(int(v * glow) for v in (120, 255, 170)), at(-0.6 + 0.22 * k, -0.06), max(1, 0.04 * z))
        fallen, jumped = time >= arrival.DROPS, time >= arrival.JUMPS
        glee = 0.12 * abs(math.sin(7 * time)) * (arrival.OPENS < time < arrival.DROPS - 0.4)       # he dances around his gold
        if not jumped:
            cattle.draw_person(surf, lambda u, v: at(-0.75 + 0.15 * (1 if fallen else 0) + 0.2 * u, 0.55 + glee + 0.2 * v), 3 * time if glee or fallen else 0.4, 1, 1, True, patch=True)
        if not fallen:
            self.draw_chest(surf, scene, lambda u, v: at(-0.4 + 0.2 * u, 0.13 + 0.2 * v))
        if jumped:
            return
        spot, size = (self.size[0] - 150, 260), 122                    # a close-up of him and his treasure in a corner
        pygame.draw.circle(surf, (26, 12, 40), spot, size)
        shake = 3 * math.sin(40 * time) if fallen else 0
        here = lambda u, v: (spot[0] - (12 if fallen else 40) + shake + 62 * u, spot[1] + 42 - 62 * (v + 2 * glee))
        cattle.draw_person(surf, here, 3 * time, 1, 1, True, patch=True)
        slide = max(0.0, time - arrival.DROPS + 0.4)
        if slide < 0.75:
            tilt, off = 0.8 * slide, 260 * slide ** 2
            ct, st = math.cos(tilt), math.sin(tilt)
            part = pygame.Surface((2 * size, 2 * size), pygame.SRCALPHA)
            self.draw_chest(part, scene, lambda u, v: (size + 48 + off + 50 * (u * ct + v * st), size + 50 + off * 0.5 - 50 * (v * ct - u * st)))
            mask = pygame.Surface(part.get_size(), pygame.SRCALPHA)
            pygame.draw.circle(mask, (255, 255, 255, 255), (size, size), size)
            part.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            surf.blit(part, (spot[0] - size, spot[1] - size))
        pygame.draw.circle(surf, rim, spot, size, 3)

    def draw_greed(self, surf, scene):
        """The treasure and the pirate on their way down, and the hole that gets a taste for it: coins that circle in, golden cracks and a heartbeat."""
        time, z, hole = scene.time, self.shown_zoom, scene.hole
        x, y = self.px(hole.pos)
        r = hole.radius * z
        def falling(pos, big):
            """Points around something that falls. It tumbles, and close to the hole it is pulled long and thin."""
            rel = hole.pos - pos
            far = max(math.hypot(*rel), 1e-6)
            px, py = self.px(pos)
            down = self.turned(rel) / far
            near = max(0.0, 1 - far / 190)
            small, long, a = big * (1 - 0.6 * near), 1 + 2.6 * near ** 1.5, 2.3 * time
            c, s = math.cos(a), math.sin(a)
            def at(u, v):
                p = np.array([u * c - v * s, u * s + v * c])
                p = (p + down * (p @ down) * (long - 1)) * small * z
                return px + p[0], py - p[1]
            return at
        gold = lambda k, glow: tuple(int(c * glow) for c in ((255, 205, 80) if k % 4 else (190, 90, 255)))
        for k in range(24):                                            # coins that fall out of the chest and come after it
            pos = scene.fall(arrival.DROPS, arrival.SUNK, (-30.0 + 9 * math.sin(5 * k), 12.0 + 7 * math.sin(3 * k)), 0.12 + 0.05 * k)
            if pos is not None:
                pygame.draw.circle(surf, gold(k, 1), self.px(pos), max(1, 1.3 * z))
        for k in range(26):                                            # and others, drawn in from all around
            t = (time - arrival.ENTERS - 0.16 * k) / 2.4
            if 0 < t < 1:
                for n in range(5):
                    a, far = 2.4 * k - 3.2 * t * t + 0.05 * n * (0.4 + t), (hole.radius + 240 * (1 - t ** 1.8)) * (1 + 0.012 * n)
                    pygame.draw.circle(surf, gold(k, (1 - n / 5) * min(1.0, 5 * t)), self.px(hole.pos + far * np.array([math.cos(a), math.sin(a)])), max(1, (1.5 - 0.2 * n) * z))
        if scene.chest is not None:
            self.draw_chest(surf, scene, falling(scene.chest, 17.0))
        if scene.lump is not None:                                     # the gold he came for, on a chain
            lump = scene.haul
            lump.pos, lump.angle = scene.lump, 0.8 * time
            if time < arrival.KNOCKS:
                links = [scene.pos + (lump.pos - scene.pos) * t for t in np.linspace(0, 1, 14)]
                for k, (p, q) in enumerate(zip(links, links[1:])):
                    pygame.draw.line(surf, (190, 170, 210) if k % 2 else (110, 90, 130), self.px(p), self.px(q), max(1, int(0.9 * z)))
            self.draw_asteroid(surf, lump)
        if scene.man is not None:
            at = falling(scene.man, 17.0)
            cattle.draw_person(surf, at, 9 * time, 1, 1, True, patch=True)
        greed, beat = scene.greed, scene.beat
        if not greed or time > arrival.LOOKS + 1:
            return
        fading = 1 - ending.smooth((time - arrival.WAKES - 0.6) / 1.5)
        reach = hole.radius * (1.25 + 1.6 * greed + 1.2 * beat) * z
        light = pygame.Surface((int(2 * reach) + 4,) * 2, pygame.SRCALPHA)
        mid = int(reach) + 2
        for k in range(10, 0, -1):                                     # a glow behind its edge
            pygame.draw.circle(light, (int(190 + 60 * beat), 130, 40, int(fading * (5 + 16 * greed * (0.4 + beat)) * (11 - k) / 6)), (mid, mid), r + (reach - r) * k / 10)
        pygame.draw.circle(light, (0, 0, 0, 0), (mid, mid), r)
        surf.blit(light, (x - mid, y - mid), special_flags=SMOOTH)
        crack = ending.smooth((time - arrival.BEATS[0]) / (arrival.WAKES - arrival.BEATS[0]))
        if crack and fading:                                           # the dark splits open
            for k in range(11):
                a, points = 2 * math.pi * k / 11 + 0.3 * math.sin(5.0 * k), []
                for n in range(8):
                    f = hole.radius * (1.0 - crack * (0.9 - 0.25 * math.sin(3.0 * k) ** 2) * n / 7)
                    b = a + (0.14 * math.sin(2.2 * n + 2.3 * k) + 0.1 * math.sin(4.3 * n + k)) * (n > 0)
                    points.append((x + f * z * math.cos(b), y - f * z * math.sin(b)))
                for wide, color in ((0.1, (110, 50, 20)), (0.05, (235, 150, 45)), (0.02, (255, 240, 180))):
                    bright = fading * (0.55 + 0.45 * max(beat, abs(math.sin(4 * time + k))))
                    pygame.draw.lines(surf, tuple(int(c * bright) for c in color), False, points, max(1, int(wide * r)))
        if scene.soul and fading:                                      # his soul sinks to the bottom, and becomes the heart of the dark
            far, a = scene.soul
            sx, sy, heart = x + far * r * math.cos(a), y - far * r * math.sin(a), 1 - min(1.0, far / 0.8)
            size, leave = r * (0.17 + 0.1 * beat * heart), 1 - min(1.0, max(0.0, time - arrival.WAKES) / 0.5)
            layer = pygame.Surface((int(2 * r) + 4,) * 2, pygame.SRCALPHA)
            ox, oy = sx - r - 2, sy - r - 2
            for k in range(7, 0, -1):
                pygame.draw.circle(layer, (255, 190, 70, int(leave * 20)), (r + 2, r + 2), size * (0.9 + 0.35 * k))
            for n in range(12, -1, -1):                                # a wisp with a tail that trails behind on its spiral
                u = n / 12
                f, b = far + 0.3 * u * (1 - heart), a + 1.1 * u * (1 - heart)
                px, py = x + f * r * math.cos(b) - ox, y - f * r * math.sin(b) - oy - heart * u * size * 1.9 + 0.25 * size * math.sin(9 * time + 6 * u) * u
                pygame.draw.circle(layer, (255, int(225 - 60 * u), int(150 - 90 * u), int(leave * (235 - 150 * u))), (px, py), max(1, size * (1 - 0.8 * u)))
            mx, my = r + 2, r + 2
            ink = (60, 22, 0, int(255 * leave))
            pygame.draw.circle(layer, ink, (mx - 0.36 * size, my - 0.1 * size), max(1, 0.24 * size))              # one eye, and a patch over the other
            pygame.draw.line(layer, ink, (mx - 0.95 * size, my - 0.55 * size), (mx + 0.9 * size, my + 0.1 * size), max(1, int(0.12 * size)))
            pygame.draw.circle(layer, (255, 250, 210, int(255 * leave)), (mx + 0.38 * size, my - 0.12 * size), max(1, 0.24 * size))
            pygame.draw.circle(layer, ink, (mx + 0.42 * size, my - 0.1 * size), max(1, 0.12 * size))
            pygame.draw.ellipse(layer, ink, (mx - 0.3 * size, my + 0.28 * size, 0.6 * size, (0.3 + 0.25 * beat) * size))
            surf.blit(layer, (ox, oy), special_flags=SMOOTH)
        for b in (arrival.SUNK, arrival.ENTERS, *arrival.BEATS, arrival.WAKES):         # every beat sends out a ring
            t = (time - b) / (1.6 if b == arrival.WAKES else 0.9)
            if 0 < t < 1:
                color = (255, 190, 80) if b != arrival.SUNK else (190, 90, 255)
                pygame.draw.circle(surf, tuple(int(c * (1 - t) ** 1.5) for c in color), (x, y), r + (520 if b == arrival.WAKES else 110) * z * t, max(1, int(3 * (1 - t) * z)))

    def draw_curse(self, surf, scene):
        """The treasure that the archangel pulls out of the hole, and what flies out of it when it breaks."""
        z, since = self.shown_zoom, scene.time - ending.CURSE
        x, y = self.px(scene.chest)
        if scene.chest_out:
            hx, hy = self.px(scene.place)
            for k in range(9):                                         # the dark does not want to let go
                t = k / 8
                pygame.draw.circle(surf, (70, 25, 110), (hx + (x - hx) * t, hy + (y - hy) * t + 3 * z * math.sin(6 * scene.time + 5 * t) * t * (1 - t) * 4), max(1, z * (2.2 - 1.6 * t)))
            size = int(19 * z)
            light = pygame.Surface((2 * size, 2 * size), pygame.SRCALPHA)
            for k in range(8, 0, -1):                                  # it is held in light from above
                pygame.draw.circle(light, (255, 225, 140, 14 * (9 - k)), (size, size), size * k / 8)
            surf.blit(light, (x - size, y - 4 * z - size), special_flags=SMOOTH)
            swing = 0.12 * math.sin(3 * scene.time)
            c, s = math.cos(swing), math.sin(swing)
            self.draw_chest(surf, scene, lambda u, v: (x + 15 * z * (u * c - v * s), y - 15 * z * (u * s + v * c)))
        elif 0 <= since < 1.8:
            k = since / 1.8
            pygame.draw.circle(surf, tuple(int(c * (1 - 0.6 * k)) for c in (210, 120, 255)), (x, y), 90 * z * (1 - (1 - k) ** 3), max(1, int(3 * (1 - k) * z)))
            for n in range(40):                                        # coins, and the curse that leaves them
                a, fast = 2.4 * n, 18 + 11 * (n * 7 % 5)
                out = fast * (1 - math.exp(-1.6 * since))
                color = (255, 205, 80) if n % 3 else (190, 90, 255)
                spot = x + out * math.cos(a) * z, y - (out * math.sin(a) + (12 * since if n % 3 == 0 else 0)) * z
                pygame.draw.circle(surf, color, spot, max(1, (0.9 if n % 3 else 1.8) * (1 - k) * z))

    def draw_chest(self, surf, scene, at):
        """A chest of cursed gold. It is a box from (-0.6, 0) to (0.6, 0.55), with a lid that swings open."""
        wood, iron, time = (74, 42, 26), (150, 120, 60), scene.time
        if scene.lid:
            light = (190, 90, 255)
            for k in range(5):
                u = -0.5 + 0.25 * k
                tall = scene.lid * (0.9 + 0.35 * math.sin(5 * time + 1.7 * k))
                pygame.draw.polygon(surf, tuple(c // (2 + k % 2) for c in light), [at(u - 0.08, 0.5), at(1.5 * u, 0.5 + tall), at(u + 0.08, 0.5)])
            for k in range(9):
                u = -0.48 + 0.12 * k
                x, y = at(u, 0.55 + 0.11 * math.sin(2.1 * k) ** 2)
                pygame.draw.circle(surf, (255, 205, 80) if k % 3 else light, (x, y), max(1, abs(at(0.1, 0)[0] - at(0, 0)[0])))
        pygame.draw.polygon(surf, wood, [at(-0.6, 0), at(0.6, 0), at(0.6, 0.55), at(-0.6, 0.55)])
        pygame.draw.polygon(surf, iron, [at(-0.6, 0), at(0.6, 0), at(0.6, 0.55), at(-0.6, 0.55)], 1)
        a = 1.9 * scene.lid                                            # the lid turns around the edge at the back
        turn = lambda u, v: at(0.6 - u * math.cos(a) + v * math.sin(a), 0.55 + u * math.sin(a) + v * math.cos(a))
        top = [turn(*p) for p in ((0, 0), (1.2, 0), (1.12, 0.22), (0.6, 0.3), (0.08, 0.22))]
        pygame.draw.polygon(surf, wood, top)
        pygame.draw.polygon(surf, iron, top, 1)
        x, y = at(0, 0.3)
        pygame.draw.circle(surf, (225, 225, 205), (x, y), max(1, abs(at(0.13, 0)[0] - x)))       # a skull for a lock

    def draw_web(self, surf, web, at):
        """A net on the ship or in the air, and the strand that leads back to the queen."""
        pale, thick = (225, 228, 238), max(1, int(0.16 * self.shown_zoom))
        start, end = np.array(self.px(self.world.queen.mouth), float), np.array(self.px(web.pos), float)
        sag = np.array([0.0, 0.0 if web.part else 0.08 * math.hypot(*(end - start))])
        pygame.draw.lines(surf, pale, False, [start + (end - start) * t + sag * 4 * t * (1 - t) for t in np.linspace(0, 1, 9)], thick)
        size = 3.4 if web.part else 2.2
        tips = [(size * math.cos(0.785 * k), size * math.sin(0.785 * k)) for k in range(8)]
        for u, v in tips:
            pygame.draw.aaline(surf, pale, at(0, 0), at(u, v))
        for share in (0.4, 0.7, 1.0):
            pygame.draw.aalines(surf, pale, True, [at(share * u, share * v) for u, v in tips])

    def draw_crawlers(self, surf, swarm):
        """Spiders and eggs."""
        z, time = self.shown_zoom, self.world.time
        for n, c in enumerate(swarm.crawlers):
            if not self.visible(c.pos, 6):
                continue
            x, y = self.px(c.pos)
            up = self.turned(c.way)
            along = np.array([-up[1], up[0]])
            at = lambda u, v: (x + (u * along[0] + v * up[0]) * z, y - (u * along[1] + v * up[1]) * z)
            hot = lambda color: tuple(int(a + (b - a) * min(1, 6 * c.glow)) for a, b in zip(color, (255, 190, 120)))
            c.glow = max(0.0, c.glow - 1 / 60)
            if isinstance(c, Web):
                self.draw_web(surf, c, at)
                continue
            if isinstance(c, Thread):
                start, end = np.array(self.px(c.spider.pos), float), np.array((x, y), float)
                side = np.array([start[1] - end[1], end[0] - start[0]]) * (0.0 if c.part else 0.05)
                points = [start + (end - start) * t + side * math.sin(2 * math.pi * t + 9 * time) for t in np.linspace(0, 1, 9)]
                pygame.draw.lines(surf, (225, 228, 238), False, points, max(1, int(0.2 * z)))
                pygame.draw.circle(surf, (225, 228, 238), (x, y), max(2, 0.6 * z))
                continue
            if isinstance(c, Egg):                             # an egg: it throbs faster as it gets ready
                stuck = c.host is not None or c.part is not None
                r = c.radius * (1 + 0.12 * math.sin(time * (14 if stuck else 5)))
                pygame.draw.circle(surf, hot((206, 214, 160)), (x, y), max(2, r * z))
                pygame.draw.circle(surf, (120, 96, 60), (x, y), max(1, 0.55 * r * z))
                pygame.draw.circle(surf, (245, 245, 215), at(-0.4, 0.5), max(1, 0.22 * r * z))
                continue
            weaver = isinstance(c, Weaver)
            if z < 1.5:
                pygame.draw.circle(surf, (120, 210, 190) if weaver else (200, 70, 160), (x, y), 3)
                continue
            flying = c.host is None and c.part is None
            for side in (-1, 1):
                for k in range(4):
                    a = 0.35 + 0.5 * k
                    move = 0.25 * math.sin(time * (16 if c.part else 7) + k * 1.9 + side + n)
                    if flying:                                     # legs stretched out
                        knee, foot = (side * 1.7 * math.sin(a), 0.6 + 1.3 * math.cos(a)), (side * 3.1 * math.sin(a), 0.4 + 2.8 * math.cos(a))
                    else:
                        knee, foot = (side * (0.9 + 0.55 * k), 1.5 + move), (side * (1.2 + 0.85 * k) + move, -1.2)
                    pygame.draw.lines(surf, (48, 92, 92) if weaver else (96, 44, 92), False, [at(side * 0.4, 0.1), at(*knee), at(*foot)], max(1, int(0.24 * z)))
            pygame.draw.circle(surf, hot((34, 66, 70) if weaver else (66, 30, 70)), at(0, 0.9), max(2, 1.25 * z))
            pygame.draw.circle(surf, (190, 245, 225) if weaver else (196, 60, 120), at(0, 1.1), max(1, 0.45 * z))
            pygame.draw.circle(surf, hot((50, 92, 92) if weaver else (92, 44, 90)), at(0, -0.25), max(2, 0.85 * z))
            for u in (-0.45, -0.15, 0.15, 0.45):
                pygame.draw.circle(surf, (255, 70, 60), at(u, -0.55), max(1, 0.14 * z))

    def draw_queen(self, surf, queen):
        """A swollen, glowing abdomen, a shell along her back, sickle claws and a crown of spikes."""
        z, time, dead = self.shown_zoom, self.world.time, queen.dead
        if not self.visible(queen.body[2].pos, 120):
            return
        at = lambda u, v: self.px(queen.at(u, v * (1 - 0.35 * queen.heave)))
        flesh, rim = ((112, 96, 82), (70, 58, 50)) if dead else ((214, 150, 96), (120, 66, 44))
        shell, edge = ((74, 66, 66), (46, 40, 42)) if dead else ((92, 52, 84), (190, 120, 170))
        if queen.blocked > 0:
            shell, edge = (170, 150, 190), (255, 245, 255)
        mix = lambda color, b: tuple(int(a + (h - a) * min(1, 4 * b.glow)) for a, h in zip(color, (255, 110, 70)))
        thick = max(1, int(1.8 * z))
        for k, u in enumerate((26, 14, 2)):                        # legs, far and near
            for near in (0, 1):
                step = 0 if dead else 1.5 * math.sin(2 * time + k * 2 + near)
                knee, foot = (u + 12 - 14 * k + 5 * near + step, 33 - 4 * k), (u + 22 - 24 * k + 6 * near + step, 0)
                pygame.draw.lines(surf, rim if near else (84, 46, 34), False, [at(u, 14), at(*knee), at(*foot)], max(1, int((2.6 - 0.8 * (1 - near)) * z)))
        out, victim = queen.stab                                   # her stinger: curled up behind her, or in the whale
        rest, root = queen.at(-88, 44 if not dead else 6), queen.at(-66, 20)
        tip = rest + (victim - rest) * out if out else rest
        bend = (root + tip) / 2 + queen.up * (26 + 0.35 * math.hypot(*(tip - root))) * (not dead)
        tail = [(1 - t) ** 2 * root + 2 * t * (1 - t) * bend + t * t * tip for t in np.linspace(0, 1, 13)]
        for k, p in enumerate(tail[:-2]):
            pygame.draw.circle(surf, rim, self.px(p), max(1, (6.5 - 0.35 * k) * z))
            pygame.draw.circle(surf, shell, self.px(p), max(1, (5.3 - 0.35 * k) * z))
        across = perp(tail[-1] - tail[-3])
        across = across / max(math.hypot(*across), 1e-6) * 3.2
        pygame.draw.polygon(surf, (150, 235, 70) if not dead else rim, [self.px(tail[-3] + across), self.px(tip), self.px(tail[-3] - across)])
        for b, (u, v, r) in reversed(list(zip(queen.body, PIECES))):
            throb = 0 if dead or u > -10 else 0.7 * math.sin(3 * time + u)
            pygame.draw.circle(surf, rim, self.px(b.pos), (r + throb + 0.8) * z)
            pygame.draw.circle(surf, mix(flesh, b), self.px(b.pos), (r + throb) * z)
            if u < -10 and not dead:                               # eggs that show through her skin
                for k in range(5):
                    a = 2.4 * k + u
                    pygame.draw.circle(surf, (240, 214, 150), at(u + 0.55 * r * math.cos(a), v - 3 + 0.5 * r * math.sin(a)), max(1, 2.6 * z))
        for k, (u0, u1, low, high) in enumerate(((-74, -54, 20, 34), (-59, -34, 30, 47), (-40, -14, 32, 48), (-20, 4, 30, 47), (-1, 18, 25, 39), (15, 34, 22, 35))):
            arch = [at(u0 + (u1 - u0) * t, low + (high - low) * math.sin(math.pi * (0.12 + 0.76 * t))) for t in np.linspace(0, 1, 9)]
            plate = arch + [at(u1 - 2, low - 3), at((u0 + u1) / 2, low + 5), at(u0 + 1, low - 3)]
            pygame.draw.polygon(surf, shell, plate)
            pygame.draw.lines(surf, edge, False, arch, max(1, int(0.9 * z)))
            pygame.draw.polygon(surf, edge, [at((u0 + u1) / 2 - 2, high - 1), at((u0 + u1) / 2 - 4, high + 8), at((u0 + u1) / 2 + 2, high - 1)])
        for k in range(5):                                         # the crown
            a = 0.5 + 0.42 * k
            pygame.draw.polygon(surf, shell, [at(40 + 7 * math.cos(a - 0.2), 26 + 7 * math.sin(a - 0.2)), at(40 + 19 * math.cos(a), 26 + 19 * math.sin(a)),
                                              at(40 + 7 * math.cos(a + 0.2), 26 + 7 * math.sin(a + 0.2))])
        open_ = 0.3 if dead else 0.5 + 0.35 * math.sin(5 * time)
        for d in (-1, 1):                                          # jaws and claws
            pygame.draw.lines(surf, edge, False, [at(47, 24 + 2 * d), at(55, 24 + 9 * d * open_ + 3 * d), at(60, 24 + 3 * d * open_)], thick)
        lift = 0 if dead else 6 * math.sin(1.3 * time) + (12 if queen.rock_wait < 0.8 else 0)
        pygame.draw.lines(surf, rim, False, [at(28, 20), at(37, 30 + lift), at(48, 32 + 1.3 * lift), at(56, 25 + 1.4 * lift)], max(1, int(1.8 * z)))
        for u, v, r in ((44, 28, 2.2), (47, 25, 1.5), (43, 23, 1.3), (39, 30, 1.4)):
            pygame.draw.circle(surf, (60, 40, 40) if dead else (255, 60, 50), at(u, v), max(1, r * z))

    def draw_bug(self, surf, bug):
        """The pits, and as much of the ant lion as sticks out of one."""
        planet, pits = bug.planet, []
        for hole in bug.holes:
            up = bug.up(hole)
            if not self.visible(planet.pos + planet.radius * up, 90):
                continue
            at = lambda u, v, up=up: self.px(planet.pos + up * (planet.radius + v) + perp(up) * u)
            pits.append((hole, at))
            pygame.draw.polygon(surf, (190, 146, 88), [at(u, v) for u, v in ((-86, -10), (-62, 5), (-54, 6), (0, -6), (54, 6), (62, 5), (86, -10))])
            for wide, color in ((54, (150, 108, 62)), (40, (112, 76, 44)), (24, (66, 42, 26))):      # a funnel in the sand
                top = 6 - (54 - wide) * 0.5
                pygame.draw.polygon(surf, color, [at(-wide, top), at(0, -58), at(wide, top)])
        if not bug.out:
            return
        self.draw_antlion(surf, bug)
        for hole, at in pits:                        # the near side of the pit hides where it comes from
            if hole == bug.hole:
                pygame.draw.polygon(surf, (175, 139, 86), [at(u, v) for u, v in ((-60, 4), (-34, -9), (0, -14), (34, -9), (60, 4), (48, -75), (-48, -75))])
                for k in range(-4, 5):
                    pygame.draw.aaline(surf, (150, 116, 70), at(11 * k, -14 + abs(k) * 2.4), at(7 * k, -48))

    def draw_antlion(self, surf, bug):
        """Sickle jaws, a flat head, and a fat, bristly body."""
        z, time, planet, body = self.shown_zoom, self.world.time, bug.planet, bug.body
        plate, rim, soft = ((104, 88, 72), (66, 54, 44), (78, 64, 52)) if bug.dead else ((150, 112, 74), (92, 62, 40), (112, 80, 52))
        spots = [b.pos for b in body]
        ways = [spots[max(k - 1, 0)] - spots[min(k + 1, len(spots) - 1)] for k in range(len(spots))]
        ways = [w / max(math.hypot(*w), 1e-6) for w in ways]
        shown = [k for k in range(1, len(body)) if (spots[k] - planet.pos) @ bug.up(bug.hole) > planet.radius - 45]
        hot = lambda color, b: tuple(int(c + (h - c) * min(1, 4 * b.glow)) for c, h in zip(color, (255, 150, 70)))
        for k in shown:
            if k in (2, 3, 4):                                      # three pairs of thin legs behind the head
                b, way, side = body[k], ways[k], perp(ways[k])
                for d in (-1, 1):
                    reach = 0.5 * math.sin(time * 5 + k * 1.7 + d)
                    knee = b.pos + side * d * (b.radius + 13) + way * (12 + 7 * reach)
                    foot = knee + side * d * 9 + way * (3 - 18 * reach)
                    pygame.draw.lines(surf, rim, False, [self.px(b.pos + side * d * b.radius * 0.7), self.px(knee), self.px(foot)], max(1, int(2.4 * z)))
        for k in reversed(shown):
            b, way, side, r = body[k], ways[k], perp(ways[k]), body[k].radius
            for m in range(5):                                      # bristles along both flanks
                for d in (-1, 1):
                    out = way * math.cos(0.9 + 0.32 * m) + side * d * math.sin(0.9 + 0.32 * m)
                    pygame.draw.aaline(surf, rim, self.px(b.pos + out * r * 0.9), self.px(b.pos + out * (r + 6) - way * 3))
            pygame.draw.circle(surf, soft, self.px(b.pos), r * z)
            pygame.draw.circle(surf, hot(plate, b), self.px(b.pos + way * r * 0.12), r * 0.93 * z)
            pygame.draw.aalines(surf, rim, False, [self.px(b.pos + (way * math.cos(t) + side * math.sin(t)) * r * 0.98) for t in np.linspace(-1.5, 1.5, 14)])
            for d in (-1, 0, 1):
                pygame.draw.circle(surf, rim, self.px(b.pos + side * d * r * 0.5 + way * r * 0.35), max(1, r * 0.11 * z))
        head, craft, way = body[0], self.world.player, ways[0]
        if craft and not bug.dead and bug.mood in ("throw", "coil"):   # it looks at the ship
            way = craft.pos - head.pos
            way = way / max(math.hypot(*way), 1e-6)
        side, r = perp(way), head.radius
        at = lambda a, b: self.px(head.pos + r * (way * a + side * b))
        for d in (-1, 1):                                           # long curved jaws with teeth on the inside
            c, s = math.cos(0.12 + 0.55 * bug.jaw), math.sin(0.12 + 0.55 * bug.jaw)
            bent = lambda a, b: at(0.7 + a * c - b * s, d * (0.5 + a * s + b * c))
            for a, b in ((0.8, 0.4), (1.4, 0.44), (2.0, 0.32)):
                pygame.draw.polygon(surf, (70, 34, 20), [bent(a - 0.16, b), bent(a + 0.12, b - 0.5), bent(a + 0.16, b)])
            jaw = [bent(a, b) for a, b in ((0, 0.34), (0.8, 0.72), (1.6, 0.8), (2.4, 0.52), (3.1, -0.2), (2.3, 0.16), (1.6, 0.42), (0.8, 0.36), (0, -0.1))]
            pygame.draw.polygon(surf, (122, 62, 30), jaw)
            pygame.draw.aalines(surf, (58, 28, 16), True, jaw)
        skull = [at(a, b) for a, b in ((0.95, -0.75), (1.0, 0), (0.95, 0.75), (0.3, 1.02), (-0.7, 0.7), (-0.95, 0), (-0.7, -0.7), (0.3, -1.02))]
        pygame.draw.polygon(surf, hot(plate if bug.dead else (168, 122, 76), head), skull)
        pygame.draw.aalines(surf, rim, True, skull)
        for d in (-1, 1):
            pygame.draw.polygon(surf, rim, [at(0.5, d * 0.2), at(-0.6, d * 0.42), at(-0.3, d * 0.12)])
            pygame.draw.aaline(surf, rim, at(0.9, d * 0.8), at(1.7, d * 1.35))                 # feelers
            for a, b, size in ((0.55, 0.82, 0.17), (0.3, 0.9, 0.12), (0.74, 0.66, 0.1)):       # eyes at the corners of the head
                pygame.draw.circle(surf, (20, 10, 10), at(a, d * b), max(1, size * r * z))
                if not bug.dead:
                    pygame.draw.circle(surf, (255, 90, 50), at(a, d * b), max(1, 0.5 * size * r * z))
        if bug.mood in ("coil", "lunge"):
            text(surf, "IT LUNGES!", (self.size[0] / 2, 142), BAD, 32, "center")

    def draw_warnings(self, surf):
        """Marks whatever is going to hit the ship with the seconds left. Things off the screen get an arrow at its edge."""
        world, craft, (w, h) = self.world, self.world.player, self.size
        if craft is None or craft.angel or craft.walker:   # they do not mind
            return
        coming = [(t.thing, t.impact, t.way) for t in world.radar.tracks.values() if t.impact is not None] + world.radar.slugs
        if not world.warp or world.warp.warming:           # these steer, so they always count as coming
            coming += [(m, math.hypot(*(m.pos - craft.pos)) / max(math.hypot(*(m.vel - craft.vel)), 60.0), ()) for m in world.missiles if m.hostile]
        cx, cy = self.px(craft.pos)
        for thing, seconds, way in coming:
            color = BAD if seconds < 4 else WARN
            x, y = self.px(thing.pos)
            # the rest of its way, as seen from the ship
            far = math.hypot(*(thing.pos - craft.pos))
            dots = [(x, y), *(self.px(craft.pos + p) for p in way if math.hypot(*p) < far)]
            dots += [(cx, cy)] if len(dots) < 2 else []
            for a, b in zip(dots, dots[1:]):
                ends = surf.get_rect().clipline(a, b)
                if ends:
                    pygame.draw.aaline(surf, tuple(c // 2 for c in color), *ends)
            if 0 < x < w and 0 < y < h:
                k = max(7, 1.3 * getattr(thing, "radius", 1.0) * self.shown_zoom)
                pygame.draw.circle(surf, color, (x, y), k, 1)
                text(surf, f"{seconds:.0f} s", (x, y - k - 4), color, 18, "midbottom")
                continue
            ux, uy = (x - w / 2) / max(math.hypot(x - w / 2, y - h / 2), 1e-6), (y - h / 2) / max(math.hypot(x - w / 2, y - h / 2), 1e-6)
            out = min((w / 2 - 34) / max(abs(ux), 1e-6), (h / 2 - 90) / max(abs(uy), 1e-6))
            ax, ay = w / 2 + ux * out, h / 2 + uy * out
            pygame.draw.polygon(surf, color, [(ax + ux * 20, ay + uy * 20), (ax - uy * 11, ay + ux * 11), (ax + uy * 11, ay - ux * 11)])
            text(surf, f"{seconds:.0f} s", (ax - ux * 18, ay - uy * 18), color, 22, "center")
        body = self.path[1]
        if body and not craft.landed and not craft.droplet:
            rel = craft.pos - body.pos
            dist = math.hypot(*rel)
            sink = -(craft.vel @ rel) / dist
            if sink > 25 and dist - body.radius - craft.radius < 6 * sink:
                text(surf, f"{(body.name or "Black hole").upper()} AHEAD, SLOW DOWN", (w / 2, h * 0.3), BAD, 32, "center")

    def draw_field(self, surf, craft):
        """A faint shell that lights up on the side where it is pushing something."""
        inner, z = craft.radius, self.shown_zoom
        size = int((inner + weapons.FIELD_DEPTH) * z) + 2
        if size > 2000:
            return
        shell = pygame.Surface((2 * size, 2 * size), pygame.SRCALPHA)
        for k in range(8, 0, -1):          # denser towards the outside
            pygame.draw.circle(shell, (80, 190, 255, 5 + 5 * k), (size, size), (inner + weapons.FIELD_DEPTH * k / 8) * z)
        pygame.draw.circle(shell, (0, 0, 0, 0), (size, size), inner * z)
        pygame.draw.circle(shell, (120, 210, 255, 130), (size, size), (inner + weapons.FIELD_DEPTH) * z, 1)
        for a in [hit + self.turn for hit in craft.field_hits]:
            edge = [(size + math.cos(a + d / 10) * size * 0.97, size - math.sin(a + d / 10) * size * 0.97) for d in range(-4, 5)]
            pygame.draw.lines(shell, (200, 240, 255, 230), False, edge, max(2, int(z * 0.3)))
        x, y = self.px(craft.pos)
        surf.blit(shell, (x - size, y - size), special_flags=SMOOTH)

    def draw_missile(self, surf, m):
        """The missile and the curve it would fall along if it stopped burning now."""
        guided = m.target is not None and m.fuel > 0 and not m.hostile
        points, _ = self.world.predict(m, 60 if guided else 0, longest=0.2)
        dots = [self.px(p) for p in [m.pos, *points]]
        for a, b in zip(dots, dots[1:]):
            if max(map(abs, a + b)) < 20000:
                pygame.draw.aaline(surf, (255, 170, 70), a, b)
        x, y = self.px(m.pos)
        if not (-50 < x < self.size[0] + 50 and -50 < y < self.size[1] + 50):
            return
        k = max(5.0 * min(1, 0.4 + self.world.scale(m.pos)), 0.6 * self.shown_zoom * self.world.scale(m.pos))
        c, s = math.cos(m.angle + self.turn) * k, math.sin(m.angle + self.turn) * k
        if m.burning:
            f = random.uniform(1.8, 3.0)
            pygame.draw.line(surf, (255, 170, 60), (x - c, y + s), (x - c * f, y + s * f), max(2, int(k * 0.35)))
        pygame.draw.polygon(surf, BAD if m.hostile else WARN if guided else INK,
                            [(x + c, y - s), (x - c - s * 0.4, y + s - c * 0.4), (x - c + s * 0.4, y + s + c * 0.4)])

    def sights(self):
        """The aim of enemy rail guns that are arming, as (from, to, color). It turns bright once the aim is fixed."""
        out = []
        for muzzle, aim, armed, locked in self.world.fort.sights(self.world) if self.world.fort else ():
            way = (aim - muzzle) / max(math.hypot(*(aim - muzzle)), 1e-6)
            color = (255, 90, 70) if locked else (int(60 + 80 * armed), 28, 30)
            out.append((muzzle, muzzle + way * fort.REACH * 1.2, color))
        return out

    def draw_sights(self, surf):
        for a, b, color in self.sights():
            ends = self.px(a), self.px(b)
            if surf.get_rect().clipline(*ends):
                pygame.draw.aaline(surf, color, *ends)

    def aim_rail(self):
        """Where the slug of the gun being armed would go if it were fired now."""
        craft = self.world.player
        gun = max((i for i, p in enumerate(craft.parts) if p.armed), key=lambda i: craft.parts[i].armed, default=None) if craft else None
        if gun is None or craft.aim is None:
            return []
        slug, _ = rail.loaded(self.world, craft, gun)
        return [slug.pos, *self.world.predict(slug, 205)[0]]

    def draw_arming(self, surf):
        """The slug's path ahead, and a ring around the mouse that closes as the gun is armed."""
        if not self.slug_path:
            return
        dots = [self.px(p) for p in self.slug_path]
        for a, b in zip(dots, dots[1:]):
            if max(map(abs, a + b)) < 20000:
                pygame.draw.aaline(surf, (120, 170, 205), a, b)
        armed = max(p.armed for p in self.world.player.parts)
        x, y = pygame.mouse.get_pos()
        color = INK if armed >= 1 else (130, 175, 210)
        pygame.draw.circle(surf, (50, 60, 80), (x, y), 20, 3)
        pygame.draw.arc(surf, color, (x - 20, y - 20, 40, 40), math.pi / 2, math.pi / 2 + 2 * math.pi * armed, 3)
        text(surf, "ARMED" if armed >= 1 else f"Speed {rail.TOP_SPEED * armed:.0f}", (x, y + 26), color, 18, "midtop")

    def draw_mark(self, surf):
        """Where to point so that the shot meets the target, with a line to that target."""
        sight = self.sight
        if sight.mark is None or sight.kind != self.weapon:
            return
        (x, y), (tx, ty) = self.px(sight.mark), self.px(sight.thing.pos)
        if max(map(abs, (x, y, tx, ty))) > 20000:
            return
        far, ahead = math.hypot(tx - x, ty - y), sight.thing.radius * self.shown_zoom
        if sight.kind == "plasma":
            time = self.world.time
            for k in range(1, int(far / 9)):              # a string of drifting beads instead of a line
                share = (k + time * 2 % 1) * 9 / far
                sway = 3 * math.sin(share * far / 11 - 5 * time)
                spot = (x + (tx - x) * share - (ty - y) / far * sway, y + (ty - y) * share + (tx - x) / far * sway)
                pygame.draw.circle(surf, (190, 50, 130), spot, 1.5)
            draw_claws(surf, (255, 60, 120), x, y, 1.5 * time, 12 + 1.5 * math.sin(6 * time))
            return
        if far > ahead + 12:
            a, b = 12 / far, 1 - ahead / far
            pygame.draw.aaline(surf, (225, 80, 72), (x + (tx - x) * a, y + (ty - y) * a), (x + (tx - x) * b, y + (ty - y) * b))
        (draw_ring if sight.kind == "rail" else draw_cross)(surf, BAD, x, y, 2)

    def obstructed(self):
        """Whether the ship itself keeps all weapons of the chosen group from firing at the mouse."""
        craft = self.world.player
        return self.weapon in weapons.BLOCKABLE and not self.intro and weapons.obstructed(craft, self.chosen_weapons())

    def draw_obstructed(self, surf):
        """A bar through the mouse pointer while the ship is in its own line of fire."""
        if self.obstructed():
            x, y = pygame.mouse.get_pos()
            pygame.draw.circle(surf, BAD, (x, y), 15, 2)
            pygame.draw.line(surf, BAD, (x - 10, y + 10), (x + 10, y - 10), 2)
            text(surf, "Your ship is in the way", (x, y + 48 if self.slug_path else y + 20), BAD, 18, "midtop")

    def draw_goal(self, surf):
        """Corners around what the flight computer is flying to."""
        computer, craft = self.computer, self.world.player
        if computer.mode != "follow" or craft is None:
            return
        goal = computer.goal
        thing = goal if hasattr(goal, "surface_gravity") else getattr(self.world.radar.tracks.get(id(goal)), "thing", None)
        if thing is None:
            return
        (x, y), k = self.px(thing.pos), max(12, 1.15 * thing.radius * self.shown_zoom)
        if not (-k < x < self.size[0] + k and -k < y < self.size[1] + k):
            return
        for sx in (-1, 1):
            for sy in (-1, 1):
                pygame.draw.lines(surf, ACCENT, False, [(x + sx * k * 0.6, y + sy * k), (x + sx * k, y + sy * k), (x + sx * k, y + sy * k * 0.6)], 2)
        gap = max(0.0, math.hypot(*(thing.pos - craft.pos)) - thing.radius - craft.radius)
        text(surf, "Staying with it" if computer.there else f"Flying there, {gap:,.0f}", (x, y + k + 6), ACCENT, 18, "midtop")

    def draw_targeting(self, surf):
        """Brackets that close in on the target under the mouse and turn red once it is locked."""
        t = self.world.targeting
        if t is None:
            return
        mx, my = pygame.mouse.get_pos()
        reach = PICK_PIXELS
        if t.track is None:
            pygame.draw.circle(surf, WARN, (mx, my), reach, 1)
            text(surf, "Hover over a target", (mx, my + reach + 6), WARN, 18, "midtop")
            return
        x, y = self.px(t.track.thing.pos)
        progress = min(1.0, t.time / missiles.LOCK_TIME)
        k = max(12, t.track.thing.radius * self.shown_zoom * 1.2)
        k += 30 * (1 - progress)
        color = BAD if t.locked else WARN
        for sx in (-1, 1):
            for sy in (-1, 1):
                pygame.draw.lines(surf, color, False, [(x + sx * k * 0.5, y + sy * k), (x + sx * k, y + sy * k),
                                                       (x + sx * k, y + sy * k * 0.5)], 2)
        text(surf, "LOCKED, let go to launch" if t.locked else "Locking", (x, y + k + 6), color, 18, "midtop")

    def draw_plasma(self, surf, bolt):
        """A glowing ball with a flickering tail."""
        world, color = self.world, getattr(bolt, "color", PLASMA)
        r = max(2.0, bolt.size * world.scale(bolt.pos) * self.shown_zoom)
        back = (bolt.vel - (world.player.vel if world.player else 0) * world.scale(bolt.pos)) * 0.012
        for k in range(4, 0, -1):
            shade = 0.75 - 0.15 * k
            pygame.draw.circle(surf, tuple(int(c * shade) for c in color), self.px(bolt.pos - back * k), r * (1.1 - 0.17 * k))
        pygame.draw.circle(surf, color, self.px(bolt.pos), r * random.uniform(1.0, 1.2))
        pygame.draw.circle(surf, (255, 235, 255), self.px(bolt.pos), r * 0.55)

    def draw_warp(self, surf):
        """The bubble, light streaking past it, and what the pilot needs to know."""
        run, craft, (w, h) = self.world.warp, self.world.player, self.size
        if run is None or craft is None:
            return
        (x, y), r, power = self.px(craft.pos), (craft.radius + warp.GAP) * self.shown_zoom * run.strength(), run.strength()
        speed = math.hypot(*craft.vel)
        way = self.turned(craft.vel) * (1, -1) / max(speed, 1e-6)
        side = np.array([-way[1], way[0]])
        dice, reach, fast = random.Random(3), math.hypot(w, h), min(1.0, speed / warp.TOP_SPEED)
        for _ in range(int(50 * power * fast)):    # streaks of light, parting around the bubble
            off, start, pace = dice.uniform(-0.5, 0.5) * reach, dice.random(), dice.uniform(0.6, 1.4)
            along = (0.5 - (start + pace * self.world.time * 2) % 1) * reach
            off = math.copysign(math.hypot(off, 1.2 * r * math.exp(-(along / (3 * r + 1)) ** 2)), off)
            a = np.array([x, y]) + way * along + side * off
            pygame.draw.aaline(surf, tuple(int(c * 0.55 * power) for c in WARP_BLUE), a, a - way * min(speed, 1.5 * warp.TOP_SPEED) * 0.1 * pace)
        for k in range(4):
            glow = power * (1 - k / 4)
            pygame.draw.circle(surf, tuple(int(c * glow) for c in WARP_BLUE), (x, y), max(1, r + 3 * k), 2)
        place = self.world.course and np.array(self.px(self.world.course.pos))
        if run.warming:
            if place is not None:
                pygame.draw.aaline(surf, WARP_BLUE, (x, y), place)
                pygame.draw.circle(surf, WARP_BLUE, place, 7, 1)
            text(surf, "Warp drive warming up. Click where to go", (w / 2, 118), WARP_BLUE, 26, "center")
            text(surf, f"{run.warming:.1f}", (w / 2, 150), WARP_BLUE, 44, "center")
            return
        text(surf, "In warp. Click where to go" if not self.world.course else "In warp. Turn inside the lines", (w / 2, 118), WARP_BLUE, 26, "center")
        text(surf, f"{max(0.0, run.left):.1f}", (w / 2, 150), WARP_BLUE, 44, "center")
        for side, safe in run.safe.items():       # turns between these lines are safe at this speed
            if safe < 3:
                a = run.heading + side * safe + self.turn
                edge = np.array([math.cos(a), -math.sin(a)])
                pygame.draw.aaline(surf, WARN, np.array([x, y]) + edge * (r + 14), np.array([x, y]) + edge * 0.45 * min(w, h))
        mouse = self.pointer()
        off = run.off(craft, mouse)
        sharp = abs(off) > run.safe[1 if off > 0 else -1]
        pygame.draw.aaline(surf, BAD if sharp else GOOD, (x, y), self.px(mouse))
        if sharp:
            text(surf, "TOO SHARP", np.array(pygame.mouse.get_pos()) + (0, 20), BAD, 24, "center")
        if run.danger:
            text(surf, f"{run.danger[0].removeprefix('an ').removeprefix('a ').upper()} AHEAD", (w / 2, 186), BAD, 40, "center")

    def draw_hook(self, surf, hook):
        """The chain, and once it holds something, which way that would fly if let go now."""
        craft = self.world.player
        if craft is None or hook.part not in craft.parts:
            return
        _, here = harpoon.mount(craft, hook)
        gap = hook.pos - here
        dist = max(math.hypot(*gap), 1e-6)
        end = hook.pos - gap / dist * (hook.catch.radius if hook.catch is not None else 0.0)
        (x0, y0), (x1, y1) = self.px(here), self.px(end)
        color = tuple(int(a + (b - a) * hook.taut) for a, b in zip((150, 150, 135), (255, 190, 90)))
        pygame.draw.line(surf, color, (x0, y0), (x1, y1), 1)
        links = int(dist * self.shown_zoom / 9)
        for k in range(1, min(links, 200)):
            x, y = x0 + (x1 - x0) * k / links, y0 + (y1 - y0) * k / links
            pygame.draw.circle(surf, color, (x, y), 3, 1)
        pygame.draw.circle(surf, (225, 220, 190), (x1, y1), max(3, 0.35 * self.shown_zoom))
        if hook.holding:
            fling = hook.vel - craft.vel
            if math.hypot(*fling) > 3 and not hook.ground:
                for k in range(1, 9):
                    pygame.draw.circle(surf, WARN, self.px(hook.pos + fling * 0.2 * k), 2)
            if self.world.whale and self.world.whale.saddle:
                return
            text(surf, "Hold click to wind in, right click to let go", (self.size[0] / 2, 118), WARN, 20, "center")

    def draw_tractor(self, surf):
        """The player's beam, and those of flying saucers."""
        for c in self.world.crafts:
            if c.command and c.command.saucer and c.command.saucer.beam:
                self.draw_beam(surf, c, c.command.saucer.beam, (130, 255, 140))
        beam, craft = self.world.tractor, self.world.player
        if beam and craft and beam.pos is not None:
            self.draw_beam(surf, craft, beam, (120, 215, 255))
            text(surf, "Throwing" if beam.target is not None else "Let go of the click to hold it there" if beam.pulling else
                 "Click where to throw it, right click to let go", (self.size[0] / 2, 142), WARN, 20, "center")

    def draw_beam(self, surf, craft, beam, color):
        """A cone of light with rings that run in while it pulls, and stand still while it holds."""
        if beam.pos is None:
            return
        end, r = np.array(self.px(beam.pos), float), max(4.0, (beam.radius + 0.6) * self.shown_zoom)
        spots = craft.world_parts()
        for i, p in enumerate(craft.parts):
            if p.kind != "tractor":
                continue
            start = np.array(self.px(spots[i]), float)
            gap = end - start
            dist = max(math.hypot(*gap), 1.0)
            way = gap / dist
            side = np.array([-way[1], way[0]])
            for s in (-1, 1):
                pygame.draw.aaline(surf, tuple(int(c * 0.6) for c in color), start, end + side * s * r)
            for k in range(8):
                share = (k + (-self.world.time * 1.5 % 1 if beam.pulling else 0.5)) / 8
                at, wide = start + gap * share, side * r * share
                pygame.draw.line(surf, tuple(int(c * (0.4 + 0.5 * beam.effort)) for c in color), at - wide, at + wide, 2)
        pygame.draw.circle(surf, color, end, r, 2)

    def draw_whale(self, surf):
        q, time, z = self.world.whale, self.world.time, self.shown_zoom
        sick = lambda color, ill: tuple(int(a + (b - a) * q.poison) for a, b in zip(color, ill))
        skin, rim, scar = sick((22, 25, 34), (26, 40, 20)), sick((62, 72, 92), (88, 130, 50)), sick((48, 54, 68), (96, 150, 50))
        body, tail, *fins = ([self.px(p) for p in shape] for shape in q.outline(time))
        for shape in (*fins, tail):
            pygame.draw.polygon(surf, (15, 17, 25), shape)
            pygame.draw.aalines(surf, rim, True, shape)
        if q.jaw > 0.02:
            self.draw_maw(surf, q, time)
        pygame.draw.aalines(surf, rim, True, body)
        pygame.draw.polygon(surf, skin, body)
        for b in q.body:                             # rounds off the corners
            pygame.draw.circle(surf, skin, self.px(b.pos), b.radius * z)
        frames = []
        for b in q.body:
            a = q.lean(b)
            along = np.array([math.cos(a), math.sin(a)])
            frames.append((b, along, perp(along)))
        for k in (-3, -2, -1, 0, 1, 2, 3):           # grooves from the throat to the belly
            line = [self.px(b.pos + side * b.radius * 0.24 * k) for b, _, side in frames[1:8 - abs(k) // 2]]
            pygame.draw.aalines(surf, (36, 41, 54), False, line)
        for k, (b, along, side) in enumerate(frames):      # old scars and growths
            for m in range(5):
                turn, far = 2.4 * (5 * k + m), b.radius * (0.35 + 0.5 * ((7 * m + 3 * k) % 5) / 5)
                spot = self.px(b.pos + (along * math.cos(turn) + side * math.sin(turn)) * far)
                pygame.draw.circle(surf, scar, spot, max(1, z * (0.8 + (m + k) % 3 * 0.7)), max(1, int(0.35 * z)))
        craft = self.world.player
        for k, (place, size, least) in enumerate(q.eyes()):
            x, y = self.px(place)
            r = size * z
            if q.dead or q.health / whale.HEALTH <= least:                # put out
                pygame.draw.circle(surf, (58, 14, 22), (x, y), max(1, r * 0.8))
                continue
            awake = size > 4.5 or q.jaw > 0.3 or q.saddle and not q.tamed      # the small ones open when it is after something
            if not awake or math.sin(time * 0.37 + 2.1 * k) > 0.985:
                pygame.draw.circle(surf, (40, 44, 56), (x, y), max(1, r), max(1, int(0.3 * z)))
                continue
            glow = (225, 60, 45) if q.jaw > 0.3 else (120, 190, 150) if q.tamed else (214, 204, 150)
            pygame.draw.circle(surf, tuple(c // 4 for c in glow), (x, y), max(2, r * 1.35))
            pygame.draw.circle(surf, glow, (x, y), max(1, r))
            if craft:                                # every one of them looks at the ship
                gaze = craft.pos - place
                gaze = self.turned(gaze / max(math.hypot(*gaze), 1e-6))
                pygame.draw.circle(surf, (5, 5, 10), (x + gaze[0] * r * 0.4, y - gaze[1] * r * 0.4), max(1, r * 0.5))
        if q.saddle and not self.scene:
            text(surf, "It swims to the mouse and swallows enemies ahead of it. Right click to jump off" if q.tamed else "Riding! Right click to jump off",
                 (self.size[0] / 2, 142), WARN, 20, "center")

    def draw_maw(self, surf, q, time):
        """A round mouth with rings of teeth that turn against each other."""
        x, y = self.px(q.mouth)
        r = whale.MOUTH * 1.12 * q.jaw * self.shown_zoom
        pygame.draw.circle(surf, (30, 33, 44), (x, y), r * 1.14)
        pygame.draw.circle(surf, (62, 72, 92), (x, y), r * 1.14, 1)
        for ring, (far, color, n) in enumerate(((1.0, (70, 14, 22), 22), (0.74, (48, 8, 16), 17), (0.5, (28, 4, 10), 12))):
            pygame.draw.circle(surf, color, (x, y), r * far)
            for k in range(n):
                a = 2 * math.pi * k / n + time * (0.5, -0.8, 1.2)[ring]
                w, deep = 2.2 / n, far - 0.21
                pygame.draw.polygon(surf, (205, 198, 176), [(x + r * f * math.cos(a + d), y + r * f * math.sin(a + d))
                                                            for f, d in ((far, -w), (deep, 0), (far, w))])
        pygame.draw.circle(surf, (2, 0, 3), (x, y), r * 0.27)

    def draw_dread(self, surf):
        """The dark closes in from the edges when the whale, or an arm of the thing in the black hole, is near."""
        q, arms, here = self.world.whale, self.world.kraken, self.world.player
        if arms and arms.phase in ("judged", "fade", "dead"):
            return
        if here is None or not arms and (q is None or q.dead or q.tamed):
            return
        body = [j for a in arms.arms if a.alive for j in a.joints] if arms else q.body
        near = min((math.hypot(*(here.pos - b.pos)) - b.radius for b in body), default=math.inf) * (1.7 if arms else 1)
        if arms and here and arms.phase != "arms":
            near = math.hypot(*(here.pos - arms.hole.pos)) - arms.hole.radius
        strength = max(0.0, min(1.0, (420 - near) / 340))
        if strength <= 0:
            return
        if self.dark is None or self.dark.get_size() != self.size:
            w, h = 160, 100
            x, y = np.linspace(-1, 1, w)[:, None], np.linspace(-1, 1, h)[None]
            small = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.surfarray.pixels_alpha(small)[:] = (np.clip(np.sqrt(x * x + y * y) - 0.45, 0, 1) * 255).astype("uint8")
            self.dark = pygame.transform.smoothscale(small, self.size)
        self.dark.set_alpha(int(255 * strength))
        surf.blit(self.dark, (0, 0), special_flags=SMOOTH)

    def draw_air(self, surf, b):
        """The atmosphere, thinning out with height."""
        r, top, z = b.radius, b.radius + air.TOP, self.shown_zoom
        if not self.visible(b.pos, top):
            return
        sky = tuple(int(c * 0.45 + e * 0.55) for c, e in zip(b.color, (120, 175, 235)))
        if self.world.doom and self.world.doom.planet is b:               # smoke, lit from below
            sky = tuple(int(c + (e - c) * self.world.doom.front / math.pi) for c, e in zip(sky, (225, 75, 25)))
        x, y = self.px(b.pos)
        if air.TOP * z < 30:
            for k in range(5, 0, -1):
                share = air.density(b, air.TOP * k / 6) * 0.8 + 0.03
                pygame.draw.circle(surf, tuple(int(d + (c - d) * share) for c, d in zip(sky, (4, 5, 12))), (x, y), (r + air.TOP * k / 6) * z)
            return
        w, h = self.size
        cell = 16
        a, c = np.arange(0, w + cell, cell)[:, None], np.arange(0, h + cell, cell)[None]
        height = np.maximum(np.sqrt((a - x) ** 2 + (c - y) ** 2) / z - r, 0)
        thick = np.where(height < air.TOP, (np.exp(-height / air.THINNING) - air.VACUUM) / (1 - air.VACUUM), 0)
        small = pygame.Surface(thick.shape, pygame.SRCALPHA)
        small.fill((*sky, 0))
        pygame.surfarray.pixels_alpha(small)[:] = (190 * thick).astype("uint8")
        surf.blit(pygame.transform.smoothscale(small, (thick.shape[0] * cell, thick.shape[1] * cell)), (-cell // 2, -cell // 2), special_flags=SMOOTH)

    def draw_heat(self, surf, craft):
        """Air glowing in front of a ship that comes in fast, and streaming past it."""
        way = craft.vel / math.hypot(*craft.vel)
        hot = min(1.0, (craft.wind - 600) / 3000)
        color = (int(90 + 165 * hot), int(50 + 90 * hot), int(40 + 20 * hot))
        for spot, share in zip(craft.world_parts(), craft.exposed if craft.exposed is not None and len(craft.exposed) == len(craft.parts) else ()):
            if share < 1:
                continue
            for side in (-1, -0.4, 0.4, 1):
                start = spot + way * (0.9 - 0.4 * abs(side)) + perp(way) * side * 0.65
                end = start - way * random.uniform(2, 4 + 9 * hot) + perp(way) * side * random.uniform(0.2, 1.2)
                pygame.draw.line(surf, color, self.px(start), self.px(end), max(1, int(0.25 * self.shown_zoom)))

    def draw_tail(self, surf, a):
        """Gas and dust streaming away from the sunlight, and a glow around the ice."""
        z, r = self.shown_zoom, a.size
        if r * z < 0.5:
            return
        dice, side = random.Random(int(r * 10)), perp(-comet.SUN)
        for k in range(46):
            off, long = dice.uniform(-1, 1), dice.uniform(4, 13) * r
            flow = 0.5 + 0.5 * math.sin(self.world.time * dice.uniform(0.5, 1.6) + 6 * dice.random())
            start = a.pos + side * off * r * 0.95
            end = start - comet.SUN * long * (0.7 + 0.3 * flow) + side * off * long * 0.12
            for n in range(5):
                shade = (1 - n / 5) * (0.22 + 0.3 * flow) * (1 - 0.5 * abs(off))
                p, q = start + (end - start) * n / 5, start + (end - start) * (n + 1) / 5
                pygame.draw.line(surf, tuple(int(c * shade) for c in (130, 205, 235)), self.px(p), self.px(q), max(1, int(r * z * 0.045 * (1 - n / 6))))
        size = int(1.7 * r * z)
        if size < 900 and self.visible(a.pos, 1.7 * r):
            glow = pygame.Surface((2 * size, 2 * size), pygame.SRCALPHA)
            for k in range(16):
                pygame.draw.circle(glow, (140, 215, 245, 5 + 8 * k), (size, size), size * (1 - k / 38))
            x, y = self.px(a.pos)
            surf.blit(glow, (x - size, y - size), special_flags=SMOOTH)

    def draw_fates(self, surf):
        """Where the pieces of the comet are heading."""
        for fate in self.world.peril.fates if self.world.peril else ():
            bad = fate.lowest < air.TOP
            color = (225, 110, 60) if bad else (70, 150, 90)
            dots = [self.px(p) for p in fate.path]
            for a, b in zip(dots[::2], dots[1::2]):
                if max(map(abs, a + b)) < 20000:
                    pygame.draw.aaline(surf, color, a, b)
            x, y = dots[-1]
            if fate.hits is not None and max(abs(x), abs(y)) < 20000:
                pygame.draw.circle(surf, BAD, (x, y), 9, 2)

    def draw_gloom(self, surf, pos, reach):
        """A dim glow around a place, so that black shapes show in front of it."""
        w, h = self.size
        x, y = np.linspace(0, w, 96, dtype=np.float32)[:, None], np.linspace(0, h, 60, dtype=np.float32)[None]
        cx, cy = self.px(pos)
        far = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / (reach * self.shown_zoom)
        glow = np.clip(1 - far, 0, 1) ** 1.5
        if glow.max() > 0.01:
            small = pygame.surfarray.make_surface((glow[..., None] * np.array([58, 34, 62])).astype(np.uint8))
            surf.blit(pygame.transform.smoothscale(small, self.size), (0, 0), special_flags=pygame.BLEND_ADD)

    def draw_kraken(self, surf, beast):
        """Darkness that reaches out of the hole: one black shape, with the light around the hole running out along its edge."""
        z, time, craft = self.shown_zoom, self.world.time, self.world.player
        hole = beast.hole
        if beast.phase == "dead":
            return
        self.draw_gloom(surf, hole.pos, 620.0 + 2 * (hole.radius - kraken.HORIZON))
        if beast.phase == "swell" and craft:                          # how far it is going to reach
            if self.visible(hole.pos, kraken.SWOLLEN) and math.sin(5 * time) > -0.4:
                pygame.draw.circle(surf, BAD, self.px(hole.pos), kraken.SWOLLEN * z, 2)
            far = math.hypot(*(craft.pos - hole.pos)) - hole.radius
            text(surf, f"GET AWAY! It is {max(0, far):.0f} behind you", (self.size[0] / 2, 142), BAD, 32, "center")
        dark = []                                                    # [edges, light of the rim along them, from 0 to 1, whether it holds something]
        for spots, radii, _, age in beast.severed:
            left, right = kraken.sides(spots, np.array(radii) * (1 - age / 5))
            dark.append((left, right, np.full(len(left), 0.35 * (1 - age / 5)), False))
        for arm in beast.arms:
            if arm.alive:
                left, right = beast.shadow(arm)
                hurt = 1 - arm.health / kraken.HEALTH
                glow = np.repeat([j.glow for j in arm.joints], 4)
                light = 0.25 + 0.75 * np.exp(-np.linspace(0, 5, len(left))) + 0.2 * hurt
                light[-len(glow):] += 0.6 * glow
                dark.append((left, right, np.minimum(light, 1), arm.mood == "hold"))
                dark += [(*kraken.sides(f, r), np.full(4 * len(f) - 3, 0.35), arm.mood == "hold") for f, r in beast.fingers(self.world, arm)]
        x, y = self.px(hole.pos)
        r = hole.radius * z
        for wide, color in ((5.0, (74, 36, 24)), (3.0, (150, 80, 38)), (1.2, (255, 205, 140)), (0.0, (0, 0, 0))):     # one outline around all of it
            pygame.draw.circle(surf, color, (x, y), max(r + wide * z, r + 1.5 * (wide > 0)))
            for left, right, light, holds in dark:
                grow = np.maximum(wide * light, wide * 0.3)[:, None]
                if wide and z < 1:
                    grow = np.maximum(grow, 1 / z)
                across = left - right
                across /= np.maximum(np.sqrt((across ** 2).sum(1, keepdims=True)), 1e-6)
                a, b = [self.px(p) for p in left + across * grow], [self.px(p) for p in right - across * grow]
                faint = np.array((120, 34, 40) if holds else (62, 44, 78))
                if beast.weak and (beast.weak > 3 or math.sin(14 * time) > 0):      # they can be hurt, but not for much longer
                    faint = np.array((215, 60, 40))
                for k in range(0, len(a) - 1, 4):
                    m = min(k + 4, len(a) - 1)
                    shape = a[k:m + 1] + b[k:m + 1][::-1]
                    xs, ys = [p[0] for p in shape], [p[1] for p in shape]
                    if max(xs) < 0 or min(xs) > self.size[0] or max(ys) < 0 or min(ys) > self.size[1]:
                        continue
                    shade = color
                    if wide:
                        lit = light[min(k + 2, m)]
                        shade = faint * (0.5 + 0.5 / wide) * (0.5 + lit)
                        shade = np.minimum(shade + (np.array(color) - shade) * max(0.0, (lit - 0.45) / 0.55), 255)
                    pygame.draw.polygon(surf, shade, shape)
                    pygame.draw.circle(surf, shade, ((a[m][0] + b[m][0]) / 2, (a[m][1] + b[m][1]) / 2), math.hypot(a[m][0] - b[m][0], a[m][1] - b[m][1]) / 2)
        if beast.gulp and r > 2:                                     # gold went in
            k = beast.gulp
            pygame.draw.circle(surf, tuple(int(c * k) for c in (255, 200, 80)), (x, y), r + (4 + 26 * (1 - k)) * z, max(1, int(3 * k * z)))
        for beam in beast.beams:
            self.draw_radiation(surf, hole, beam)
        awake = beast.phase not in ("arms", "beams")
        self.lid = self.lid + (1 - self.lid) * 0.06 if awake else beast.lid         # its eye is shut until somebody comes close
        lid = self.lid if self.lid > 0.05 and (not awake or math.sin(time * 0.43) < 0.985) else 0.0
        r = hole.radius * z * 0.8
        if lid and r > 3 and self.visible(hole.pos, hole.radius):
            glow = (225, 60, 40) if awake else tuple(int(c + (255 - c) * beast.pupil.glow) for c in ((235, 90, 45) if beast.phase == "beams" else (225, 150, 50)))
            gaze = self.turned(craft.pos - hole.pos) / max(math.hypot(*(craft.pos - hole.pos)), 1e-6) if craft else np.zeros(2)
            n, full, r = 24, r, min(r, 500.0)                         # a huge eye is drawn smaller and blown up
            top = [(x - r + 2 * r * k / n, y - lid * 0.62 * r * math.sin(math.pi * k / n)) for k in range(n + 1)]
            low = [(px, 2 * y - py) for px, py in reversed(top)]
            layer = pygame.Surface((int(2 * r) + 4, int(2 * r) + 4), pygame.SRCALPHA)
            ox, oy = x - r - 2, y - r - 2
            shape = [(px - ox, py - oy) for px, py in top + low]
            pygame.draw.polygon(layer, (*[c // 5 for c in glow], 255), shape)
            cx, cy = r + 2 + gaze[0] * r * 0.38, r + 2 - gaze[1] * r * 0.2
            for k in range(5, 0, -1):
                pygame.draw.circle(layer, tuple(int(c * (1.1 - 0.17 * k)) for c in glow), (cx, cy), r * 0.1 * k)
            for k in range(30):
                a = 2 * math.pi * k / 30
                pygame.draw.aaline(layer, tuple(c // 3 for c in glow), (cx + 0.16 * r * math.cos(a), cy + 0.16 * r * math.sin(a)), (cx + 0.48 * r * math.cos(a), cy + 0.48 * r * math.sin(a)))
            pygame.draw.ellipse(layer, (0, 0, 0), (cx - r * 0.1, cy - r * 0.42, r * 0.2, r * 0.84))
            mask = pygame.Surface(layer.get_size(), pygame.SRCALPHA)
            pygame.draw.polygon(mask, (255, 255, 255, 255), shape)
            layer.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            if full > r:
                k = full / r
                seen = pygame.Rect(r + 2 - x / k, r + 2 - y / k, self.size[0] / k + 2, self.size[1] / k + 2).clip(layer.get_rect())
                if seen.width and seen.height:
                    part = pygame.transform.smoothscale(layer.subsurface(seen), (int(seen.width * k), int(seen.height * k)))
                    surf.blit(part, (x + (seen.x - r - 2) * k, y + (seen.y - r - 2) * k), special_flags=SMOOTH)
            else:
                surf.blit(layer, (ox, oy), special_flags=SMOOTH)
        if craft and beast.holding(craft):
            text(surf, "It has you! Shoot the arm, or pull away from the hole" if beast.weak else "It has you! Shoot its eye, or pull away from the hole", (self.size[0] / 2, 142), BAD, 24, "center")

    def draw_radiation(self, surf, hole, beam):
        """A flickering thread at first, then a broad shaft of light."""
        side = perp(beam.way)
        start, end = hole.pos + beam.way * hole.radius * 0.95, hole.pos + beam.way * kraken.BEAM_LONG
        if beam.age < kraken.TRICKLE:
            near = beam.age / kraken.TRICKLE                  # it gets brighter as the danger comes closer
            a, b = self.px(start), self.px(end)
            if random.random() < 0.55 + 0.45 * near:
                pygame.draw.line(surf, tuple(int(c * (0.35 + 0.5 * near)) for c in (150, 255, 170)), a, b, 1 + (near > 0.6))
            for _ in range(10):                               # drops of light run along it
                x, y = self.px(start + beam.way * random.uniform(0, 900) + side * random.uniform(-1, 1) * 3 * near)
                pygame.draw.circle(surf, (190, 255, 200), (x, y), random.choice((1, 2)))
            return
        for wide, color in ((1.5, (20, 70, 40)), (1.0, (80, 210, 120)), (0.6, (190, 255, 205)), (0.25, (255, 255, 255))):
            w = kraken.BEAM * wide * beam.strength * random.uniform(0.92, 1.05)
            shape = [self.px(p) for p in (start + side * w * 0.5, end + side * w, end - side * w, start - side * w * 0.5)]
            pygame.draw.polygon(surf, color, shape)

    def draw_eye(self, surf, place, size, craft, glow):
        x, y = self.px(place)
        r = size * self.shown_zoom
        if r < 1.5:
            return
        pygame.draw.circle(surf, tuple(c // 4 for c in glow), (x, y), r * 1.35)
        pygame.draw.circle(surf, glow, (x, y), r)
        gaze = self.turned(craft.pos - place) / max(math.hypot(*(craft.pos - place)), 1e-6) if craft else np.zeros(2)
        pygame.draw.circle(surf, (5, 5, 10), (x + gaze[0] * r * 0.4, y - gaze[1] * r * 0.4), max(1, r * 0.5))

    def draw_body(self, surf, b):
        if b.hole:
            self.draw_hole(surf, b)
            return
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
                if b.deadly:
                    for k in (1.5, 1.3, 1.12):
                        pygame.draw.circle(surf, tuple(int(c * (0.62 - 0.36 * k)) for c in b.color), (x, y), r * k)
                pygame.draw.circle(surf, b.color, (x, y), max(r, 3))
                if not b.deadly:
                    pygame.draw.circle(surf, tuple(int(c * 0.82) for c in b.color), (x, y), max(r * 0.985 - 2, 2))
        crowded = any(o.reach > b.reach and math.hypot(*(o.pos - b.pos)) * self.shown_zoom < 45 for o in self.world.bodies)
        if self.shown_zoom < 0.6 and not crowded:
            text(surf, b.name, (x, y + max(r, 4) + 6), DIM, 18, "midtop")

    def draw_base(self, surf, base):
        """The hangar: a pad with a building beside it, or a station in orbit. From far away only a mark is left."""
        x, y = self.px(base.pos)
        z = self.shown_zoom
        if not (-300 * z < x < self.size[0] + 300 * z and -300 * z < y < self.size[1] + 300 * z):
            return
        if z < 0.8:
            mark = [(x, y - 7), (x + 6, y - 1), (x + 6, y + 5), (x - 6, y + 5), (x - 6, y - 1)]
            pygame.draw.polygon(surf, (150, 215, 255), mark)
            if self.map:
                text(surf, "Hangar", (x, y - 10), DIM, 16, "midbottom")
            return
        up, dark, light, glow = base.up, (62, 72, 92), (120, 134, 158), (150, 215, 255)
        side, blink = perp(up), self.world.time % 1.6 < 0.8
        if base.body is None:
            at = lambda a, r: self.px(base.pos + r * np.array([math.cos(a), math.sin(a)]))
            for k in range(8):                                  # a ring with an open middle, where the ship is held
                a, b = 2 * math.pi * k / 8, 2 * math.pi * (k + 0.8) / 8
                pygame.draw.polygon(surf, dark, [at(a, 22), at(b, 22), at(b, 27), at(a, 27)])
                pygame.draw.lines(surf, light, True, [at(a, 22), at(b, 22), at(b, 27), at(a, 27)])
                if blink != k % 2:
                    pygame.draw.circle(surf, glow, at((a + b) / 2, 21), max(1, int(0.4 * z)))
            for k in range(2):
                a = math.pi * k
                pygame.draw.polygon(surf, (48, 78, 130), [at(a - 0.12, 28), at(a + 0.12, 28), at(a + 0.08, 46), at(a - 0.08, 46)])
            return
        bend = lambda s: math.sqrt(max(0.0, base.body.radius ** 2 - s * s)) - base.body.radius      # the ground falls away to the sides
        at = lambda s, height: self.px(base.pos + side * s + up * (height + bend(s)))
        pygame.draw.polygon(surf, light, [at(-9, -0.1), at(9, -0.1), at(9, -1.2), at(-9, -1.2)])
        for s in (-9, 9):
            pygame.draw.circle(surf, WARN if blink else dark, at(s, 0.3), max(1, int(0.35 * z)))
        hall = [at(16, -1), at(16, 7), at(19, 10), at(25, 11.5), at(31, 10), at(34, 7), at(34, -1)]
        pygame.draw.polygon(surf, dark, hall)
        pygame.draw.lines(surf, light, True, hall)
        pygame.draw.polygon(surf, (26, 32, 46), [at(18, -0.5), at(18, 7), at(32, 7), at(32, -0.5)])
        for s in (20, 25, 30):
            pygame.draw.line(surf, glow, at(s - 1.2, 6.4), at(s + 1.2, 6.4), max(1, int(0.3 * z)))
        pygame.draw.line(surf, light, at(37, -1), at(37, 15), max(1, int(0.3 * z)))
        pygame.draw.circle(surf, BAD if blink else dark, at(37, 15), max(1, int(0.5 * z)))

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
        if self.world.player is None or self.world.player.landed or len(points) < 2:
            return
        for b, pos in zip(self.world.bodies, getattr(self.world, "meeting", ())):      # where moving holes will be
            pygame.draw.circle(surf, (150, 95, 60), self.px(pos), max(4, b.radius * self.shown_zoom), 1)
        dots = [self.px(p) for p in points]
        close = self.shown_zoom >= 3                       # dashes would be longer than the screen
        dots = [self.px(self.world.player.pos)] + dots if close else dots
        for a, b in zip(dots, dots[1:]) if close else zip(dots[::2], dots[1::2]):
            if max(map(abs, a + b)) < 20000:
                pygame.draw.line(surf, (36, 68, 104) if close else ACCENT, a, b)
        if target:
            x, y = dots[-1]
            if abs(x) < 20000 and abs(y) < 20000:
                pygame.draw.circle(surf, BAD, (x, y), 5, 2)

    def draw_asteroid(self, surf, a):
        if a.radius * self.shown_zoom < 2:
            surf.fill(GOLD if a.gold else (205, 180, 135), (*self.px(a.pos), 3, 3))     # tan, to stand out from the stars
            return
        pts = [self.px(a.pos + a.radius * k * np.array([math.cos(t + a.angle), math.sin(t + a.angle)]))
               for t, k in a.shape]
        b = self.world.nearest_body(a.pos)
        glow = b.dimming(math.hypot(*(a.pos - b.pos)))     # light climbing out of a hole reddens and dims
        color = (int(a.shade * glow ** 0.5), int(a.shade * glow ** 1.5), int(a.shade * 0.95 * glow ** 2))
        if a.ice:
            color = (145, 178, 197)
        if a.gold:
            color = (138, 104, 46)
        color = tuple(int(c + (hot - c) * 0.7 * a.glow) for c, hot in zip(color, (255, 110, 40)))
        pygame.draw.polygon(surf, color, pts)
        pygame.draw.polygon(surf, tuple(int(c * 0.6) for c in color), pts, 2)
        if a.gold:                                       # nuggets, which glint one after the other
            z = self.shown_zoom
            for k, (t, far, r) in enumerate(a.nuggets):
                spot = self.px(a.pos + a.radius * far * np.array([math.cos(t + a.angle), math.sin(t + a.angle)]))
                pygame.draw.circle(surf, GOLD, spot, max(1, r * a.radius * z))
                shine = math.sin(3 * self.world.time + 2.4 * k)
                if shine > 0.8:
                    long = max(3, 0.5 * a.radius * z * (shine - 0.8) * 5)
                    for dx, dy in ((long, 0), (0, long)):
                        pygame.draw.line(surf, (255, 250, 215), (spot[0] - dx, spot[1] - dy), (spot[0] + dx, spot[1] + dy))
        if a.ice:                                        # craters, and a dark side away from the sun
            dice = random.Random(int(a.size * 10))
            for _ in range(13):
                t, far, r = dice.uniform(0, 6.28) + a.angle, dice.uniform(0.1, 0.75) * a.radius, dice.uniform(0.05, 0.15) * a.radius
                spot = a.pos + far * np.array([math.cos(t), math.sin(t)])
                pygame.draw.circle(surf, (98, 128, 148), self.px(spot), r * self.shown_zoom)
                pygame.draw.circle(surf, (122, 155, 175), self.px(spot - comet.SUN * r * 0.25), r * 0.8 * self.shown_zoom)
            night = [a.pos + a.radius * k * np.array([math.cos(t + a.angle), math.sin(t + a.angle)]) for t, k in a.shape]
            for deep, shade in ((0.35, (120, 152, 172)), (0.6, (84, 110, 130))) if a.radius * self.shown_zoom > 12 else ():
                rim = [p for p in night if (p - a.pos) @ comet.SUN < -deep * a.radius]
                if len(rim) > 2:
                    rim.sort(key=lambda p: math.atan2(*(np.array([[comet.SUN[1], -comet.SUN[0]], comet.SUN]) @ (p - a.pos))))
                    pygame.draw.polygon(surf, shade, [self.px(p) for p in rim])
        self.draw_cracks(surf, a, color)

    def draw_cracks(self, surf, a, color):
        """More and longer cracks the closer it is to breaking. They glow while a laser heats them."""
        size = a.radius * self.shown_zoom
        if a.damage <= 0 or size < 5:
            return
        dark = tuple(int(c * 0.25 + (hot - c * 0.25) * a.glow) for c, hot in zip(color, (255, 215, 120)))
        for n, crack in enumerate(a.cracks):
            grown = min(1.0, a.damage * (len(a.cracks) + 1) - n)     # one after the other
            if grown <= 0:
                break
            points = [self.px(a.pos + a.radius * r * np.array([math.cos(t + a.angle), math.sin(t + a.angle)])) for t, r in crack]
            far = grown * (len(points) - 1)
            k = min(int(far), len(points) - 2)
            tip = tuple(p + (q - p) * (far - k) for p, q in zip(points[k], points[k + 1]))
            pygame.draw.lines(surf, dark, False, points[:k + 1] + [tip], max(1, int(size / 25)))

    def draw_herd(self, surf, herd):
        """Barns, and the cows and people around them."""
        z, planet = self.shown_zoom, herd.planet
        def frame(angle, height):
            x, y = self.px(planet.pos + (planet.radius + height) * np.array([math.cos(angle), math.sin(angle)]))
            c, s = math.cos(angle - math.pi / 2 + self.turn), math.sin(angle - math.pi / 2 + self.turn)
            return lambda u, v: (x + (u * c - v * s) * z, y - (u * s + v * c) * z)
        for angle in herd.barns:
            if self.visible(planet.pos + planet.radius * np.array([math.cos(angle), math.sin(angle)]), 10):
                cattle.draw_barn(surf, frame(angle, 0.0))
        for i, a in enumerate(herd.animals):
            if a.aboard or not self.visible(a.pos, 3):
                continue
            if z < 1.5:                       # too small for legs
                surf.fill((235, 230, 220), (*self.px(a.pos), 2, 2))
                continue
            legs = 9 * self.world.time + i if a.height > 0 else (3 * a.angle * planet.radius if abs(a.speed) > 0.3 else 0.0)
            if a.kind == "cow":
                cattle.draw_cow(surf, frame(a.angle, a.height + 0.8), legs, -a.facing)
            else:
                cattle.draw_person(surf, frame(a.angle, a.height + 0.8), legs, -a.facing, i // 4, a.height > 0 or abs(a.speed) > 2)

    def draw_bins(self, surf, mine):
        """Open containers, with the gold that is in them."""
        z = self.shown_zoom
        for k, tons in enumerate(mine.filled):
            floor, up = mine.place(k)
            if not self.visible(floor, 12):
                continue
            side = perp(up)
            at = lambda s, h: self.px(floor + side * s + up * h)
            w, high, fill = mining.WIDE, mining.HIGH, min(1.0, tons / missions.NEED)
            if z < 0.8:
                pygame.draw.circle(surf, GOLD, self.px(floor), 4)
                continue
            pygame.draw.polygon(surf, (44, 50, 64), [at(-w, -0.6), at(w, -0.6), at(w, high), at(-w, high)])
            if fill:
                heap = [at(s * w, high * (0.15 + 0.85 * fill) + 1.1 * math.sin(5.3 * s + 1) * (1 - s * s)) for s in np.linspace(-1, 1, 15)]
                pygame.draw.polygon(surf, GOLD, [at(-w, 0), *heap, at(w, 0)])
                pygame.draw.lines(surf, (255, 236, 150), False, heap, max(1, int(0.25 * z)))
            for s in (-1, 1):
                pygame.draw.polygon(surf, (196, 146, 50), [at(s * w, -0.6), at(s * (w + 0.8), -0.6), at(s * (w + 1.6), high + 1), at(s * (w + 0.8), high + 1)])
            pygame.draw.line(surf, (120, 134, 158), at(-w, 0.2), at(w, 0.2), max(1, int(0.4 * z)))

    def draw_crew(self, surf, crew):
        """The grays, with their guns pointing at the player."""
        for g in crew:
            if not self.visible(g.pos, 3 * g.tall):
                continue
            (x, y), z = self.px(g.pos), self.shown_zoom * g.tall
            if getattr(g, "height", 0) > 0:   # still on the way down
                side = perp(g.up)
                for wide, color in ((1.7, (24, 74, 48)), (1.0, (46, 128, 82))):
                    foot, top = g.pos - (g.height + 0.9) * g.up, g.pos + 60 * g.up
                    pygame.draw.polygon(surf, color, [self.px(foot - wide * side), self.px(foot + wide * side), self.px(top + 0.4 * wide * side), self.px(top - 0.4 * wide * side)])
            if z < 1.5:                       # too small for legs
                surf.fill((170, 190, 175), (x, y, 2, 2))
                continue
            fallen = getattr(g, "fallen", 0.0)
            lean = g.facing * math.pi / 2 * fallen ** 2              # a beaten giant falls over, around its feet
            c, s = math.cos(g.angle_on - math.pi / 2 + self.turn + lean), math.sin(g.angle_on - math.pi / 2 + self.turn + lean)
            gun = g.gun - g.angle_on + math.pi / 2
            foot = self.px(g.pos - 0.9 * g.tall * g.up)
            at = lambda u, v: (foot[0] + (u * c - (v + 0.9) * s) * z, foot[1] - (u * s + (v + 0.9) * c) * z)
            cattle.draw_gray(surf, at, g.walk / g.tall, -g.facing, gun)
            glow = getattr(g, "charging", 0.0)
            if glow > 0 and not self.intro:
                pygame.draw.circle(surf, (int(190 * glow), int(255 * glow), int(200 * glow)), at(1.12 * math.cos(gun), 0.35 + 1.12 * math.sin(gun)), 0.3 * z * glow)

    def draw_scanner(self, surf, craft):
        """The red eye of the machine people's mothership, which looks from side to side."""
        x, y = self.px(craft.world_parts()[craft.parts.index(craft.command)])
        z, c, s = self.shown_zoom, math.cos(craft.angle + self.turn), math.sin(craft.angle + self.turn)
        at = lambda u, v: (x + (u * c - v * s) * z, y - (u * s + v * c) * z)
        pygame.draw.line(surf, (24, 8, 10), at(-2.4, 0), at(2.4, 0), max(3, int(1.1 * z)))
        look = 1.9 * math.sin(1.8 * self.world.time)
        for far, k in ((0.55, 0.35), (0.35, 0.7), (0.18, 1.0)):
            pygame.draw.circle(surf, (int(255 * k), int(60 * k), int(40 * k)), at(look, 0), max(2, far * z))

    def draw_saucer(self, surf, craft):
        """A classic flying saucer. Damage shows as cracks, holes, dead lights and smoke."""
        z, (c, s) = self.shown_zoom * craft.scale, (math.cos(craft.angle + self.turn), math.sin(craft.angle + self.turn))
        x, y = self.px(craft.command and craft.world_parts()[craft.parts.index(craft.command)])
        at = lambda u, v: (x + (u * c - v * s) * z, y - (u * s + v * c) * z)
        ring = lambda wide, high, up, a0=0.0, a1=2 * math.pi: [at(wide * math.cos(a0 + (a1 - a0) * k / 28), up + high * math.sin(a0 + (a1 - a0) * k / 28))
                                                              for k in range(29)]
        hurt, time = craft.owner.hurt if craft.owner else 1.0, self.world.time
        dice = random.Random(id(craft.command))
        for k in range(int(9 * (hurt - 0.45) / 0.55)):       # smoke that trails away behind it
            age = (time * 0.7 + k / 9) % 1
            spot = at(dice.uniform(-2, 2) + 0.5 * math.sin(5 * k + time), 0.6 + 3.5 * age)
            pygame.draw.circle(surf, tuple(int(c * (1 - 0.7 * age)) for c in (88, 84, 92)), spot, max(1, (0.25 + 0.5 * age) * z))
        pygame.draw.polygon(surf, (120, 195, 215), ring(1.5, 1.6, 0.3, 0, math.pi))
        pygame.draw.polygon(surf, INK, ring(1.5, 1.6, 0.3, 0, math.pi), 1)
        pygame.draw.polygon(surf, tuple(int(a + (b - a) * 0.6 * hurt) for a, b in zip((150, 155, 172), (92, 78, 76))), ring(3.1, 0.95, 0.0))
        pygame.draw.polygon(surf, (95, 100, 118), ring(3.1, 0.95, 0.0, math.pi, 2 * math.pi))
        pygame.draw.polygon(surf, (70, 74, 90), ring(1.2, 0.5, -0.85))
        pygame.draw.polygon(surf, BAD, ring(3.1, 0.95, 0.0), max(1, int(z * 0.1)))
        for k in range(7):                            # lights that run around the rim
            lit = int(time * 8) % 7 == k
            dead = hurt > 0.15 + 0.8 * (k * 3 % 7) / 7       # they go out one by one
            pygame.draw.circle(surf, (48, 46, 50) if dead else (255, 240, 140) if lit else (150, 120, 60), at(-2.4 + 0.8 * k, -0.1), max(1, 0.17 * z))

        thin, black = max(1, int(z * 0.09)), (24, 22, 28)
        dice = random.Random(id(craft.command) + 1)          # so that old cracks stay where they are
        for k in range(math.ceil(11 * hurt)):                # cracks that start at the rim and grow towards the middle
            a, grown = dice.uniform(0, 2 * math.pi), min(1.0, 11 * hurt - k)
            points = [at(3.1 * r * math.cos(a + bend), 0.95 * r * math.sin(a + bend))
                      for r, bend in ((1.0, 0.0), *((1 - 0.24 * j * grown, dice.uniform(-0.28, 0.28)) for j in (1, 2, 3)))]
            pygame.draw.lines(surf, black, False, points, thin)
        dice = random.Random(id(craft.command) + 2)
        for k in range(int(5 * max(0.0, hurt - 0.35) / 0.65 + 0.5)):       # holes, with fire inside
            u, v, r = dice.uniform(-2.3, 2.3), dice.uniform(-0.45, 0.35), dice.uniform(0.2, 0.34)
            pygame.draw.circle(surf, black, at(u, v), max(2, r * z))
            pygame.draw.circle(surf, (255, int(110 + 60 * math.sin(13 * time + k)), 40), at(u, v), max(1, 0.5 * r * z))
        if hurt > 0.4:                                       # the dome cracks too
            for u, v in ((-0.9, 1.1), (0.2, 1.7), (0.9, 0.9)):
                pygame.draw.lines(surf, INK, False, [at(0.1, 0.9), at(0.5 * u + 0.1, 0.5 * v + 0.35), at(u, v)], thin)

    def draw_craft(self, surf, craft):
        if craft.angel and archangel.RADIUS * self.shown_zoom * craft.scale > 12:
            archangel.draw(surf, *self.px(craft.pos), archangel.RADIUS * self.shown_zoom * craft.scale, craft.angle + self.turn, self.world.time,
                           pygame.mouse.get_pos(), craft.command.firing)      # its eyes follow the mouse
            return
        if self.shown_zoom * craft.scale < ICON_ZOOM:
            x, y = self.px(craft.pos)
            if craft is self.world.player:
                c, s = math.cos(craft.angle + self.turn), math.sin(craft.angle + self.turn)
                pygame.draw.polygon(surf, INK, [(x + u * c - v * s, y - u * s - v * c) for u, v in ((0, 11), (-6, -7), (6, -7))])
            elif craft.command:
                pygame.draw.circle(surf, BAD, (x, y), max(5, 0.6 * craft.radius * self.shown_zoom))
            else:
                pygame.draw.circle(surf, DIM, (x, y), 2)
            return
        if craft.walker:
            (x, y), z = self.px(craft.pos), self.shown_zoom
            c, s = math.cos(craft.angle + self.turn), math.sin(craft.angle + self.turn)
            way = craft.aim - craft.pos if craft.aim is not None else -perp(craft.up)
            aim = math.atan2(way[1], way[0]) - craft.angle
            cattle.draw_farmer(surf, lambda u, v: (x + (u * c - v * s) * z, y - (u * s + v * c) * z), 1.6 * craft.walked, -craft.facing, aim,
                               0.35 * max(0.0, 1 - craft.unfired / 0.2))
            return
        if craft.command and craft.command.saucer:
            self.draw_saucer(surf, craft)
            return
        R, z = craft.rotation(), self.shown_zoom * craft.scale
        for p, centre in zip(craft.parts, craft.world_parts()):
            up = self.turned(R @ np.array(p.facing, float)) * z
            throttle = 0.35 + 0.65 * p.firing
            cx, cy = self.px(centre)
            flame = random.uniform(0.7, 1.2) * ({"side": 0.5, "ion": 0.9}.get(p.kind, 1.6)) * throttle if p.firing > 0.03 else 0
            draw_part(surf, p, lambda u, v: (cx + u * up[1] + v * up[0], cy + u * up[0] - v * up[1]), flame)
            if p.kind in ("gun", "laser", "rail", "plasma"):
                aim = up / z
                if craft.aim is not None:
                    aim = self.turned(craft.aim - centre)
                aim = aim / max(math.hypot(*aim), 1e-6) * 0.55 * z
                pygame.draw.line(surf, INK, (cx, cy), (cx + aim[0], cy - aim[1]), max(2, int(z * 0.14)))
            if p.damage > 0.05:
                pygame.draw.circle(surf, (255, 90, 50), (cx, cy), max(1, 0.4 * z * min(1, p.damage)), max(1, int(z * 0.08)))
            if p.kind == "command" and craft is not self.world.player:
                pygame.draw.circle(surf, BAD, (cx, cy), 0.75 * z, max(1, int(z * 0.1)))
        if self.world.boss and craft.command is self.world.boss.core:
            self.draw_scanner(surf, craft)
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

    def help_lines(self):
        craft = self.world.player
        kinds = {p.kind for p in craft.parts} if craft else set()
        return [(k, what) for k, what in HELP if (craft and craft.angel if k == "Archangel" else HELP_FOR.get(k) in kinds | {None})]

    def draw_mission(self, surf, run):
        """The current goal at top right, an arrow towards it, and the mothership's hull."""
        w, h = self.size
        text(surf, run.mission.name, (w - 16, 88), WARN, 22, "topright")
        craft = self.world.player
        level = missions.chapter(run.mission)
        title = f"{level.name} complete" if level and missions.follows(run.mission) is None else "Mission complete"
        big = lambda line: (text(surf, title, (w / 2, h * 0.27), (110, 225, 140), 56, "center"), text(surf, line, (w / 2, h * 0.27 + 38), INK, 24, "center"))
        if run.done:
            goes_on = self.comes_next(run) is not None
            line = "Your progress is saved. Press Space to go to the hangar"
            if goes_on and craft and run.mission.flows:
                line = f"Next: {self.start.name}. Press Space to go to the hangar first"
            big(line)
            if run.landing:
                text(surf, run.landing, (w / 2, h * 0.27 + 66), INK, 24, "center")
            if self.gains:
                text(surf, career.news(self.gains, 4), (w / 2, h * 0.27 + 96), WARN, 28, "center")
            return
        text(surf, run.goal.text(self.world), (w - 16, 110), INK, 20, "topright")
        beast = self.world.queen or self.world.kraken
        if beast or self.world.boss:
            left = beast.share if beast else self.world.boss.hull(self.world)
            pygame.draw.rect(surf, (40, 46, 62), (w - 236, 134, 220, 10))
            pygame.draw.rect(surf, BAD, (w - 236, 134, math.ceil(220 * left), 10))      # empty only when it is dead
        if self.world.boss and self.world.boss.shielded is not None:
            text(surf, "Force field up" if self.world.boss.shielded else "Force field down", (w - 16, 150), DIM, 18, "topright")
        peril = self.world.peril
        if peril and peril.threats and craft:
            hits = peril.threats[0].hits
            if hits is not None and (hits > comet.COMING - ALERT or hits < LAST_CALL):
                intro.warning(surf, self.world.time, "COMET INCOMING", f"It hits Home in {int(hits) // 60}:{int(hits) % 60:02d}")
        place = run.goal.target(self.world) if run.goal.target and craft else None
        if place is not None:
            self.point_to(surf, place, WARN)

    def point_to(self, surf, place, color):
        """An arrow towards something that is off the screen, with its distance."""
        (x, y), (w, h), craft = self.px(place), self.size, self.world.player
        if 0 < x < w and 0 < y < h:
            return
        rel = place - craft.pos
        dist = math.hypot(*rel)
        ux, uy = self.turned(rel) * (1, -1) / dist
        cx, cy = w / 2 + ux * h * 0.36, h / 2 + uy * h * 0.36
        pygame.draw.polygon(surf, color, [(cx + ux * 16, cy + uy * 16), (cx - uy * 8, cy + ux * 8), (cx + uy * 8, cy - ux * 8)])
        text(surf, f"{dist:,.0f}", (cx - ux * 22, cy - uy * 22), color, 18, "center")

    def draw_flight_keys(self, surf):
        """The maneuver keys along the bottom, lit while they are on, and the keys that push and turn."""
        keys, w, h = self.controls.keys, *self.size
        chips = [(name, f"{keys[name].upper()}  {'Balance' if name == 'steady' else 'Fly to' if name == 'follow' else name.capitalize()}")
                 for name in controls.MANEUVERS if self.world.player and aboard(self.world.player, name)]
        x = w / 2 - 56 * len(chips)
        for name, label in chips:
            on = self.controls.steady if name == "steady" else self.computer.mode == name
            box = pygame.Rect(x + 3, h - 38, 106, 26)
            pygame.draw.rect(surf, (45, 75, 120) if on else (22, 26, 38), box, border_radius=5)
            pygame.draw.rect(surf, ACCENT if on else (52, 60, 82), box, 1, border_radius=5)
            text(surf, label, box.center, INK if on else DIM, 18, "center")
            x += 112
        text(surf, "   ".join(f"{keys[name].upper()} {name}" for name in controls.PUSH_AND_TURN),
             (w / 2, h - 46), DIM, 18, "midbottom")

    def view_button(self):
        w, h = pygame.display.get_surface().get_size()
        return pygame.Rect(w - 146, h - 40, 130, 28)

    def landmarks(self):
        """The planets and black holes, nearest first, with how far away each one is. Leaves out the stand-ins of maps without any."""
        gaps = [(b, math.hypot(*(b.pos - self.cam)) - b.radius) for b in self.world.bodies if b.name not in ("Faraway", "Nothing")]
        return sorted(gaps, key=lambda pair: pair[1])

    def draw_compass(self, surf):
        """Which way each push key moves the ship or, when the view turns with the ship, a big arrow to where up was.
        Arrows on the rim point to the planets and black holes. The mouse on it shows their names."""
        button, r, turns = self.view_button(), 33, self.controls.ship_up and not self.map
        rim = r + 30
        x, y = button.centerx, button.top - rim - 10
        pygame.draw.circle(surf, (14, 18, 28), (x, y), rim)
        pygame.draw.circle(surf, (52, 60, 82), (x, y), rim, 1)
        places = self.landmarks()
        for body, gap in reversed(places):                       # the nearest one on top
            ux, uy = self.turned(body.pos - self.cam) * (1, -1) / max(math.hypot(*(body.pos - self.cam)), 1e-6)
            long, wide, tip = (15, 7, rim - 2) if body is places[0][0] else (11, 5, rim - 3)
            shape = [(x + ux * tip, y + uy * tip), (x + ux * (tip - long) - uy * wide, y + uy * (tip - long) + ux * wide),
                     (x + ux * (tip - long) + uy * wide, y + uy * (tip - long) - ux * wide)]
            pygame.draw.polygon(surf, (0, 0, 0) if body.hole else body.color, shape)
            pygame.draw.aalines(surf, HOLE_RIM if body.hole else INK, True, shape)
        if math.dist(pygame.mouse.get_pos(), (x, y)) < rim:
            for k, (body, gap) in enumerate(places):
                row = y - 10 * (len(places) - 1) + 20 * k
                box = text(surf, f"{body.name or 'Thrown at you'}  {max(0, gap):,.0f}", (x - rim - 12, row), INK, 20, "midright")
                pygame.draw.circle(surf, HOLE_RIM if body.hole else body.color, (box.left - 10, row), 5, 2 if body.hole else 0)
        hangar = self.world.base
        if hangar and hangar.body is None:                       # in space it is easy to lose
            way = hangar.pos - self.cam
            ux, uy = self.turned(way) * (1, -1) / max(math.hypot(*way), 1e-6)
            at = lambda u, v: (x + ux * (rim - 9 + u) - uy * v, y + uy * (rim - 9 + u) + ux * v)
            house = [at(8, 0), at(1, 8), at(1, 5), at(-7, 5), at(-7, -5), at(1, -5), at(1, -8)]
            pygame.draw.polygon(surf, GOOD, house)
            pygame.draw.aalines(surf, INK, True, house)
            text(surf, f"Hangar {math.hypot(*way):,.0f}", (x, y - rim - 12), GOOD, 20, "center")
        angle = self.turn if turns else self.heading + self.turn
        for k, name in enumerate(() if turns else ("forward", "left", "back", "right")):
            a = angle + math.pi / 2 * (k + 1)                    # W is ahead and A to its left
            ux, uy = math.cos(a), -math.sin(a)
            lit = name in {self.controls.action(key) for key in self.held}
            color = WARN if k == 0 or lit else INK
            pygame.draw.line(surf, color if lit else (52, 60, 82), (x + ux * 14, y + uy * 14), (x + ux * (r - 10), y + uy * (r - 10)), 2)
            text(surf, self.controls.keys[name].upper()[:3], (x + ux * r, y + uy * r), color, 24 if lit or k == 0 else 20, "center")
        c, s = math.cos(angle), math.sin(angle)
        shape = ((0, 38), (-17, 12), (-7, 12), (-7, -34), (7, -34), (7, 12), (17, 12)) if turns else ((0, 9), (-5, -6), (0, -3), (5, -6))      # or the ship
        pygame.draw.polygon(surf, WARN if turns else INK, [(x + u * c - v * s, y - u * s - v * c) for u, v in shape])
        on = self.controls.ship_up
        pygame.draw.rect(surf, (45, 75, 120) if on else (22, 26, 38), button, border_radius=5)
        pygame.draw.rect(surf, ACCENT if on or button.collidepoint(pygame.mouse.get_pos()) else (52, 60, 82), button, 1, border_radius=5)
        text(surf, f"{self.controls.keys['forward'].upper()[:5]} always up", button.center, INK if on else DIM, 18, "center")

    def draw_hud(self, surf):
        w, h = self.size
        craft = self.world.player
        text(surf, f"Score {self.world.score}", (w - 16, 14), INK, 26, "topright")
        text(surf, "F1 help", (w - 16, 42), DIM, 18, "topright")
        if craft and craft.walker:
            text(surf, "On foot", (16, 14), INK, 22)
            self.bar(surf, "Health", craft.health, 40, (120, 230, 150) if craft.health > 0.4 else BAD)
            text(surf, "Shells", (16, 60), DIM)
            text(surf, "reloading" if craft.reloading else "I " * craft.shells, (90, 60), WARN if craft.reloading else INK)
            keys = self.controls.keys
            text(surf, f"{keys['left'].upper()} and {keys['right'].upper()} walk   {keys['forward'].upper()} jump   Click to shoot",
                 (w / 2, h - 30), DIM, 20, "midbottom")
        elif craft:
            self.draw_flight_keys(surf)
            self.draw_compass(surf)
            b = self.world.nearest_body(craft.pos)
            rel = craft.pos - b.pos
            dist = np.hypot(*rel)
            low = craft.radius if not craft.landed else math.inf
            speed = f"Speed {np.hypot(*craft.vel):.0f}"
            if self.start == TEST:
                text(surf, "Test flight", (16, 14), INK, 22)
            else:
                text(surf, f"{b.name or 'Black hole'}: {max(0, self.world.altitude(craft.pos, b) - low):,.0f} above {'the horizon' if b.hole else 'ground'}", (16, 14), INK, 22)
                speed += f"   Climb {craft.vel @ rel / dist:+.0f}"
            text(surf, speed, (16, 36), INK, 20)
            if craft.droplet:
                text(surf, "The archangel. Hold the click to smite" if craft.angel else "The droplet. Click where it should fly", (16, 60), INK, 20)
            else:
                tanks = [p for p in craft.parts if p.kind == "tank"]
                fuel = sum(p.fuel for p in tanks) / max(1e-9, sum(p.type.fuel for p in tanks))
                self.bar(surf, "Fuel", fuel, 60, (245, 200, 80) if fuel > 0.2 else BAD)
                peak = craft.stress.max() if len(craft.stress) else 0
                self.bar(surf, "Stress", peak, 80, load_color(peak))
                stored = abs(craft.held_spin()) / craft.wheel_limit
                self.bar(surf, "Wheel", stored, 100, BAD if stored > 0.95 else (150, 170, 230))
                text(surf, f"Spin {math.degrees(craft.spin):+.0f}/s", (250, 98), DIM)
            y = 84 if craft.droplet else 120
            if craft.batteries:
                level = craft.charge() / sum(p.type.charge for p in craft.batteries)
                self.bar(surf, "Battery", level, y, (120, 230, 150) if level > 0.2 else BAD)
                y += 20
            if craft.magazines:
                rounds, most = craft.ammo(), sum(p.type.ammo for p in craft.magazines)
                self.bar(surf, "Ammo", rounds / most, y, (225, 205, 120) if rounds > 0.2 * most else BAD)
                text(surf, f"{rounds:.0f}", (250, y - 2), DIM)
                y += 20
            if any(p.type.missiles for p in craft.parts):
                text(surf, "Missiles", (16, y), DIM)
                text(surf, craft.missile_count(), (90, y), INK if craft.missile_count() else BAD)
                y += 20
            if any(p.kind == "rail" for p in craft.parts):
                text(surf, "Slugs", (16, y), DIM)
                text(surf, craft.slug_count(), (90, y), INK if craft.slug_count() else BAD)
                y += 20
            weapon_keys, chosen, x = self.weapon_groups(), self.chosen_weapons(), 90
            if weapon_keys:
                text(surf, "Weapons", (16, y), DIM)
            for k, kinds in weapon_keys.items():
                color = WARN if k == chosen else (100, 108, 125)
                box = text(surf, f"{k.upper()} {' + '.join(sorted(kinds))}", (x, y), color)
                if k == chosen:
                    pygame.draw.line(surf, WARN, (box.left, box.bottom), (box.right, box.bottom))
                x = box.right + 16
            y += 20 if weapon_keys else 0
            if self.world.at_base():
                text(surf, "At the hangar: refuelling, charging, restocking, repairing", (16, y), WARN)
                y += 20
            if self.at_hangar:
                text(surf, "Press Space to go into the hangar", (w / 2, h - 96), WARN, 24, "midbottom")
            if b.hole:
                text(surf, f"Horizon radius {b.radius:.1f}", (16, y + 2), INK)
                if dist < 3 * b.radius:
                    text(surf, "No stable orbit this close", (16, y + 22), BAD)
            groups = {}
            for p in craft.parts:
                for k in p.keys:
                    if not p.used and not p.weapon:      # weapons are listed at the top
                        groups.setdefault(k, set()).add(p.action + (" (on)" if p.kind == "field" and p.on else ""))
            y = h - 14 - 20 * len(groups)
            for k, kinds in sorted(groups.items()):
                text(surf, k.upper(), (16, y), WARN if k in self.held else INK)
                text(surf, ", ".join(sorted(kinds)), (76, y), DIM)
                y += 20
        elif not self.world.doom and not self.can_go_home:
            text(surf, "They got you" if self.world.raid else "Ship lost", (w / 2, h / 2 - 60), BAD, 56, "center")
            text(surf, "Space to go back to your last hangar visit, F5 to start again", (w / 2, h / 2 - 20), INK, 26, "center")
        self.choices.clear()
        if self.paused:
            items, cost = self.pause_menu()
            high = 110 + 48 * len(items)
            shade = pygame.Surface((420, high), pygame.SRCALPHA)
            shade.fill((14, 17, 27, 235))
            x, y = w / 2 - 210, (h - high) / 2
            surf.blit(shade, (x, y))
            text(surf, "Paused", (w / 2, y + 34), INK, 34, "center")
            for k, (label, action) in enumerate(items):
                self.choices.add(surf, (x + 40, y + 62 + 48 * k, 340, 40), label, action, k == 0)
            text(surf, cost, (w / 2, y + high - 24), DIM, 18, "center")
        elif self.world.doom:
            shade = pygame.Surface((560, 130), pygame.SRCALPHA)
            shade.fill((0, 0, 0, 170))
            surf.blit(shade, (w / 2 - 280, h / 2 - 170))
            text(surf, f"{self.world.doom.planet.name} is lost", (w / 2, h / 2 - 130), BAD, 64, "center")
            text(surf, "F5 to try again, Space to go back to your last hangar visit", (w / 2, h / 2 - 82), INK, 26, "center")
        elif self.world.mission:
            self.draw_mission(surf, self.world.mission)
        for i, (m, _) in enumerate(self.messages):
            text(surf, m, (w / 2, 20 + 24 * i), WARN, 24, "midtop")
        if self.map:
            text(surf, "MAP   drag to look around, wheel to zoom, Tab to close", (w / 2, h - 68), DIM, 20, "midbottom")
        if self.help:
            rows = [(key.upper(), controls.ACTIONS[name][0]) for name, key in self.controls.keys.items()]
            rows = [(" ".join(k for k, _ in rows[:6]), "forward, back, slide left, slide right, turn left, turn right"),
                    ("Arrows", "forward, back and turn")] + rows[6:] + self.help_lines()
            box = pygame.Rect(0, 0, 640, 60 + 28 * len(rows))
            box.center = w // 2, h // 2
            pygame.draw.rect(surf, (22, 26, 38), box, border_radius=8)
            text(surf, "Paused", (box.x + 24, box.y + 16), INK, 28)
            for i, (k, what) in enumerate(rows):
                text(surf, k, (box.x + 24, box.y + 50 + 28 * i), WARN)
                text(surf, what, (box.x + 180, box.y + 50 + 28 * i), INK)
