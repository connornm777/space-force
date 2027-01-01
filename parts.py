"""Part catalogue, ship designs (lists of parts on a grid), and part drawing.

Every part fills one grid cell. x is right, y is up, and `rot` says which way
the part points: 0 up, 1 right, 2 down, 3 left. Touching parts are welded.
"""
import copy
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import pygame

import archangel

DIRS = [(0, 1), (1, 0), (0, -1), (-1, 0)]
EXHAUST_SPEED = 3200.0         # thrust = exhaust speed * fuel burned per second

ION_POWER = 4.0                # battery charge an ion thruster uses per second

ROOT = Path(__file__).parent
DESIGN_DIR = ROOT / "designs"  # designs that ship with the game
ENEMY_DIR = DESIGN_DIR / "enemies"
SAVE_DIR = ROOT / "saves"      # the player's own designs

ENGINES = ("thruster", "side", "ion")      # the flight computer can run these
OLD_ENGINE_KEYS = set("wasdqe")   # engines used to need keys like these; now they fly the whole ship

# Usual keys are all under the left hand, as the right one is on the mouse. Designs saved before
# that get the new keys, unless the ship already uses them for something else.
LAYOUT = 8                         # saved with every part; the oldest designs have none
OLD_KEYS = {"laser": "l", "missile": "m", "ion": "i"}         # before layout 2
LEFT_KEYS = "5bgy"
NOW_FLIGHT_KEYS = "xcz"            # parts could use these before layout 3
NOW_NUMBERS = {"gun": "f", "laser": "t", "missile": "v"}      # weapon keys before layout 4, now 1, 2 and 3

# What parts that no longer exist turn into when an old design is opened.
REPLACED = {"turret": "gun", "bomb": "strut", "rcs": "side", "warp": "strut", "drive": "strut", "wormhole": "strut", "booster": "thruster"}

# How the hangar sorts the parts.
SECTIONS = {"Engines": ("thruster", "side", "ion", "wheel", "warpdrive"), "Fuel and power": ("tank", "battery", "solar"),
            "Structure": ("strut", "armor", "shock", "ram", "separator"), "Flight computers": ("balance", "hover", "trajectory"), "Control and defence": ("gyro", "field"),
            "Weapons": ("gun", "laser", "missile", "rail", "harpoon", "tractor", "plasma"), "Weapon storage": ("ammo", "rack", "slugs")}
WEAPONS = {"gun": "guns", "laser": "lasers", "missile": "missiles", "rail": "rail guns", "harpoon": "harpoon", "tractor": "tractor beam",
           "plasma": "plasma"}    # fired with the mouse


def left_hand_keys(rows):
    """The new key for each kind of weapon in an old design, avoiding keys it already uses."""
    used, moved = {k for row in rows for k in row["keys"]}, {}
    for kind in {row["kind"]: 0 for row in rows if row["kind"] in ("laser", "missile")}:
        usual = PART_TYPES[kind].key
        moved[kind] = next((k for k in usual + LEFT_KEYS if k not in used), usual)
        used.add(moved[kind])
    return moved


def number_weapons(ship):
    """Weapons go to the number keys, and whatever else was there or on the new flight keys moves away."""
    for number in "123":
        move_keys([p for p in ship if p.type.key != number], number, ship)
    for p in ship:
        if p.kind in NOW_NUMBERS:
            p.keys = [p.type.key if k == NOW_NUMBERS[p.kind] else k for k in p.keys]
    move_keys(ship, "fv")


def move_keys(some, taken, ship=None):
    """Move some parts of a ship off keys that now do something else. Parts that shared a key still do."""
    used = {k for p in ship or some for k in p.keys}
    for old in taken:
        if any(old in p.keys for p in some):
            new = next((k for k in "b" + LEFT_KEYS if k not in used), "b")
            used.add(new)
            for p in some:
                p.keys = [new if k == old else k for k in p.keys]


