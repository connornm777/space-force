"""The keys that fly the ship. They are the same for every ship and can all be changed in the hangar."""
import parts

FILE = "controls.txt"                # in the saves folder
ACTIONS = {                          # name: (what it does, usual key)
    "forward": ("Forward", "w"), "back": ("Back", "s"),
    "left": ("Slide left", "a"), "right": ("Slide right", "d"),
    "turn left": ("Turn left", "q"), "turn right": ("Turn right", "e"),
    "steady": ("Auto-balance: thrusters stop any spin", "1"),
    "stop": ("Stop: slow to a standstill", "2"),
    "along": ("Point along your path", "3"),
    "against": ("Point against your path", "4"),
    "hover": ("Hover: hold still over the ground", "5"),
    "slower": ("Slow down time", "z"),
    "faster": ("Speed up time", "c"),
}
MANEUVERS = ("steady", "stop", "along", "against", "hover")
PUSH_AND_TURN = tuple(ACTIONS)[:6]
ARROWS = {"up": "forward", "down": "back", "left": "turn left", "right": "turn right"}      # always work too


class Controls:
    def __init__(self):
        self.keys = {name: key for name, (_, key) in ACTIONS.items()}
        self.steady = True               # auto-balance; stays as the pilot left it, from one flight to the next
        known = {}
        try:
            for line in (parts.SAVE_DIR / FILE).read_text().splitlines():
                name, _, key = line.partition(" = ")
                if name in self.keys and key:
                    known[name] = key
                elif name == "auto-balance":
                    self.steady = key == "on"
        except OSError:
            pass
        for name, key in self.keys.items():        # a usual key that was given to something else is left out
            self.keys[name] = known.get(name, "" if key in known.values() else key)

    def action(self, key):
        """What a key does, or None if parts may have it."""
        return ARROWS.get(key) or next((name for name, k in self.keys.items() if k == key), None)

    def change(self, name, key):
        """Give an action another key. If that key was in use, the two swap."""
        other = next((n for n, k in self.keys.items() if k == key), None)
        if other:
            self.keys[other] = self.keys[name]
        self.keys[name] = key
        self.save()

    def reset(self):
        self.keys = {name: key for name, (_, key) in ACTIONS.items()}
        self.save()

    def save(self):
        parts.SAVE_DIR.mkdir(exist_ok=True)
        (parts.SAVE_DIR / FILE).write_text("".join(f"{name} = {key}\n" for name, key in
                                                      [*self.keys.items(), ("auto-balance", "on" if self.steady else "off")]))
