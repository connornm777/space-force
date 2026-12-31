"""Missions: a starting point and a list of goals to reach one after the other.

The campaign has four levels of a few missions each. The missions of a level follow each other in the same world."""
import math
import random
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
        self.kills_before, self.broken_before = world.kills, world.broken      # the world may be older than the mission
        self.turned, self.bearing = 0.0, None      # how far round Home the ship has flown, see count_lap
        self.threads = getattr(world, "threaded", 0)       # times it had flown between the twin holes before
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


def land(name, text, target=None):
    return Goal(lambda w: text, landed_on(name), target or (lambda w: body(w, name).pos))


CLOSE, CLEAR = 170.0, 900.0          # distance from a black hole's centre for a close pass, and to be away from them again


def nearest_hole(world):
    """Distance to the nearest black hole, and where it is."""
    return min(((distance(world, b), b.pos) for b in world.bodies if b.hole), key=lambda h: h[0])


def middle(world):
    """How far the player is from the point the twin black holes circle around."""
    return math.hypot(*world.player.pos) if world.player else math.inf


def hopped(world):
    """The small planets stood on so far, not counting the first."""
    seen, craft = world.mission.visited, world.player
    if world.mission.rested > STAND_TIME:
        seen.add(world.nearest_body(craft.pos).name)
    return len(seen - {"Pip"})


def kills(world):
    """Hostile ships destroyed since the mission began."""
    return world.kills - world.mission.kills_before


def broken(world):
    return world.broken - world.mission.broken_before


def to_base(world):
    return world.base.pos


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

def flying(world):
    """Whether the player is high enough up for hostile ships to come."""
    craft = world.player
    return craft and not craft.landed and world.altitude(craft.pos, world.nearest_body(craft.pos)) > world.clear_height


def send(kind, waves, pause):
    """An update for a mission in which hostile ships come in waves. A ship that got lost is sent again."""
    def update(world):
        run = world.mission
        if not flying(world) or kills(world) >= sum(waves) or hostiles.ships(world):
            run.wait = pause
        elif run.wait <= 0:
            total = 0
            for wave in waves:
                total += wave
                if total > kills(world):
                    break
            for n in range(total - kills(world)):
                name = kind if kind == "saucer" or n == 0 else "gunboat"
                any(hostiles.spawn(world, name) for _ in range(8))          # a place in the ground does not count
    return update


def shoot_down(what, count):
    def text(world):
        if not flying(world) and not hostiles.ships(world):
            return f"Take off. {what} are waiting for you up there"
        return f"Destroy {what.lower()}: {min(kills(world), count)} of {count}"
    return Goal(text, lambda w: kills(w) >= count, nearest_enemy)


ROCKS, ROCK_ORBITS = 20, (170.0, 430.0)      # asteroids to clear, and how high above Home they are


def scatter_rocks(world):
    """Keep some asteroids circling low over Home, where a small ship can reach them."""
    home, craft = world.home, world.player
    if craft is None:
        return
    low = [a for a in world.asteroids if math.hypot(*(a.pos - home.pos)) < home.radius + 700]
    if len(low) < ROCKS + 10 and distance(world, home) < home.radius + 900:
        rel = craft.pos - home.pos
        a = math.atan2(rel[1], rel[0]) + random.uniform(-1.0, 1.0)
        r = home.radius + random.uniform(*ROCK_ORBITS)
        out = np.array([math.cos(a), math.sin(a)])
        if math.hypot(*(home.pos + r * out - craft.pos)) > 130:
            drift = np.random.uniform(-2, 2, 2)
            world.asteroids.append(world_module().Asteroid(home.pos + r * out, -perp(out) * home.orbit_speed(r) + drift, random.uniform(1.5, 4)))


def world_module():
    import world                     # it imports this module, so not at the top
    return world


def count_lap(world):
    """Add up how far round Home the ship has flown. It has to be in one go."""
    run, craft = world.mission, world.player
    if craft is None or run.stage != 1:
        return
    if craft.landed:
        run.turned, run.bearing = 0.0, None
        return
    rel = craft.pos - world.home.pos
    bearing = math.atan2(rel[1], rel[0])
    if run.bearing is not None:
        run.turned += (bearing - run.bearing + math.pi) % (2 * math.pi) - math.pi
    run.bearing = bearing