@dataclass(frozen=True)
class PartType:
    name: str
    blurb: str
    color: tuple
    mass: float            # without fuel
    fuel: float = 0.0
    thrust: float = 0.0
    charge: float = 0.0    # battery capacity
    ammo: int = 0          # gun rounds it holds
    missiles: int = 0
    slugs: int = 0         # rail gun projectiles
    needs_power: bool = False
    solar: float = 0.0     # battery charge it makes per second
    torque: float = 0.0    # how hard its wheel can turn the ship
    spin_room: float = 0.0 # angular momentum the wheel can hold
    exhaust: float = EXHAUST_SPEED   # higher means less fuel for the same push
    strength: float = 1.0  # how strong its welds are
    crush: float = 1500.0  # direct hit force that destroys it
    cushion: float = 0.0   # force it soaks up before any reaches the ship; stacked ones add up
    jolt: float = 1.0      # share of a knock that it passes on, to itself and the welds behind it
    key: str = ""          # key given to a newly placed part


PART_TYPES = {
    "command": PartType("Command module", "The pilot. Lose it and you lose. Its small reaction wheel turns the ship, and it warns of collisions.",
                        (225, 228, 235), 2.0, crush=2500, torque=90.0, spin_room=150.0),
    "thruster": PartType("Main thruster", "The strong one: lifts off, lands and makes the big burns. "
                         "Blocked while a part sits right behind its nozzle.",
                         (130, 140, 155), 1.5, thrust=260),
    "side": PartType("Side thruster", "The nimble one: turns, slides and brakes. Sips fuel, a quarter of what a main thruster "
                     "needs for the same push. Turns best far from the middle.",
                     (110, 190, 160), 0.3, thrust=30, exhaust=4 * EXHAUST_SPEED),
    "ion": PartType("Ion thruster", "The patient one: a gentle push on battery power, no fuel at all. One solar panel "
                    "keeps one running. The flight computer uses it first, but saves a quarter of the "
                    "battery for weapons and force fields.",
                    (100, 120, 190), 0.6, thrust=45, needs_power=True),
    "wheel": PartType("Wheel", "Drives on the ground with the slide keys, and brakes with the back key. Has a motor and a small shock absorber "
                      "of its own, and needs no fuel or battery. Put two or more in a row under the ship.",
                      (92, 96, 108), 0.8, strength=2.5, crush=2500, cushion=1400.0),
    "tank": PartType("Fuel tank", "Feeds every thruster it is welded to, but not across a separator.",
                     (190, 150, 90), 0.5, fuel=4.0),
    "battery": PartType("Battery", "Powers lasers, ion thrusters and force fields. Solar panels and landing refill it.",
                        (70, 150, 95), 0.8, charge=200),
    "solar": PartType("Solar panel", "Slowly charges the batteries, enough to keep one ion thruster running. Light, but breaks easily.",
                      (60, 90, 170), 0.3, crush=700, solar=4.0),
    "gyro": PartType("Gyroscope", "A heavy wheel that takes up the ship's spin, so the ship turns harder and stays steady "
                     "without burning fuel. Works from anywhere on the ship. When it is full, thrusters have to help.",
                     (150, 130, 200), 1.8, strength=1.5, torque=180.0, spin_room=900.0),
    "balance": PartType("Balance flight computer", "Stops any spin and holds the heading whenever you are not turning. Its flight key switches it "
                        "off and on. Without one, the ship keeps spinning until you turn it back.",
                        (90, 170, 130), 0.3),
    "hover": PartType("Hover flight computer", "Its flight key stops the ship and holds it still in the air. Then forward climbs and back lands softly.",
                      (90, 140, 200), 0.3),
    "trajectory": PartType("Trajectory flight computer", "Put the mouse on a ship, rock or planet and press its flight key. The ship flies there and then "
                           "stays beside it at its speed.",
                           (200, 130, 90), 0.3),
    "separator": PartType("Stage separator", "Cuts the weld on its yellow side and pushes the two halves apart.",
                          (70, 74, 84), 0.3, strength=0.6, key="space"),
    "strut": PartType("Strut", "Light and very strong. Shots and asteroids pass over it, and so do your own shots. Use it to brace the ship and to carry weapons clear of it.",
                      (120, 125, 135), 0.3, strength=2.5, crush=2500),
    "armor": PartType("Armor", "Heavy plate that survives hard knocks.",
                      (95, 105, 100), 3.0, strength=1.5, crush=7000),
    "ram": PartType("Battering ram", "Fly it into things. Its shock absorbers take most of the knock, so what you hit breaks and your "
                    "ship does not. Works as armor too. Put it at the very front, and hit hard.",
                    (190, 120, 60), 4.0, strength=3.0, crush=9000, jolt=0.1),
    "shock": PartType("Shock absorber", "Soaks up hard landings and crashes before they strain the ship. It has to be the part that gets hit. "
                      "Two in a row soak up twice as much. Put some under the ship as landing gear.",
                      (200, 170, 70), 0.6, strength=2.5, crush=2000, cushion=1500.0),
    "gun": PartType("Gun", "Its key selects it, then click to fire at the mouse. Fast, with a small kick from every shot.",
                    (170, 110, 150), 0.9, ammo=150, key="1"),
    "missile": PartType("Missile launcher", "Its key selects it. Hold the click on a target until it "
                        "locks, then let go to launch one. Holds 2.",
                        (165, 160, 110), 1.0, missiles=2, key="3"),
    "rack": PartType("Missile store", "Holds 10 more missiles for the launchers on this ship. Land to restock.",
                     (140, 110, 90), 1.0, missiles=10),
    "ammo": PartType("Ammo store", "Holds 1000 rounds for every gun on the ship. Land to restock.",
                     (125, 115, 75), 0.8, ammo=1000),
    "laser": PartType("Laser", "Its key selects it, then hold the click to burn what the mouse is on. Big asteroids take longer to split.",
                      (185, 70, 80), 0.7, needs_power=True, key="2"),
    "rail": PartType("Rail gun", "Its key selects it. Hold the click to arm it, let go to fire. A heavy slug that wrecks what it meets, "
                     "with a huge kick. Holds 2 slugs. Fired early, the slug is slow and can stay in orbit.",
                     (95, 125, 165), 2.5, slugs=2, strength=2.5, crush=3000, key="4"),
    "slugs": PartType("Slug store", "Holds 10 more slugs for the rail guns on this ship. Land to restock.",
                      (90, 110, 140), 0.8, slugs=10),
    "harpoon": PartType("Harpoon", "Its key selects it. Click to shoot a hook at an asteroid, a ship or a planet, hold the click to wind in "
                        "the chain, right click to let go. Swing the catch around and fling it.",
                        (150, 150, 120), 1.2, strength=2.5, crush=3000, key="5"),
    "tractor": PartType("Tractor beam", "Its key selects it. Hold the click on an asteroid, ship or wreck to pull it in. It then stays held. "
                        "Click elsewhere to throw it there, right click to let go. Runs on the battery.",
                        (80, 150, 200), 1.0, strength=1.5, needs_power=True, key="6"),
    "plasma": PartType("Plasma cannon", "Its key selects it, then click to fire at the mouse. A slow, wide bolt that goes right through ships and "
                       "burns every part on its way. Runs on the battery.",
                       (190, 90, 210), 1.4, strength=1.5, needs_power=True, key="6"),
    "field": PartType("Force field", "Switch on and off. A soft shell around the ship that turns away most shots. Ones aimed straight at you "
                      "get through, but slowed down. Softens explosions too. Lasers pass through.",
                      (70, 170, 180), 1.0, needs_power=True, key="g"),
    "warpdrive": PartType("Warp drive", "Its key warms it up, then wraps the ship in a bubble for 40 seconds. Click where to go. Fastest in deep space. Sharp turns snap welds. Uses most of a "
                          "full battery. Touching anything destroys the ship. The key again calls it off.",
                          (70, 170, 215), 1.5, needs_power=True, key="t"),
}


