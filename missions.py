"""Missions: a starting point and a list of goals to reach one after the other."""
import math
from dataclasses import dataclass, field

import numpy as np

import hostiles
import parts
from craft import perp
from mothership import Mothership

DONE_FILE = "missions.txt"           # in the saves folder: the missions completed so far
SAFE_HEIGHT = 150.0                  # an orbit counts if it never gets lower than this
STAND_TIME = 1.5                     # seconds a ship has to rest on the ground to have landed


@dataclass(eq=False)
class Goal:
    text: object                     # function of the world: what to do, with progress
    reached: object                  # function of the world
    target: object = None            # function of the world: a place to point the pilot to, or None


@dataclass(eq=False)
class Mission:
    key: str
    name: str
    brief: str
    start: str                       # key of the level it takes place in, see levels.py
    goals: list
    setup: object = None             # function of the world, to change the starting point
    update: object = None            # function of the world, called every step
    ships: list = field(default_factory=list)


class Run:
    """A mission being flown."""

    def __init__(self, mission, world):
        self.mission, self.stage, self.wait = mission, 0, 0.0
        self.visited = set()         # names of bodies landed on, for missions that count them
        self.rested = 0.0            # seconds spent standing on the ground
        world.hostile_wait = math.inf
        if mission.setup:
            mission.setup(world)

    @property
    def done(self):
        return self.stage >= len(self.mission.goals)

    @property
    def goal(self):
        return None if self.done else self.mission.goals[self.stage]

    def update(self, world, dt):
        self.wait -= dt
        craft = world.player
        resting = craft and craft.landed and math.hypot(*craft.vel) < 1
        self.rested = self.rested + dt if resting else 0.0
        if self.mission.update:
            self.mission.update(world)
        if craft and not self.done and self.goal.reached(world):
            self.stage += 1
            world.noise("success" if self.done else "goal", craft.pos)
            if not self.done:
                world.events.append("Goal reached")


# ------------------------------------------------------------ building blocks

def body(world, name):
    return next(b for b in world.bodies if b.name == name)


def distance(world, b):
    return math.hypot(*(world.player.pos - b.pos)) if world.player else math.inf


def landed_on(name):
    return lambda w: w.mission.rested > STAND_TIME and w.nearest_body(w.player.pos).name == name


def orbit(name, radius, angle=math.pi / 2):
    """Start in a circular orbit around a body."""
    def setup(world):
        b, out = body(world, name), np.array([math.cos(angle), math.sin(angle)])
        world.player.pos = b.pos + out * radius
        world.player.vel = -perp(out) * b.orbit_speed(radius)
    return setup


def land(name, text):
    return Goal(lambda w: text, landed_on(name), lambda w: body(w, name).pos)


def middle(world):
    """How far the player is from the point the twin black holes circle around."""
    return math.hypot(*world.player.pos) if world.player else math.inf


def hopped(world):
    """The small planets stood on so far, not counting the first."""
    seen, craft = world.mission.visited, world.player
    if world.mission.rested > STAND_TIME:
        seen.add(world.nearest_body(craft.pos).name)
    return len(seen - {"Pip"})


def lowest_point(world):
    """How high above the ground the ship's unpowered path stays, or None if it leaves the planet for good."""
    craft = world.player
    if craft is None:
        return -math.inf
    b = world.nearest_body(craft.pos)
    rel = craft.pos - b.pos
    r, v2 = math.hypot(*rel), craft.vel @ craft.vel
    energy, turning = v2 / 2 - b.mu / r, rel[0] * craft.vel[1] - rel[1] * craft.vel[0]
    if energy >= 0:
        return None
    return b.mu / (-2 * energy) * (1 - math.sqrt(max(0.0, 1 + 2 * energy * (turning / b.mu) ** 2))) - b.radius


def climbing(world):
    """Progress towards an orbit: what counts is speed along the ground, not height."""
    craft = world.player
    if craft is None:
        return "Reach orbit"
    b = world.nearest_body(craft.pos)
    rel = craft.pos - b.pos
    r = math.hypot(*rel)
    if lowest_point(world) is None:
        return "Too fast, you are leaving for good. Slow down into orbit"
    return f"Reach orbit: sideways speed {abs(craft.vel @ perp(rel / r)):.0f} of about {b.orbit_speed(r):.0f}"


