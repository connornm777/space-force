"""The career: missions open one after the other, and each level beaten unlocks parts for the next one."""
import json

import missions
import parts
from parts import PART_TYPES, Design

FILE = "career.txt"                  # in the saves folder
VERSION, OLD_MISSIONS = 3, 18        # of the saved career, and how many missions the first version had
FIRST_SHIP = "sparrow"               # the smallest ready-made ship, which the sandbox always has
START = {"command", "gun", "thruster", "tank", "strut"}
FREE = {"pad": "rocks", "orbit": "rocks", "roswell": "shotgun", "hive": "gold", "whale": "whale", "twins": "needle", "hole": "flyby", "kraken": "kraken"}      # which mission opens a level
TEST = "test"                        # see levels.py
CHEAT = "open sesame"                # as a ship name, it turns the test mode on or off
LEFT_OUT = "droplet"                 # the ship that is only for those who beat everything

# For every mission: what the win unlocks, and building advice for the mission itself.
STEPS = {
    "rocks": ((), "One thruster under a tank is enough to lift off. A second gun breaks rocks twice as fast. Land at the hangar when you run low."),
    "lap": ((), "Climb straight up first, then turn and burn sideways until the dashed line goes all the way around. Nothing stops a spin for you yet, so tap the other turn key. To land, lose your sideways speed, then fall with the engine down and burn in short bursts."),
    "trip": (("ammo", "ram"), "Pebble pulls only gently, so short bursts are enough. Short, wide ships do not tip over."),
    "comet": (("balance", "side", "laser", "battery", "solar", "shock", "gyro", "armor", "missile", "rack", "separator"), "Meet it far out and keep shooting: two guns with an ammo store break it up in about a minute. A battering ram on the nose lets "
              "you push it without breaking your ship."),
    "crossing": ((), "A balance flight computer stops any spin for you, and side thrusters steer without turning. It is a long way, so bring tanks, and shock absorbers for the landing. You need half of your push to stop again."),
    "rust": (("rail", "slugs"), "Missiles chase ships that dodge your guns. Mount a launcher, and armor where you get hit."),
    "siege": ((), "A rail gun hits the base from far away. It kicks hard, so mount it in line with the middle of the ship. Each one holds two slugs, "
              "and the hangar refills it."),
    "mothership": (("hover", "field", "wheel", "ion"), "Armor, plenty of guns, missiles for its missiles, a laser for its generators: use everything you have."),
    "shotgun": ((), "You are on foot for this one, and your ship stays in the hangar. Walk in afterwards and build a car for the next mission."),
    "farm": ((), "Wheels make a car, which is the quickest way around the farms. Put the gun on top, and a thruster underneath to jump with. In a ship, a hover flight computer holds you still over the herd: X, then S to land."),
    "saucers": ((), "They swerve and drag you in. Bring plenty of guns and ammo, and keep shooting: their hulls crack until they burst. "
                "A force field keeps their rocks off."),
    "carrier": (("tractor", "trajectory", "harpoon"), "Their heads are the weak spot. Lasers burn them well, and big ships are easy to hit. A force field takes the edge off plasma, and side thrusters help you dodge it."),
    "gold": ((), "The grays left you their tractor beam: it holds a rock beside the ship while you fly, and two are better than one. A trajectory flight computer flies you to a rock: mouse on it, then F. A harpoon can tow it too. Gold is heavy, so bring "
             "strong engines."),
    "spiders": ((), "A force field, or a fast spin, throws spiders off your ship. A laser picks them off before they jump."),
    "whale": ((), "Bring a harpoon to hook it, strong side thrusters to get out of its way, and a laser or gun with a free view for the spiders."),
    "queen": (("plasma", "warpdrive"), "Bring a harpoon to ride the whale. Shock absorbers and side thrusters help you land next to her. A force field turns eggs and webs away. Plasma burns right through her."),
    "needle": ((), "A gyroscope turns the ship fast and keeps it steady between the two holes. Separators let you drop empty tanks."),
    "feed": ((), "Two or more tractor beams throw rocks hardest, and a harpoon can swing them. Bring batteries and solar panels, and strong engines."),
    "flyby": ((), "Put armor where rocks may hit. Keep enough thrust to climb out again; ion thrusters help without using fuel."),
    "kraken": ((), "The end. You have to go close and hit its eye before shots can hurt its arms. Plasma goes right through an arm. Bring strong engines and enough fuel to outrun the dark, or a warp drive."),
}

# What each win unlocked in version 2. Careers from then keep those parts.
GAINS_BEFORE = {"rocks": "side ammo", "lap": "shock gyro", "trip": "laser battery solar ram", "comet": "missile rack armor", "crossing": "separator",
                "rust": "rail slugs", "siege": "field", "mothership": "tractor wheel", "saucers": "harpoon", "carrier": "ion", "spiders": "plasma", "needle": "warpdrive"}