def lap_state(world):
    share = min(1.0, abs(world.mission.turned) / (2 * math.pi))
    return f"Take off and fly once around Home: {share:.0%}"


def bring_comet(world):
    from comet import Peril
    world.peril = Peril(world, world.home)
    world.events.append("A comet is falling towards Home")


def nearest_enemy(world):
    return min((c.pos for c in hostiles.enemies(world)), key=lambda p: math.hypot(*(p - world.player.pos)), default=None) if world.player else None


def lowest_rustler(world):
    """Where the nearest cow thief is, for the pilot to go to."""
    thieves = [c for c in hostiles.enemies(world) if c.command.saucer and c.command.saucer.rustler]
    return min((c.pos for c in thieves), key=lambda p: math.hypot(*(p - world.player.pos)), default=None) if world.player else None


def send_rustlers(world):
    if world.player is None or kills(world) >= 4 or len(hostiles.enemies(world)) >= (1 if kills(world) < 2 else 2):
        world.mission.wait = 4.0
    elif world.mission.wait <= 0 and world.herd.animals:
        hostiles.spawn(world, "saucer")


def farm_state(world):
    if world.herd.taken >= world.herd.size:
        return "They took everyone. Restart to try again"
    return f"Shoot down cow thieves: {min(kills(world), 4)} of 4. Taken: {world.herd.taken} of {world.herd.size}"


def whale_state(world):
    whale = world.whale
    return "Harpoon it and wind yourself in" if not whale.ridden else f"Stay on its back: {min(whale.ridden, 20):.0f} of 20 seconds"


PREY = 4                       # flying saucers to feed to the whale


def hunt_state(world):
    if not world.whale.saddle:
        return "It is tame now. Harpoon it again to get back on"
    return f"Steer it with the mouse and eat flying saucers: {min(world.whale.eaten, PREY)} of {PREY}"


def whale_prey(world):
    return nearest_enemy(world) if world.whale.saddle else world.whale.body[0].pos


def meet_mothership(world):
    """It comes to Rust, on the far side from the player."""
    rust = body(world, "Rust")
    if world.fort and world.fort.buildings:            # started here, without the siege before it
        world.fort.raze(world)
    rel = world.player.pos - rust.pos if world.player else np.array([0.0, 1.0])
    away = math.atan2(rel[1], rel[0]) + 2.2
    world.boss = Mothership(world, rust, 1200, away)


def bring_whale(world):
    if world.whale is None:
        world.bring_whale()


def bring_bug(world):
    if world.bug is None:
        world.bring_bug()


def boss_place(world):
    craft = world.boss.craft(world)
    return craft and craft.pos


def nearest_rock(world):
    return min((a.pos for a in world.asteroids), key=lambda p: math.hypot(*(p - world.player.pos)), default=None) if world.player else None


def comet_state(world):
    peril = world.peril
    if peril.struck:
        return "The comet hit Home. Press F5 to try again"
    if not peril.threats:
        return "It will miss Home. Hold on"
    fate = peril.threats[0]
    if fate.hits is None:
        return "It only just misses. Push a little more"
    what = "The comet hits" if len(peril.pieces) == 1 else f"{len(peril.threats)} pieces heading for Home, the first hits"
    return f"{what} in {int(fate.hits) // 60}:{int(fate.hits) % 60:02d}. Fly out and push it aside or break it up"


def first_piece(world):
    return world.peril.threats[0].piece.pos if world.peril.threats else None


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
    if world.player and world.bug.far(world.player):
        return "Fly to Sahra, the desert planet"
    if world.bug.out:
        return "Shoot its head"
    return "It is coming up. Look for the dust" if world.bug.mood == "rumble" else "It is digging. Stay away from the ground"


def nearest_arm(world):
    arms = [a.joints[0].pos for a in world.kraken.arms if a.alive]
    return arms[0] if arms else None


@dataclass(eq=False)
class Chapter:
    """A level of the campaign."""
    name: str
    place: str
    missions: list