@dataclass(eq=False)
class Part:
    kind: str
    x: int
    y: int
    rot: int = 0
    keys: list = field(default_factory=list)
    chosen: bool = False   # a weapon whose keys the pilot picked; the others are numbered, see Design.number
    toggle: bool = False   # press on / press off, instead of hold
    # flight state
    fuel: float = -1.0
    charge: float = -1.0
    ammo: float = -1.0
    missiles: float = -1.0
    slugs: float = -1.0
    damage: float = 0.0    # destroyed at 1
    tough: float = 1.0     # divides the damage it takes
    sturdy: float = 1.0    # how much more load than usual the welds of its ship hold
    wheel: float = 0.0     # angular momentum stored in the command module's reaction wheel or a gyroscope
    on: bool = False
    firing: float = 0.0    # throttle of an engine that is burning
    used: bool = False
    cooldown: float = 0.0
    armed: float = 0.0     # how far a rail gun is charged, up to 1
    recoil: tuple = None   # (force, seconds left) after a rail gun was fired
    warned: bool = False   # the pilot was told that there are no slugs
    squash: float = 0.0    # how far a shock absorber is pressed in, up to 1
    droplet: bool = False  # a hidden ship, see droplet.py
    angel: bool = False    # the other one, which flies like it, see archangel.py
    saucer: object = None  # the pilot of a flying saucer, on its command module, see saucers.py
    turned: float = 0.0    # how far a wheel has rolled, in radians
    footing: bool = False  # bolted to the ground, see fort.py

    def __post_init__(self):
        if self.fuel < 0:
            self.fuel = self.type.fuel
        if self.charge < 0:
            self.charge = self.type.charge
        if self.ammo < 0:
            self.ammo = self.type.ammo
        if self.missiles < 0:
            self.missiles = self.type.missiles
        if self.slugs < 0:
            self.slugs = self.type.slugs

    @property
    def type(self):
        return PART_TYPES[self.kind]

    @property
    def usable(self):
        """Whether a key does anything for this part."""
        return bool(self.type.key or self.type.thrust)

    @property
    def automatic(self):
        """An engine without a key of its own is run by the flight computer."""
        return self.kind in ENGINES and not self.keys

    @property
    def runs_on(self):
        return {"ion": "battery", "laser": "battery", "field": "battery", "plasma": "battery", "tractor": "battery", "warpdrive": "battery", "gun": "ammo",
                "missile": "missiles", "rail": "slugs"}.get(self.kind) or ("fuel from tanks it is joined to" if self.type.thrust else "")

    @property
    def weapon(self):
        """Whether it is fired with the mouse. Its keys then select it."""
        return self.kind in WEAPONS

    @property
    def action(self):
        return self.type.name.lower()

    @property
    def facing(self):
        return DIRS[self.rot]


