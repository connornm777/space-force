"""The keys that fly the ship. They are the same for every ship and can all be changed in the hangar."""
import parts

FILE = "controls.txt"                # in the saves folder
ACTIONS = {                          # name: (what it does, usual key)
    "forward": ("Forward", "w"), "back": ("Back", "s"),
    "left": ("Slide left", "a"), "right": ("Slide right", "d"),
    "turn left": ("Turn left", "q"), "turn right": ("Turn right", "e"),
    "steady": ("Auto-balance: thrusters stop any spin", "z"),
    "hover": ("Hover: stop and hold still", "x"),
    "along": ("Point along your path", "c"),
    "follow": ("Fly to what the mouse is on, and stay with it", "f"),
    "against": ("Point against your path", "v"),
}
MANEUVERS = ("steady", "hover", "along", "follow", "against")
LAYOUT = "4"                         # saved with the keys. Usual keys of older layouts move to the new ones
OLD_KEYS = {"1": {"steady": "1", "along": "3", "against": "4", "hover": "5"}, "2": {"hover": "1", "against": "2"}, "3": {"hover": "f"}}
PUSH_AND_TURN = tuple(ACTIONS)[:6]
ARROWS = {"up": "forward", "down": "back", "left": "turn left", "right": "turn right"}      # always work too


class Controls:
    def __init__(self):
        self.keys = {name: key for name, (_, key) in ACTIONS.items()}
        self.steady = True               # auto-balance; stays as the pilot left it, from one flight to the next
        self.ship_up = False             # whether the view turns with the ship, so that forward is always up
        known, layout = {}, "1"
        try:
            for line in (parts.SAVE_DIR / FILE).read_text().splitlines():
                name, _, key = line.partition(" = ")
                if name in self.keys and key:
                    known[name] = key
                elif name == "auto-balance":
                    self.steady = key == "on"
                elif name == "view turns":
                    self.ship_up = key == "on"
                elif name == "layout":
                    layout = key
        except OSError:
            pass
        if layout != LAYOUT:
            known = {name: key for name, key in known.items() if OLD_KEYS.get(layout, {}).get(name) != key}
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
                                                      [*self.keys.items(), ("auto-balance", "on" if self.steady else "off"),
                                                       ("view turns", "on" if self.ship_up else "off"), ("layout", LAYOUT)]))