def in_orbit(world):
    low = lowest_point(world)
    return low is not None and low > SAFE_HEIGHT


# ------------------------------------------------------------ the missions

def send_ambush(world):
    """One raider first, then two ships at once."""
    if world.player is None or world.kills >= 3 or hostiles.enemies(world):
        world.mission.wait = 5.0
    elif world.mission.wait <= 0:
        wave = ["raider"] if world.kills == 0 else ["raider", "gunboat"][:3 - world.kills]
        for name in wave:
            hostiles.spawn(world, name)


def send_saucers(world):
    """One saucer, then two, then three."""
    if world.player is None or world.kills >= 6 or hostiles.enemies(world):
        world.mission.wait = 3.0
    elif world.mission.wait <= 0:
        for _ in range(1 if world.kills == 0 else 2 if world.kills < 3 else 3):
            hostiles.spawn(world, "saucer")


def nearest_enemy(world):
    return min((c.pos for c in hostiles.enemies(world)), key=lambda p: math.hypot(*(p - world.player.pos)), default=None) if world.player else None


def lowest_rustler(world):
    """Where the nearest cow thief is, for the pilot to go to."""
    thieves = [c for c in hostiles.enemies(world) if c.command.saucer and c.command.saucer.rustler]
    return min((c.pos for c in thieves), key=lambda p: math.hypot(*(p - world.player.pos)), default=None) if world.player else None


def send_rustlers(world):
    if world.player is None or world.kills >= 4 or len(hostiles.enemies(world)) >= (1 if world.kills < 2 else 2):
        world.mission.wait = 4.0
    elif world.mission.wait <= 0 and world.herd.animals:
        hostiles.spawn(world, "saucer")


def farm_state(world):
    if world.herd.taken >= world.herd.size:
        return "They took everyone. Restart to try again"
    return f"Shoot down cow thieves: {min(world.kills, 4)} of 4. Taken: {world.herd.taken} of {world.herd.size}"


def whale_state(world):
    whale = world.whale
    return "Harpoon it and wind yourself in" if not whale.ridden else f"Stay on its back: {min(whale.ridden, 20):.0f} of 20 seconds"


PREY = 4                       # enemy ships to feed to the whale


def hunt_state(world):
    if not world.whale.saddle:
        return "It is tame now. Harpoon it again to get back on"
    return f"Steer it with the mouse and eat enemy ships: {min(world.whale.eaten, PREY)} of {PREY}"


def whale_prey(world):
    return nearest_enemy(world) if world.whale.saddle else world.whale.body[0].pos


def meet_mothership(world):
    orbit("Rust", 1500, 0.9)(world)
    world.boss = Mothership(world, body(world, "Rust"), 1500, 0.9 - 0.33)


def boss_place(world):
    craft = world.boss.craft(world)
    return craft and craft.pos


def nearest_rock(world):
    return min((a.pos for a in world.asteroids), key=lambda p: math.hypot(*(p - world.player.pos)), default=None) if world.player else None


def comet_state(world):
    if world.struck:
        return "The comet hit Home. Press F5 to try again"
    if not world.threats:
        return "It will miss Home. Hold on"
    fate = world.threats[0]
    if fate.hits is None:
        return "It only just misses. Push a little more"
    what = "The comet hits" if len(world.pieces) == 1 else f"{len(world.threats)} pieces heading for Home, the first hits"
    return f"{what} in {int(fate.hits) // 60}:{int(fate.hits) % 60:02d}. Push it aside or break it up"


def stay_cut(world):
    world.kraken.regrows = False


def thrown(world):
    k = world.kraken
    if k.phase != "throw" or not k.left:
        return "It is falling apart"
    if world.player and k.gap(world.player) > k.THROW_AT:
        return "It waits for you. Go back towards it"
    return f"Dodge the black holes it throws: {k.left} to come"