class Design:
    """An editable ship: one command module at (0, 0) and parts around it."""

    def __init__(self, name="new ship", parts=None):
        self.name = name
        self.parts = {(p.x, p.y): p for p in (parts or [])}
        command = self.parts.get((0, 0))
        if command is None or command.kind != "command":
            command = self.parts[0, 0] = Part("command", 0, 0)
        command.keys, command.droplet, command.angel = [], self.droplet, self.angel
        self.number()

    def number(self):
        """Give each kind of weapon the lowest number that is free, in the order of the parts list."""
        weapons = [p for p in self.parts.values() if p.weapon and not p.chosen]
        taken = {k for p in self.parts.values() if not p.weapon or p.chosen for k in p.keys}
        free = (str(n) for n in range(1, 10) if str(n) not in taken)
        for kind in WEAPONS:
            some = [p for p in weapons if p.kind == kind]
            key = next(free, PART_TYPES[kind].key) if some else None
            for p in some:
                p.keys = [key]

    def place(self, kind, x, y, rot=0):
        if (x, y) in self.parts:
            return None
        key = PART_TYPES[kind].key
        part = Part(kind, x, y, rot, [key] if key else [])
        self.parts[x, y] = part
        self.number()
        return part

    def remove(self, x, y):
        if (x, y) != (0, 0):
            self.parts.pop((x, y), None)
            self.number()

    def connected(self):
        """Parts that are actually attached to the command module."""
        seen, todo = {(0, 0)}, [(0, 0)]
        while todo:
            x, y = todo.pop()
            for dx, dy in DIRS:
                c = (x + dx, y + dy)
                if c in self.parts and c not in seen:
                    seen.add(c)
                    todo.append(c)
        return [p for c, p in self.parts.items() if c in seen]

    @property
    def droplet(self):
        """Whether it is a hidden ship, which nothing can harm."""
        return self.name.strip().lower() == "droplet" or self.angel

    @property
    def angel(self):
        return self.name.strip().lower() == archangel.NAME

    def flight_parts(self):
        if self.droplet:
            return [Part("command", 0, 0, droplet=True, angel=self.angel)]
        return copy.deepcopy(self.connected())

    def key_groups(self):
        groups = {}
        for p in self.parts.values():
            for k in p.keys:
                groups.setdefault(k, []).append(p)
        return dict(sorted(groups.items()))

    def rows(self):
        """The parts as plain data, for saving."""
        return [{"kind": p.kind, "x": p.x, "y": p.y, "rot": p.rot, "keys": p.keys, "toggle": p.toggle,
                 "layout": LAYOUT} | ({"manual": bool(p.keys)} if p.kind in ENGINES else {})
                | ({"chosen": True} if p.chosen else {}) for p in self.parts.values()]

    def save(self):
        SAVE_DIR.mkdir(exist_ok=True)
        rows = self.rows()
        text = "[\n" + ",\n".join("  " + json.dumps(r) for r in rows) + "\n]\n"
        (SAVE_DIR / f"{self.name}.json").write_text(text)

    @classmethod
    def load(cls, name, folder=None):
        path = (folder or SAVE_DIR) / f"{name}.json"
        if not path.exists():
            path = DESIGN_DIR / f"{name}.json"
        return cls.read(name, json.loads(path.read_text()))

    @classmethod
    def read(cls, name, rows):
        """A design from its saved rows, which may come from an older version of the game."""
        parts, rows = [], [dict(row) for row in rows]
        moved, before = left_hand_keys(rows), min((row.get("layout", 1) for row in rows), default=LAYOUT)
        for row in rows:
            if row["kind"] in REPLACED:
                row["kind"] = REPLACED[row["kind"]]
                row["keys"] = row["keys"] if PART_TYPES[row["kind"]].key or row["kind"] in ENGINES else []
            if "manual" not in row and row["kind"] in ENGINES:       # from before the flight computer
                row["keys"] = [k for k in row["keys"] if k not in OLD_ENGINE_KEYS]
            if row.get("layout", 1) < 2 and OLD_KEYS.get(row["kind"]) in row["keys"]:
                old = OLD_KEYS[row["kind"]]
                row["keys"] = [moved.get(row["kind"], k) if k == old else k for k in row["keys"]
                               if k != old or row["kind"] != "ion"]           # ion thrusters go automatic
            row.pop("manual", None)
            row.pop("layout", None)
            parts.append(Part(**row))
        if before < 3:
            move_keys(parts, NOW_FLIGHT_KEYS)
        if before < 4:
            number_weapons(parts)
        if before < 5:
            move_keys([p for p in parts if p.kind != "rail"], "4")
        if before < 6:                              # R now switches the radar
            move_keys([p for p in parts if p.usable], "r")
        if before < 7 and not any("space" in p.keys for p in parts):      # separators went from B to Space
            for p in parts:
                if p.kind == "separator":
                    p.keys = ["space" if k == "b" else k for k in p.keys]
        if before < 8:                              # weapons each had a fixed number
            for p in parts:
                p.chosen = p.weapon and p.keys not in ([], [p.type.key])
        return cls(name, parts)

    @staticmethod
    def saved():
        """Names of the ships the player saved, including changed versions of the starter ships."""
        return {f.stem for f in SAVE_DIR.glob("*.json")}

    @staticmethod
    def starter(name):
        return (DESIGN_DIR / f"{name}.json").exists()

    @staticmethod
    def delete(name):
        """Remove a saved ship. Starter ships stay: only the player's version of one goes."""
        (SAVE_DIR / f"{name}.json").unlink(missing_ok=True)

    @staticmethod
    def names():
        return sorted({f.stem for d in (DESIGN_DIR, SAVE_DIR) if d.exists() for f in d.glob("*.json")})