CHAPTERS = [
    Chapter("Level 1", "Home", [
        Mission("rocks", "Clear the sky", "Too many asteroids circle Home. Take off from the hangar and break up twenty of them. "
                "Land for more fuel and ammo.", "pad",
                [Goal(lambda w: f"Break asteroids: {min(broken(w), ROCKS)} of {ROCKS}", lambda w: broken(w) >= ROCKS, nearest_rock)],
                None, scatter_rocks, ships=["scout"]),
        Mission("lap", "Once around", "Take off from Home, fly all the way around it, and land again. Speed along the ground is what keeps "
                "you up.", "pad",
                [land("Home", "Land on Home", to_base),
                 Goal(lap_state, lambda w: abs(w.mission.turned) >= 2 * math.pi),
                 land("Home", "Land on Home again", to_base)], None, count_lap, ships=["scout"]),
        Mission("trip", "There and back", "Fly to Pebble, the small moon, and land there. Then come back home. The dashed line shows where "
                "you are heading, and the map helps.", "pad",
                [land("Pebble", "Land on Pebble"), land("Home", "Land back on Home", to_base)], ships=["scout", "two-stage"]),
        Mission("comet", "Deep impact", "A comet is falling towards Home. Fly out to meet it before it gets here. Push it aside with "
                "your ship or your weapons, or break it into pieces small enough to burn up.", "pad",
                [Goal(comet_state, lambda w: w.peril.averted, first_piece)], bring_comet, ships=["corsair", "longbow"]),
    ]),
    Chapter("Level 2", "Rust and Anvil", [
        Mission("rust", "Battle of Rust", "Hostile ships are circling Rust. Take off and destroy all five. The hangar here fixes and "
                "refills your ship.", "fort",
                [shoot_down("Hostile ships", 5)], None, send("raider", (1, 2, 2), 5.0), ships=["corsair"]),
        Mission("siege", "Battle of Anvil", "They come from a base on Anvil, the planet next door. Destroy its three buildings. Rail guns "
                "shoot from far away, so keep changing course, or sneak in low behind the planet.", "fort",
                [Goal(lambda w: f"Destroy the base on Anvil: {3 - len(w.fort.buildings)} of 3 buildings", lambda w: not w.fort.buildings,
                      lambda w: w.fort.nearest(w))], ships=["corsair", "longbow"]),
        Mission("mothership", "The mothership", "A huge warship has come to Rust. Shoot down its missiles, laser the two "
                "field generators at its edges, then break through to the command module.", "fort",
                [Goal(lambda w: "Destroy the mothership", lambda w: w.boss.craft(w) is None, boss_place)],
                meet_mothership, ships=["corsair"]),
    ]),
    Chapter("Level 3", "The desert", [
        Mission("saucers", "They came from space", "Destroy six flying saucers. Their beams throw rocks and drag you in. A tractor beam of "
                "your own can throw rocks back.", "desert",
                [shoot_down("Flying saucers", 6)], None, send("saucer", (1, 1, 2, 2), 4.0), ships=["corsair", "whaler"]),
        Mission("whale", "Whale rider", "Something enormous has come, and it eats ships. Harpoon it and ride it until "
                "it gives in. Then steer it with the mouse and feed it saucers.", "desert",
                [Goal(whale_state, lambda w: w.whale.tamed or w.whale.dead, lambda w: w.whale.body[0].pos),
                 Goal(hunt_state, lambda w: w.whale.eaten >= PREY or w.whale.dead, whale_prey)], bring_whale, ships=["whaler", "longbow"]),
        Mission("bug", "Under the dunes", "A giant ant lion lives in Sahra, the desert planet, and hurls boulders from its pits. "
                "Shoot its head, and stay away from the ground: its bite is deadly.", "desert",
                [Goal(bug_state, lambda w: w.bug.dead,
                      lambda w: w.bug.planet.pos if w.player and w.bug.far(w.player) else w.bug.head if w.bug.out else None)],
                bring_bug, ships=["corsair", "longbow"]),
    ]),
    Chapter("Level 4", "Black holes", [
        Mission("flyby", "Close pass", "Two black holes circle each other. Swing past one of them, close enough to feel it, and come back "
                "out. Your clock runs slow down there.", "twins",
                [Goal(lambda w: f"Get within {CLOSE:.0f} of a black hole's centre ({nearest_hole(w)[0]:.0f} now)",
                      lambda w: nearest_hole(w)[0] < CLOSE, lambda w: nearest_hole(w)[1]),
                 Goal(lambda w: f"Get {CLEAR:,.0f} away from the middle ({middle(w):.0f} now)", lambda w: middle(w) > CLEAR)],
                ships=["scout", "two-stage"]),
        Mission("needle", "Thread the needle", "Now fly between the two holes and get away. Brown "
                "circles show where they will be when you arrive.", "twins",
                [Goal(lambda w: f"Fly between the black holes ({middle(w):.0f} from the middle)", lambda w: w.threaded > w.mission.threads,
                      lambda w: np.zeros(2)),
                 Goal(lambda w: f"Get {CLEAR:,.0f} away from the middle ({middle(w):.0f} now)", lambda w: middle(w) > CLEAR)],
                ships=["scout", "two-stage"]),
        Mission("kraken", "The hungry dark", "The two holes have become one, and something lives in it. Cut off all six of its arms before "
                "they drag you in. It will not like that, so be ready to run.", "kraken",
                [Goal(lambda w: f"Cut off its arms: {w.kraken.cut} of 6", lambda w: w.kraken.phase != "arms", nearest_arm),
                 Goal(lambda w: "Get away from the hole! It is growing", lambda w: w.kraken.phase != "swell"),
                 Goal(thrown, lambda w: w.kraken.phase in ("man", "judged", "dead")),
                 Goal(lambda w: "Shoot him, or just fly into him", lambda w: w.kraken.phase in ("judged", "dead"), lambda w: w.kraken.eye.pos)],
                stay_cut, ships=["corsair", "longbow"]),
    ]),
]
MISSIONS = [m for chapter in CHAPTERS for m in chapter.missions]