def bug_state(world):
    if world.bug.out:
        return "Shoot its head"
    return "It is coming up. Look for the dust" if world.bug.mood == "rumble" else "It is digging. Stay away from the ground"


def nearest_arm(world):
    arms = [a.joints[0].pos for a in world.kraken.arms if a.alive]
    return arms[0] if arms else None


MISSIONS = [
    Mission("pebble", "Touchdown", "You are in orbit around Pebble, a small moon. Slow down, drop, and land "
            "gently on your tail.", "orbit",
            [land("Pebble", "Land on Pebble")], orbit("Pebble", 400), ships=["scout"]),
    Mission("arena", "Round and round", "Clear every asteroid from this small round space. Whatever leaves on one side comes back on the other, and so do you. "
            "Land on the hub for more ammo.", "arena",
            [Goal(lambda w: f"Clear the asteroids: {len(w.asteroids)} left", lambda w: not w.asteroids, nearest_rock)], ships=["corsair", "scout"]),
    Mission("belt", "Rock breaker", "Clear a path through the asteroid belt around Home. Watch your ammo.", "orbit",
            [Goal(lambda w: f"Break asteroids: {min(w.broken, 25)} of 25", lambda w: w.broken >= 25)],
            orbit("Home", 1450), ships=["scout", "corsair"]),
    Mission("jump", "The long jump", "Lift off from Home, fly to Pebble and land there. The dashed line shows where "
            "you are heading, and the map helps.", "pad",
            [Goal(lambda w: "Lift off and climb 200 above Home",
                  lambda w: distance(w, w.home) > w.home.radius + 200),
             land("Pebble", "Land on Pebble")], ships=["two-stage", "heavy-lifter"]),
    Mission("ambush", "Ambush", "Hostile ships know you are here. Zoom out to find them and destroy all three.", "orbit",
            [Goal(lambda w: f"Destroy hostile ships: {min(w.kills, 3)} of 3", lambda w: w.kills >= 3)],
            orbit("Home", 1450), send_ambush, ships=["corsair"]),
    Mission("hole", "Event horizon", "Dive close to a black hole and come back out. It grows with everything "
            "that falls in, so do not wait around.", "hole",
            [Goal(lambda w: f"Get within 300 of the black hole's centre ({distance(w, w.bodies[0]):.0f} now)",
                  lambda w: distance(w, w.bodies[0]) < 300, lambda w: w.bodies[0].pos),
             Goal(lambda w: f"Escape to a distance of 650 ({distance(w, w.bodies[0]):.0f} now)",
                  lambda w: distance(w, w.bodies[0]) > 650)], ships=["scout", "two-stage"]),
    Mission("hopper", "Planet hopper", "Stand on four other tiny planets. The hover key makes "
            "landing easy, and landing refuels you.", "pocket",
            [Goal(lambda w: f"Planets visited: {hopped(w)} of 4", lambda w: hopped(w) >= 4)], ships=["scout"]),
    Mission("comet", "Deep impact", "A comet will hit Home in four minutes. Push it off course with your ship or your weapons, or break it "
            "into pieces small enough to burn up.", "comet",
            [Goal(comet_state, lambda w: w.averted, lambda w: w.threats[0].piece.pos if w.threats else None)], ships=["corsair", "longbow", "heavy-lifter"]),
    Mission("needle", "Thread the needle", "Fly between two circling black holes and get away. Brown "
            "circles show where they will be when you arrive.", "twins",
            [Goal(lambda w: f"Fly between the black holes ({middle(w):.0f} from the middle)", lambda w: w.threaded > 0,
                  lambda w: np.zeros(2)),
             Goal(lambda w: f"Get 1,000 away from the middle ({middle(w):.0f} now)", lambda w: middle(w) > 1000)],
            ships=["scout", "two-stage"]),
    Mission("giant", "Heavy world", "Reach orbit around Colossus, a huge planet with crushing gravity. Weak ships cannot even "
            "lift off, so bring thrust and fuel.", "giant", [Goal(climbing, in_orbit)], ships=["whaler", "longbow"]),
    Mission("stars", "Another sun", "Cross the gulf to another solar system and land on Haven. Warp there: press T, open the map with Tab "
            "and click where to go.", "stars",
            [Goal(lambda w: "Reach the other sun, Cobalt", lambda w: distance(w, body(w, "Cobalt")) < 12000, lambda w: body(w, "Cobalt").pos),
             land("Haven", "Land on Haven")], ships=["voyager"]),
    Mission("siege", "Siege of Anvil", "Destroy the base's three buildings. Rail guns shoot from far away, so keep "
            "changing course, or sneak in low behind the planet.", "fort",
            [Goal(lambda w: f"Destroy the base: {3 - len(w.fort.buildings)} of 3 buildings", lambda w: not w.fort.buildings,
                  lambda w: w.fort.nearest(w))], ships=["corsair", "longbow"]),
    Mission("saucers", "They came from space", "Destroy six flying saucers. Their beams throw rocks and drag you in. A tractor beam of "
            "your own can throw rocks back.", "saucers",
            [Goal(lambda w: f"Destroy flying saucers: {min(w.kills, 6)} of 6", lambda w: w.kills >= 6, lowest_rustler)], None, send_saucers,
            ships=["corsair", "whaler"]),
    Mission("farm", "Cattle rustlers", "Flying saucers are stealing cows and people from the ground. Drive after them by car and shoot them "
            "down. Whoever is on board floats back to safety.", "farm",
            [Goal(farm_state, lambda w: w.kills >= 4, nearest_enemy)], None, send_rustlers, ships=["buggy"]),
    Mission("whale", "Whale rider", "Something enormous is out there, and it eats ships. Get out of its way, harpoon it and ride it until "
            "it gives in. Then steer it with the mouse and let it eat the ships that come for you.", "whale",
            [Goal(whale_state, lambda w: w.whale.tamed or w.whale.dead, lambda w: w.whale.body[0].pos),
             Goal(hunt_state, lambda w: w.whale.eaten >= PREY or w.whale.dead, whale_prey)], ships=["whaler", "longbow"]),
    Mission("bug", "Under the dunes", "A giant ant lion lives in this desert planet. It comes up from its pits and hurls boulders at you. Shoot it in the "
            "head, and never get close to the ground: its bite is deadly.", "bug",
            [Goal(bug_state, lambda w: w.bug.dead, lambda w: w.bug.head if w.bug.out else None)], ships=["corsair", "longbow"]),
    Mission("mothership", "The mothership", "A huge warship is in orbit around Rust. Shoot down its missiles, laser the two "
            "field generators at its edges, then break through to the command module.", "orbit",
            [Goal(lambda w: "Destroy the mothership", lambda w: w.boss.craft(w) is None, boss_place)],
            meet_mothership, ships=["corsair"]),
    Mission("kraken", "The hungry dark", "Something lives in this black hole. Cut off all six of its arms before they drag you in. It will not "
            "like that, so be ready to run.", "kraken",
            [Goal(lambda w: f"Cut off its arms: {w.kraken.cut} of 6", lambda w: w.kraken.phase != "arms", nearest_arm),
             Goal(lambda w: "Get away from the hole! It is growing", lambda w: w.kraken.phase != "swell"),
             Goal(thrown, lambda w: w.kraken.phase in ("man", "judged", "dead")),
             Goal(lambda w: "Shoot him, or just fly into him", lambda w: w.kraken.phase in ("judged", "dead"), lambda w: w.kraken.eye.pos)],
            stay_cut, ships=["corsair", "longbow"]),
]


def number(mission):
    return MISSIONS.index(mission) + 1


def after(mission):
    """The next mission, or the same one if it is the last."""
    return MISSIONS[min(number(mission), len(MISSIONS) - 1)]


def completed():
    try:
        return set((parts.SAVE_DIR / DONE_FILE).read_text().split())
    except OSError:
        return set()


def complete(mission):
    parts.SAVE_DIR.mkdir(exist_ok=True)
    (parts.SAVE_DIR / DONE_FILE).write_text("\n".join(sorted(completed() | {mission.key})) + "\n")