# ---------------------------------------------------------------- drawing

def _shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def draw_part(surf, part, to_screen, flame=0.0):
    """Draw a part. `to_screen(u, v)` maps cell coordinates (-0.5..0.5, with
    the part pointing towards +v) to pixels."""
    def poly(color, *pts):
        pygame.draw.polygon(surf, color, [to_screen(*p) for p in pts])

    def box(color, x0, y0, x1, y1):
        poly(color, (x0, y0), (x1, y0), (x1, y1), (x0, y1))

    c = part.type.color
    if part.tough > 1:             # the mothership's plating: dark, with a red cast
        c = tuple(int(0.4 * v + 0.6 * red) for v, red in zip(c, (120, 14, 24)))
    dark, light = _shade(c, 0.6), _shade(c, 1.25)
    k = part.kind
    if flame > 0 and not part.droplet:
        w = 0.17 if k in ("side", "ion") else 0.32
        outer, inner = ((70, 120, 255), (190, 225, 255)) if k == "ion" else ((255, 150, 40), (255, 240, 170))
        poly(outer, (-w, -0.48), (w, -0.48), (0, -0.5 - flame))
        poly(inner, (-w / 2, -0.48), (w / 2, -0.48), (0, -0.5 - flame * 0.55))
    if part.angel:                 # only in the hangar, where it has to fit on the grid
        (x, y), (x1, y1) = to_screen(0, 0), to_screen(0, 1)
        archangel.draw(surf, x, y, 7 * math.hypot(x1 - x, y1 - y), 0.0, pygame.time.get_ticks() / 1000, pygame.mouse.get_pos(), flame)
    elif part.droplet:
        turns = [n * math.pi / 16 for n in range(17)]      # a pointed tail and a round nose
        points = [(-0.85 * math.sin(a) * math.sin(a / 2) ** 1.6, 0.1 - 1.4 * math.cos(a)) for a in turns]
        def drop(color, size, dx=0.0, dy=0.0):
            poly(color, *[(size * s * x + dx, size * y + dy) for s, side in ((1, points), (-1, points[::-1])) for x, y in side])
        if flame > 0:
            for size in (0.5, 0.35):               # the ring of light behind it
                poly((90, 170, 255) if size == 0.5 else (4, 5, 12), *[(size * math.cos(a), -1.3 + 0.4 * size * math.sin(a)) for a in (n * math.pi / 8 for n in range(16))])
        for n in range(6):                         # polished like a mirror
            drop((120 + 26 * n, 130 + 24 * n, 145 + 21 * n), 1 - 0.15 * n, -0.03 * n, -0.05 * n)
    elif k == "command":
        poly(c, (-0.5, -0.5), (0.5, -0.5), (0.42, 0.1), (0.16, 0.5), (-0.16, 0.5), (-0.42, 0.1))
        poly((60, 150, 220), (-0.22, 0.0), (0.22, 0.0), (0.1, 0.33), (-0.1, 0.33))
        box((200, 60, 60), -0.48, -0.4, 0.48, -0.27)
    elif k == "wheel":
        middle, rim = to_screen(0, 0), math.dist(to_screen(0, 0), to_screen(0.65, 0))
        box(dark, -0.12, 0.0, 0.12, 0.5)
        pygame.draw.circle(surf, (38, 40, 47), middle, rim)
        pygame.draw.circle(surf, c, middle, rim * 0.62)
        for n in range(5):
            a = part.turned + n * 2 * math.pi / 5
            pygame.draw.line(surf, dark, middle, to_screen(0.38 * math.cos(a), 0.38 * math.sin(a)), max(1, int(rim * 0.2)))
        pygame.draw.circle(surf, light, middle, max(1, rim * 0.16))
    elif k == "tank":
        box(c, -0.48, -0.5, 0.48, 0.5)
        box(dark, -0.3, -0.4, 0.3, 0.4)
        level = -0.4 + 0.8 * part.fuel / part.type.fuel
        box((245, 200, 80), -0.3, -0.4, 0.3, level)
    elif k == "thruster":
        box(dark, -0.45, 0.1, 0.45, 0.5)
        poly(c, (-0.2, 0.1), (0.2, 0.1), (0.42, -0.5), (-0.42, -0.5))
        box(light, -0.3, -0.12, 0.3, -0.02)
    elif k == "side":
        box(dark, -0.45, 0.25, 0.45, 0.5)
        for x in (-0.24, 0.24):
            poly(c, (x - 0.08, 0.25), (x + 0.08, 0.25), (x + 0.18, -0.3), (x - 0.18, -0.3))
    elif k == "solar":
        box(_shade(c, 0.5), -0.48, -0.42, 0.48, 0.42)
        for x in (-0.44, -0.14, 0.16):
            for y in (-0.37, 0.03):
                box(c, x, y, x + 0.26, y + 0.34)
                poly(light, (x, y + 0.34), (x + 0.12, y + 0.34), (x, y + 0.16))
    elif k == "gyro":
        ring = [(math.cos(a * math.pi / 8), math.sin(a * math.pi / 8)) for a in range(16)]
        box(dark, -0.45, -0.45, 0.45, 0.45)
        poly(light, *[(0.42 * x, 0.42 * y) for x, y in ring])
        poly(dark, *[(0.3 * x, 0.3 * y) for x, y in ring])
        poly(c, (-0.3, -0.06), (0.3, -0.06), (0.3, 0.06), (-0.3, 0.06))
        poly(c, (-0.06, -0.3), (0.06, -0.3), (0.06, 0.3), (-0.06, 0.3))
    elif k in ("balance", "hover", "trajectory"):        # a chip with pins and a picture of what it does
        for n in (-0.3, -0.1, 0.1, 0.3):
            box(light, n - 0.04, -0.48, n + 0.04, 0.48)
            box(light, -0.48, n - 0.04, 0.48, n + 0.04)
        box(dark, -0.4, -0.4, 0.4, 0.4)
        box((18, 24, 32), -0.32, -0.32, 0.32, 0.32)
        if k == "balance":
            box(light, -0.26, -0.03, 0.26, 0.03)
            poly(light, (-0.12, -0.24), (0.12, -0.24), (0, -0.05))
            box(light, -0.05, 0.1, 0.05, 0.2)
        elif k == "hover":
            box(light, -0.24, -0.25, 0.24, -0.18)
            poly(light, (-0.2, -0.02), (0, 0.22), (0.2, -0.02), (0.2, -0.12), (0, 0.1), (-0.2, -0.12))
        else:
            for u, v in ((-0.24, -0.24), (-0.17, -0.05), (-0.04, 0.09), (0.1, 0.16)):
                box(light, u - 0.035, v - 0.035, u + 0.035, v + 0.035)
            poly(light, (0.13, 0.28), (0.28, 0.17), (0.13, 0.06))
    elif k == "harpoon":
        box(dark, -0.4, -0.5, 0.4, 0.0)
        box(c, -0.28, -0.4, 0.28, 0.08)
        box(light, -0.05, 0.0, 0.05, 0.4)
        poly(light, (-0.2, 0.2), (0, 0.5), (0.2, 0.2), (0.0, 0.32))
    elif k == "tractor":
        box(dark, -0.45, -0.5, 0.45, -0.15)
        poly(c, (-0.22, -0.15), (-0.42, 0.42), (-0.2, 0.42), (0.0, 0.0), (0.2, 0.42), (0.42, 0.42), (0.22, -0.15))
        pygame.draw.circle(surf, (190, 235, 255), to_screen(0, 0.15), max(1, math.dist(to_screen(0, 0), to_screen(0.13, 0))))
    elif k == "separator":
        box(c, -0.5, -0.5, 0.5, 0.5)
        box((120, 100, 40) if part.used else (245, 205, 50), -0.5, 0.25, 0.5, 0.5)
        poly(light, (-0.2, -0.25), (0.2, -0.25), (0, 0.12))
    elif k == "strut":
        for a, b in (((-0.45, -0.45), (0.45, 0.45)), ((-0.45, 0.45), (0.45, -0.45))):
            pygame.draw.line(surf, c, to_screen(*a), to_screen(*b), 2)
        pygame.draw.polygon(surf, light, [to_screen(*p) for p in
                            ((-0.45, -0.45), (0.45, -0.45), (0.45, 0.45), (-0.45, 0.45))], 2)
    elif k == "ram":
        box(dark, -0.5, -0.5, 0.5, -0.1)
        for x in (-0.3, 0.0, 0.3):                 # springs
            box(light, x - 0.05, -0.5, x + 0.05, -0.1)
        poly(c, (-0.5, -0.1), (0.5, -0.1), (0.5, 0.1), (0, 0.5), (-0.5, 0.1))
        poly(light, (-0.5, 0.0), (0, 0.4), (0.5, 0.0), (0.5, 0.1), (0, 0.5), (-0.5, 0.1))
    elif k == "shock":
        foot = -0.5 + 0.42 * part.squash           # its foot points down, and moves up as it is pressed in
        box(dark, -0.45, 0.32, 0.45, 0.5)
        turns = [(0.26 * (-1) ** n, 0.32 + (foot + 0.14 - 0.32) * n / 6) for n in range(7)]
        width = max(2, int(math.dist(to_screen(0, 0), to_screen(0.09, 0))))
        pygame.draw.lines(surf, c, False, [to_screen(*p) for p in turns], width)
        box(light, -0.45, foot, 0.45, foot + 0.14)
    elif k == "armor":
        box(c, -0.5, -0.5, 0.5, 0.5)
        box(dark, -0.36, -0.36, 0.36, 0.36)
        box(light, -0.24, -0.24, 0.24, 0.24)
    elif k == "ion":
        box(dark, -0.35, 0.05, 0.35, 0.5)
        poly(c, (-0.3, 0.05), (0.3, 0.05), (0.3, -0.5), (-0.3, -0.5))
        for y in (-0.38, -0.2, -0.02):
            box((120, 190, 255), -0.3, y, 0.3, y + 0.07)
    elif k == "battery":
        box(c, -0.42, -0.5, 0.42, 0.42)
        box(light, -0.16, 0.42, 0.16, 0.5)
        box(dark, -0.28, -0.38, 0.28, 0.3)
        box((130, 240, 150), -0.28, -0.38, 0.28, -0.38 + 0.68 * part.charge / part.type.charge)
    elif k == "laser":
        box(dark, -0.45, -0.5, 0.45, -0.1)
        pygame.draw.circle(surf, c, to_screen(0, 0), max(2, math.dist(to_screen(0, 0), to_screen(0.32, 0))))
    elif k == "plasma":
        box(dark, -0.45, -0.5, 0.45, -0.1)
        size = math.dist(to_screen(0, 0), to_screen(0.4, 0))
        pygame.draw.circle(surf, c, to_screen(0, 0), max(2, size))
        pygame.draw.circle(surf, (255, 215, 255), to_screen(0, 0), max(1, size * 0.45))
    elif k == "warpdrive":
        box(dark, -0.5, -0.5, 0.5, 0.5)
        for y in (-0.38, -0.08, 0.22):              # arrowheads
            poly(c if y < 0.2 else (200, 240, 255), (-0.36, y - 0.08), (0, y + 0.2), (0.36, y - 0.08), (0.36, y + 0.04), (0, y + 0.32), (-0.36, y + 0.04))
    elif k == "field":
        box(dark, -0.45, -0.5, 0.45, 0.5)
        size = math.dist(to_screen(0, 0), to_screen(0.4, 0))
        pygame.draw.circle(surf, c, to_screen(0, 0), max(2, size))
        pygame.draw.circle(surf, dark, to_screen(0, 0), max(1, size * 0.6))
        pygame.draw.circle(surf, light, to_screen(0, 0), max(1, size * 0.3))
    elif k == "gun":
        box(dark, -0.45, -0.5, 0.45, -0.2)
        pygame.draw.circle(surf, c, to_screen(0, 0), max(2, math.dist(to_screen(0, 0), to_screen(0.36, 0))))
    elif k == "rail":
        box(dark, -0.4, -0.5, 0.4, 0.0)
        for x in (-0.24, 0.1):                # two rails, which light up as it is armed
            box(light, x, -0.45, x + 0.14, 0.75)
        if part.armed:
            box(tuple(int(a + (b - a) * part.armed) for a, b in zip(dark, (190, 235, 255))), -0.1, -0.4, 0.1, -0.4 + 1.1 * part.armed)
    elif k == "missile":
        box(dark, -0.4, -0.5, 0.4, 0.3)
        poly(light, (-0.15, -0.35), (0.15, -0.35), (0.15, 0.25), (0, 0.5), (-0.15, 0.25))
        poly((210, 80, 60), (-0.15, 0.2), (0.15, 0.2), (0, 0.5))
    elif k == "slugs":
        box(c, -0.48, -0.5, 0.48, 0.5)
        for n in range(5):
            left = part.slugs / part.type.slugs * 5 > n
            box((205, 235, 255) if left else dark, -0.36, -0.4 + n * 0.17, 0.36, -0.3 + n * 0.17)
    elif k == "rack":
        box(c, -0.48, -0.5, 0.48, 0.5)
        for n in range(4):
            x, color = -0.35 + n * 0.23, (230, 225, 215) if part.missiles / part.type.missiles * 4 > n else dark
            poly(color, (x - 0.08, -0.35), (x + 0.08, -0.35), (x + 0.08, 0.2), (x, 0.38), (x - 0.08, 0.2))
    elif k == "ammo":
        box(c, -0.48, -0.5, 0.48, 0.5)
        for n in range(3):
            left = part.ammo / part.type.ammo * 3 > n
            box((240, 215, 120) if left else dark, -0.36 + n * 0.26, -0.3, -0.18 + n * 0.26, 0.3)