class Career:
    """How far the pilot has come. The sandbox has the same parts and levels, in any order."""

    def __init__(self):
        self.cheat = False           # the sandbox has everything, for playtesting. The career stays as it is
        self.kept = set()            # parts from before they were unlocked level by level
        self.on, self.done, self.ship = True, set(), None    # the ship is (name, rows) as in a saved design
        try:
            data = json.loads((parts.SAVE_DIR / FILE).read_text())
            if data.get("version", 1) < 2:
                data = self.move_on(data)
            self.on, self.done, self.ship = data["on"], set(data["done"]) & set(STEPS), data["ship"]
            self.cheat = bool(data.get("cheat"))
            self.kept = set(data.get("kept", ())) & set(PART_TYPES)
            if data.get("version", 1) == 2:
                self.kept = {k for key in self.done for k in GAINS_BEFORE.get(key, "").split()}
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.fresh = ()              # parts unlocked by the last win

    @staticmethod
    def move_on(data):
        """A career from before the campaign had levels. It starts again, unless everything was won, and the ship is kept."""
        if data["ship"]:
            design = Design.read(*data["ship"])
            if design.name not in Design.names() or design.rows() != Design.load(design.name).rows():
                while design.name in Design.names():
                    design.name += " 2"
                design.save()
        everything = len(data["done"]) >= OLD_MISSIONS
        return {"on": data["on"], "done": list(STEPS) if everything else [], "ship": data["ship"] if everything else None}

    def save(self):
        parts.SAVE_DIR.mkdir(exist_ok=True)
        (parts.SAVE_DIR / FILE).write_text(json.dumps({"version": VERSION, "on": self.on, "done": sorted(self.done), "ship": self.ship, "cheat": self.cheat, "kept": sorted(self.kept)}) + "\n")

    def restart(self):
        self.done, self.ship, self.fresh, self.kept = set(), None, (), set()
        self.save()

    @property
    def testing(self):
        return self.cheat and not self.on

    @property
    def finished(self):
        return self.testing or len(self.done) == len(STEPS)

    def unlocked(self):
        if self.testing:
            return set(PART_TYPES)
        return START.union(self.kept, *(STEPS[key][0] for key in self.done))

    def next(self):
        """The mission that Launch flies: the first still to win, or the last one."""
        return next((m for m in missions.MISSIONS if m.key not in self.done), missions.MISSIONS[-1])

    def open(self, mission):
        """Only the next mission can be flown, until all are won. Then the pilot can fly any of them again."""
        return self.finished or mission is self.next()

    def reached(self, start):
        """Whether the sandbox has this mission, or this level for free flight. A level opens with the first mission there."""
        if start in FREE:
            start = next((m for m in missions.MISSIONS if m.key == FREE[start]), None)
        return start == TEST or start in missions.MISSIONS and (start.key in self.done or self.open(start))

    def win(self, mission):
        """Note a win and return the kinds of parts it unlocks."""
        if mission.key in self.done or not self.open(mission):
            return ()
        had = self.unlocked()
        self.done.add(mission.key)
        self.fresh = (LEFT_OUT,) if self.finished else tuple(k for k in STEPS[mission.key][0] if k not in had)
        self.save()
        return self.fresh

    def missing(self, design):
        """Kinds of parts on this ship that are still locked."""
        if design.droplet and not self.finished:
            return [LEFT_OUT]
        have = self.unlocked()
        return [k for k in PART_TYPES if k not in have and any(p.kind == k for p in design.parts.values())]

    def keep(self, design):
        """Remember the ship on the grid, so that it is there again next time."""
        self.ship = [design.name, design.rows()]
        self.save()

    def current(self):
        if self.ship:
            try:
                design = Design.read(*self.ship)
                untouched = not self.done and design.rows() == Design.load(FIRST_SHIP, parts.DESIGN_DIR).rows()     # careers used to start with it
                if not self.missing(design) and not untouched:
                    return design
            except (KeyError, TypeError, ValueError):
                pass
        return Design("ship-1")                  # just a command module, the pilot builds the rest

    def ships(self):
        """Those the pilot saved that need nothing locked. The sandbox has the ready-made ones too."""
        if not self.on:
            return [name for name in Design.names() if name == FIRST_SHIP or not self.missing(Design.load(name))]
        mine = [name for name in Design.saved() if not self.missing(Design.load(name))]
        return sorted(set(mine) | ({LEFT_OUT} if self.finished else set()))


def news(kinds, most=99):
    """What a win unlocked, in words, naming this many parts."""
    if LEFT_OUT in kinds:
        return "Career complete! The droplet is in your ship list, and you can fly every mission again"
    return f"New parts for your ship: {named(kinds, most)}"


def named(kinds, most=99):
    more = f" and {len(kinds) - most} more" if len(kinds) > most else ""
    return ", ".join("The droplet" if k == LEFT_OUT else PART_TYPES[k].name for k in kinds[:most]) + more
