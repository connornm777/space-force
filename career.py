"""The career: missions open one after the other, and each win unlocks parts that help with the next."""
import json

import missions
import parts
from parts import PART_TYPES, Design

FILE = "career.txt"                  # in the saves folder
FIRST_SHIP = "sparrow"
START = {"command", "gun", "thruster", "tank", "strut"}
LEFT_OUT = "droplet"                 # the ship that is only for those who beat everything

# For every mission: what the win unlocks, and building advice for the mission itself.
STEPS = {
    "pebble": (("side", "ammo"), "One thruster under a tank is enough here. To land, press the hover key (F) and then hold back (S). Short ships do not tip over."),
    "arena": (("laser", "battery", "solar"), "Put side thrusters on both flanks, so you can dodge without turning. An ammo store keeps the guns firing."),
    "belt": (("shock",), "A laser breaks rocks without using ammo. It needs a battery, and a solar panel to refill it."),
    "jump": (("missile", "rack"), "You have to lift off this time: add thrusters or tanks until lift is well above 1x weight. Shock absorbers "
             "underneath save a rough landing."),
    "ambush": (("armor",), "Missiles chase ships that dodge your guns. Mount a launcher, and a missile store if you want more than two."),
    "hole": (("ion",), "Rocks fall in along with you, so put armor where they may hit. Keep enough thrust to climb out again."),
    "hopper": (("ram",), "These planets pull so weakly that ion thrusters help you hover and land, without any fuel."),
    "comet": (("gyro",), "A battering ram on the nose lets you push the comet without breaking your ship. Bring several main thrusters."),
    "needle": (("separator",), "A gyroscope turns the ship fast and keeps it steady between the two holes."),
    "giant": (("warpdrive",), "Bring three or more main thrusters and plenty of tanks. A separator lets you drop the empty ones on the way up."),
    "stars": (("rail",), "You need a warp drive, and two batteries give you two jumps. Keep the ship small and well braced, or turns will snap it."),
    "siege": (("slugs",), "A rail gun hits the base from far away. It kicks hard, so mount it in line with the middle of the ship. Each one holds two slugs, and landing refills it."),
    "saucers": (("wheel",), "They swerve and drag you in. Bring plenty of guns and ammo, and aim for the beam under a saucer first."),
    "farm": (("harpoon",), "Build a car: two or more wheels in a row underneath, guns on top, and a thruster pointing down to jump."),
    "whale": (("tractor",), "Bring a harpoon to hook it, and strong side thrusters to get out of its way."),
    "bug": (("field",), "A rail gun hurts it most. A tractor beam can catch its boulders and throw them back. Bring thrust to stay high."),
    "mothership": (("plasma",), "Force field, armor, missiles for its missiles, a laser for its generators: use everything you have."),
    "kraken": ((), "The end. Plasma goes right through an arm. Besides that, bring strong engines and enough fuel to outrun the dark."),
}


class Career:
    """How far the pilot has come. Kept apart from the sandbox, where every part and level is open."""

    def __init__(self):
        self.on, self.done, self.ship = True, set(), None    # the ship is (name, rows) as in a saved design
        try:
            data = json.loads((parts.SAVE_DIR / FILE).read_text())
            self.on, self.done, self.ship = data["on"], set(data["done"]) & set(STEPS), data["ship"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.fresh = ()              # parts unlocked by the last win

    def save(self):
        parts.SAVE_DIR.mkdir(exist_ok=True)
        (parts.SAVE_DIR / FILE).write_text(json.dumps({"on": self.on, "done": sorted(self.done), "ship": self.ship}) + "\n")

    def restart(self):
        self.done, self.ship, self.fresh = set(), None, ()
        self.save()

    @property
    def finished(self):
        return len(self.done) == len(STEPS)

    def unlocked(self):
        return START.union(*(STEPS[key][0] for key in self.done))

    def next(self):
        """The mission that Launch flies: the first still to win, or the last one."""
        return next((m for m in missions.MISSIONS if m.key not in self.done), missions.MISSIONS[-1])

    def open(self, mission):
        """Only the next mission can be flown, until all are won. Then the pilot can fly any of them again."""
        return self.finished or mission is self.next()

    def win(self, mission):
        """Note a win and return the kinds of parts it unlocks."""
        if mission.key in self.done or not self.open(mission):
            return ()
        self.done.add(mission.key)
        self.fresh = (LEFT_OUT,) if self.finished else STEPS[mission.key][0]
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
                if not self.missing(design):
                    return design
            except (KeyError, TypeError, ValueError):
                pass
        return Design.load(FIRST_SHIP, parts.DESIGN_DIR)

    def ships(self):
        """The first ship, and those the pilot saved that need nothing locked."""
        mine = [name for name in Design.saved() if not self.missing(Design.load(name))]
        return sorted({FIRST_SHIP, *mine} | ({LEFT_OUT} if self.finished else set()))


def unlocked_by(kind):
    """The mission whose win unlocks a part."""
    return next(m for m in missions.MISSIONS if kind in STEPS[m.key][0])


def news(kinds):
    """What a win unlocked, in words."""
    if LEFT_OUT in kinds:
        return "Career complete! The droplet is in your ship list, and you can fly every mission again"
    return f"New parts for your ship: {named(kinds)}"


def named(kinds):
    return ", ".join("The droplet" if k == LEFT_OUT else PART_TYPES[k].name for k in kinds)