# Not part of the campaign. They are flown from the sandbox.
EXTRA = [
    Mission("hole", "Event horizon", "Dive close to a black hole and come back out. It grows with everything "
            "that falls in, so do not wait around.", "hole",
            [Goal(lambda w: f"Get within 300 of the black hole's centre ({distance(w, w.bodies[0]):.0f} now)",
                  lambda w: distance(w, w.bodies[0]) < 300, lambda w: w.bodies[0].pos),
             Goal(lambda w: f"Escape to a distance of 650 ({distance(w, w.bodies[0]):.0f} now)",
                  lambda w: distance(w, w.bodies[0]) > 650)], ships=["scout", "two-stage"]),
    Mission("hopper", "Planet hopper", "Stand on four other tiny planets. The hover key makes "
            "landing easy, and landing refuels you.", "pocket",
            [Goal(lambda w: f"Planets visited: {hopped(w)} of 4", lambda w: hopped(w) >= 4)], ships=["scout"]),
    Mission("giant", "Heavy world", "Reach orbit around Colossus, a huge planet with crushing gravity. Weak ships cannot even "
            "lift off, so bring thrust and fuel.", "giant", [Goal(climbing, in_orbit)], ships=["whaler", "longbow"]),
    Mission("stars", "Another sun", "Cross the gulf to another solar system and land on Haven. Warp there: press T, open the map with Tab "
            "and click where to go.", "stars",
            [Goal(lambda w: "Reach the other sun, Cobalt", lambda w: distance(w, body(w, "Cobalt")) < 12000, lambda w: body(w, "Cobalt").pos),
             land("Haven", "Land on Haven")], ships=["voyager"]),
    Mission("farm", "Cattle rustlers", "Flying saucers are stealing cows and people from the ground. Drive after them by car and shoot them "
            "down. Whoever is on board floats back to safety.", "farm",
            [Goal(farm_state, lambda w: kills(w) >= 4, nearest_enemy)], None, send_rustlers, ships=["buggy"]),
]


def chapter(mission):
    """The level of the campaign a mission belongs to, or None."""
    return next((c for c in CHAPTERS if mission in c.missions), None)


def label(mission):
    level = chapter(mission)
    return f"{level.name}, mission {level.missions.index(mission) + 1}" if level else "Extra mission"


def follows(mission):
    """The next mission of the same level, or None if it was the last."""
    level = chapter(mission)
    rest = level.missions[level.missions.index(mission) + 1:] if level else []
    return rest[0] if rest else None


def after(mission):
    """The next mission, or the same one if it is the last."""
    line = MISSIONS if mission in MISSIONS else EXTRA
    return line[min(line.index(mission) + 1, len(line) - 1)]


def completed():
    try:
        return set((parts.SAVE_DIR / DONE_FILE).read_text().split())
    except OSError:
        return set()


def complete(mission):
    parts.SAVE_DIR.mkdir(exist_ok=True)
    (parts.SAVE_DIR / DONE_FILE).write_text("\n".join(sorted(completed() | {mission.key})) + "\n")
