"""Missions: a starting point and a list of goals to reach one after the other.

The campaign has five levels of a few missions each. The missions of a level follow each other in the same world.
A mission is won and saved as soon as its goals are reached. Space then leads to the hangar from anywhere."""
import math
import random
from dataclasses import dataclass, field

import numpy as np

import hostiles
import parts
from arrival import Arrival
from base import PAD
from craft import perp
from mothership import Mothership

NEED = 300.0                         # tons of gold to bring home, three whole rocks
DONE_FILE = "missions.txt"           # in the saves folder: the missions completed so far
SAFE_HEIGHT = 150.0                  # an orbit counts if it never gets lower than this
LAP = math.radians(325)              # a trip round Home counts from here on, so the ends need not meet at the hangar
DOWN_SCORE, INTACT_SCORE, PAD_SCORE = 100, 500, 400      # for the landing that ends a mission
LOW = 60.0                           # a ship lost this close to the ground of a planet has crash-landed there
STAND_TIME = 1.5                     # seconds a ship has to rest on the ground to have landed


@dataclass(eq=False)
class Goal:
    text: object                     # function of the world: what to do, with progress
    reached: object                  # function of the world
    target: object = None            # function of the world: a place to point the pilot to, or None
    landing: bool = False            # whether the way the ship came down gets a score

    def __deepcopy__(self, memo):        # never changes, so a copy of the world can share it
        return self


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
    flows: bool = False              # whether the next mission starts by itself, without a visit to the hangar

    def __deepcopy__(self, memo):        # never changes, so a copy of the world can share it
        return self


class Run:
    """A mission being flown."""

    def __init__(self, mission, world):
        self.mission, self.stage, self.wait = mission, 0, 0.0
        self.goals = mission.goals
        self.rested = 0.0            # seconds spent standing on the ground
        self.whole = 1               # how many parts the ship had before it came down, see score_landing
        self.landing = None          # what the landing that won the mission was worth, in words
        self.kills_before, self.broken_before = world.kills, world.broken      # the world may be older than the mission
        self.turned, self.bearing = 0.0, None      # how far round Home the ship has flown, see count_lap
        self.threads = getattr(world, "threaded", 0)       # times it had flown between the twin holes before
        world.hostile_wait = math.inf
        if mission.setup:
            mission.setup(world)

    @property
    def done(self):
        return self.stage >= len(self.goals)

    @property
    def goal(self):
        return None if self.done else self.goals[self.stage]

    def update(self, world, dt):
        if world.doom:                   # lost for good
            return
        self.wait -= dt
        craft = world.player
        resting = craft and craft.landed and math.hypot(*craft.vel) < 1
        self.rested = self.rested + dt if resting else 0.0
        if craft and (world.altitude(craft.pos, world.nearest_body(craft.pos)) > craft.radius + LOW or self.whole < len(craft.parts)):
            self.whole = len(craft.parts)
        if self.mission.update and not self.done:
            self.mission.update(world)
        self.check(world)

    def check(self, world):
        """Go on to the next goal if this one is reached."""
        craft = world.player
        if self.done or not (craft or self.goal.landing) or not self.goal.reached(world):
            return
        if self.goal.landing:
            self.score_landing(world)
        self.stage += 1
        world.noise("success" if self.done else "goal", craft.pos if craft else world.wreck[0])
        if self.done:
            world.peril = None                   # what is left of the comet no longer matters
        else:
            world.events.append("Goal reached")

    def touch_down(self, world):
        """The pilot goes into the hangar without waiting for the landing to count."""
        if not self.done and self.goal.landing and world.at_base():
            self.rested = math.inf
            self.check(world)

    def score_landing(self, world):
        """More for a ship in one piece, and for the landing pad."""
        craft, base = world.player, world.base
        spot = craft.pos if craft else world.wreck[0]
        intact = min(1.0, sum(1 - p.damage for p in craft.parts) / self.whole) if craft else 0.0
        on_pad = math.hypot(*(spot - base.pos)) < PAD
        points = DOWN_SCORE + round(INTACT_SCORE * intact) + PAD_SCORE * on_pad
        world.score += points
        self.landing = (f"{'Landing' if intact > 0.5 else 'Crash landing'}: {points:,} points. Ship {intact:.0%} intact, "
                        + ("on the landing pad" if on_pad else "away from the landing pad"))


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


def kills(world):
    """Hostile ships destroyed since the mission began."""
    return world.kills - world.mission.kills_before


def broken(world):
    return world.broken - world.mission.broken_before


def to_base(world):
    return world.base.pos


def works(craft):
    """Whether this can still fly or drive."""
    return craft is not None and craft.command is not None and any(p.type.thrust or p.kind == "wheel" for p in craft.parts)


def down(world):
    """Whether the ship has come down on the planet that the hangar is on, in one piece or not."""
    planet, craft = world.base and world.base.body, world.player
    if planet is None:
        return False
    if craft:
        return world.mission.rested > STAND_TIME and world.nearest_body(craft.pos) is planet
    return world.wreck is not None and world.altitude(world.wreck[0], planet) < world.wreck[1] + LOW


def on_pad(world):
    return world.at_base() and world.mission.rested > STAND_TIME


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


def sweep_rocks(world):
    """Once enough are broken, the others over Home go too, so that the way up is free. The ones in sight stay."""
    home = world.home
    world.asteroids = [a for a in world.asteroids if world.away(a.pos) < 250 or math.hypot(*(a.pos - home.pos)) > home.radius + 600]


def world_module():
    import world                     # it imports this module, so not at the top
    return world


def count_lap(world):
    """Add up how far round Home the ship has flown. Touching the ground on the way does no harm, but a
    ship that rests at the hangar too early starts again."""
    run, craft = world.mission, world.player
    if craft is None or run.stage:
        return
    if run.rested > STAND_TIME and world.at_base():
        if abs(run.turned) > math.radians(60):
            world.events.append(f"Only {abs(run.turned) / LAP:.0%} of the way round. Try again")
        run.turned, run.bearing = 0.0, None
        return
    rel = craft.pos - world.home.pos
    bearing = math.atan2(rel[1], rel[0])
    if run.bearing is not None:
        run.turned += (bearing - run.bearing + math.pi) % (2 * math.pi) - math.pi
    run.bearing = bearing


def lap_state(world):
    share = min(1.0, abs(world.mission.turned) / LAP)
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


LANDING = math.pi / 2 - 1.05    # where on Roswell the giants stand
SPIDERS, PREY = 8, 4           # spiders to kill in the first insect mission, and to feed to the whale


def raid_state(world):
    raid = world.raid
    if raid.crew and all(g.height > 0 for g in raid.crew):
        return "They are coming down. Get ready"
    return f"Shoot the grays: {raid.shot} of {raid.total}"


def nearest_gray(world):
    return min((g.pos for g in world.raid.crew), key=lambda p: math.hypot(*(p - world.player.pos)), default=None) if world.player else None


def open_mine(world):
    """The spiders come later, the ant lions are always there."""
    world.swarm.most = 0
    world.mine.begin(world)


def gold_state(world):
    mine = world.mine
    held = "Drop it in a bin on Oasis" if mine.carried(world) else "Bring gold asteroids from Sahra to the bins on Oasis"
    return f"{held}: {min(mine.tons, NEED):.0f} of {NEED:.0f} tons"


def gold_place(world):
    """The nearest bin while the ship has gold, otherwise the nearest gold."""
    mine, craft = world.mine, world.player
    if craft is None:
        return None
    places = [mine.place(k)[0] for k in range(len(mine.bins))] if mine.carried(world) else [a.pos for a in mine.rocks(world)]
    return min(places, key=lambda p: math.hypot(*(p - craft.pos)), default=None)


def let_spiders_out(world):
    world.swarm.most = 4


def spider_state(world):
    if world.player and world.bugs[0].far(world.player):
        return "Fly to Sahra, the desert planet"
    return f"Kill the spiders that hop between the rocks: {min(kills(world), SPIDERS)} of {SPIDERS}"


def loose_spider(world):
    """The nearest one that is not on the ship or the whale."""
    found = [s.pos for s in world.swarm.spiders if s.part is None and not s.parasite] if world.player else []
    return min(found, key=lambda p: math.hypot(*(p - world.player.pos)), default=None)


def hunt_state(world):
    whale, itch = world.whale, len(world.swarm.parasites)
    if not whale.saddle:
        return "It is tame now. Harpoon it again to get back on"
    if itch >= 3:
        return f"{itch} spiders on the whale hurt too much for it to eat. Shoot them off"
    return f"Steer it with the mouse and eat spiders: {min(whale.eaten, PREY)} of {PREY}"


def whale_prey(world):
    return loose_spider(world) if world.whale.saddle else world.whale.body[0].pos


def leave_home(world):
    world.base = world.pads[0]
    world.base.place(world.player)


def meet_mothership(world):
    """It comes to Rust, on the far side from the player."""
    rust = body(world, "Rust")
    if world.fort and world.fort.buildings:            # started here, without the siege before it
        world.fort.raze(world)
    rel = world.player.pos - rust.pos if world.player else np.array([0.0, 1.0])
    away = math.atan2(rel[1], rel[0]) + 2.2
    world.boss = Mothership(world, rust, 1200, away)


def meet_giants(world):
    """A little way from the hangar, with a farm in between."""
    from visitors import Giants
    world.boss = Giants(world, world.bodies[0], LANDING)


def giants_state(world):
    boss = world.boss
    saucer = "the giant saucer" if boss.craft(world) else ""
    grays = f"{len(boss.standing)} giant gray{'s' * (len(boss.standing) != 1)}" if boss.standing else ""
    return "Destroy " + " and ".join(filter(None, (grays, saucer)))


def bring_whale(world):
    if world.whale is None:
        world.bring_whale()


def bring_queen(world):
    if world.queen is None:
        world.bring_queen()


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


def feed_state(world):
    if world.merged:
        return "They are one"
    if world.plunge:
        return "They are falling into each other. Get away!"
    return f"Feed asteroids to the black holes: {min(world.fed / world.MEAL, 1):.0%}"


def hole_place(world):
    return None if world.plunge or world.player is None else nearest_hole(world)[1]


def awaken(world):
    """An ordinary hole, until somebody flies into it. He wakes it, see arrival.py."""
    world.sleep()
    world.arrival = Arrival(world)


def thrown(world):
    k = world.kraken
    if not k.left:
        return "That was the last one"
    if world.player and k.gap(world.player) > k.THROW_AT:
        return "It waits for you. Go back towards it"
    return f"Dodge the black holes it throws: {k.left} to come"


def beam_state(world):
    k = world.kraken
    if k.phase == "fade":
        return "It is falling apart"
    if world.player and k.gap(world.player) > 650:
        return "It only peeks out for somebody close. Go back towards it"
    return "Shoot its eye NOW" if k.looking > 0 else "Keep out of its beams, and shoot its eye when it peeks out"


def bite_state(world):
    whale, craft = world.whale, world.player
    if whale is None or whale.saddle:
        return "Steer the whale at the queen with the mouse, and it will bite her"
    if craft and not any(p.kind == "harpoon" for p in craft.parts):
        return "You need the whale to crack her shell, and a harpoon to ride it. Get one at the hangar"
    return "Only the whale can crack her shell. Harpoon it and wind yourself in"


def bite_place(world):
    return world.queen.body[2].pos if world.whale is None or world.whale.saddle else world.whale.body[0].pos


def queen_state(world):
    craft, queen = world.player, world.queen
    if craft and math.hypot(*(craft.pos - queen.body[2].pos)) > 850:
        return "Fly to Sahra. The queen sits on the ground there"
    if craft and queen.openness(craft.pos) < 0.5:
        return "Her shell covers her from above. Go lower and shoot from the side, or land"
    return "Shoot her"


def arm_state(world):
    k = world.kraken
    if k is None:
        return "Somebody else is here"
    count = f"{k.cut} of 6 arms are off"
    if k.weak:
        return f"Shoot the arms now, for {math.ceil(k.weak)} s. {count}"
    return f"{'Shoot its eye' if k.lid > 0.5 else 'Go close to the hole, so that it opens its eye'}. {count}"


def nearest_arm(world):
    arms = [a.joints[0].pos for a in world.kraken.arms if a.alive] if world.kraken else ()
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
                "Land at the hangar for more fuel and ammo.", "pad",
                [Goal(lambda w: f"Break asteroids: {min(broken(w), ROCKS)} of {ROCKS}", lambda w: broken(w) >= ROCKS, nearest_rock)],
                None, scatter_rocks, ships=["scout"]),
        Mission("lap", "Once around", "Take off from Home, fly all the way around it, and land on the pad at the hangar. Speed along the ground is what keeps "
                "you up.", "pad",
                [Goal(lap_state, lambda w: abs(w.mission.turned) >= LAP),
                 Goal(lambda w: "Land on the pad at the hangar. An intact ship scores more", on_pad, to_base, landing=True)], sweep_rocks, count_lap, ships=["scout"]),
        Mission("trip", "To the moon", "Fly to Pebble, the small moon, and land there. The dashed line shows where "
                "you are heading, and the map helps.", "pad",
                [land("Pebble", "Land on Pebble")], ships=["scout", "two-stage"]),
        Mission("comet", "Deep impact", "A comet is falling towards Home. Fly out to meet it before it gets here. Push it aside with "
                "your ship or your weapons, or break it into pieces small enough to burn up.", "pad",
                [Goal(comet_state, lambda w: w.peril.averted, first_piece)], bring_comet, ships=["corsair", "longbow"]),
    ]),
    Chapter("Level 2", "Rust and Anvil", [
        Mission("crossing", "The long way to Rust", "Leave Home behind and fly to Rust, another planet. Get up to speed, coast across, and turn "
                "round to brake before you get there. There is a hangar on Rust too.", "fort",
                [Goal(lambda w: "Come down anywhere on Rust. An intact ship and the landing pad score more", lambda w: w.base is w.pads[1] and down(w),
                      lambda w: w.pads[1].pos, landing=True)],
                leave_home, ships=["scout", "two-stage"]),
        Mission("rust", "Battle of Rust", "The machine people were human once, and they want Rust for themselves. Take off and destroy five of their ships. The hangar here fixes and "
                "refills your ship.", "fort",
                [shoot_down("Hostile ships", 5)], None, send("raider", (1, 2, 2), 5.0), ships=["corsair"]),
        Mission("siege", "Battle of Anvil", "The machines come from a base on Anvil, the planet next door. Destroy its three buildings. Rail guns "
                "shoot from far away, so keep changing course, or sneak in low behind the planet.", "fort",
                [Goal(lambda w: f"Destroy the base on Anvil: {3 - len(w.fort.buildings)} of 3 buildings", lambda w: not w.fort.buildings,
                      lambda w: w.fort.nearest(w))], ships=["corsair", "longbow"]),
        Mission("mothership", "The mothership", "The machine people have sent their biggest ship to Rust. Shoot down its missiles, laser the two "
                "field generators at its edges, then break through to the command module.", "fort",
                [Goal(lambda w: "Destroy the mothership", lambda w: not w.boss.alive(w), boss_place)],
                meet_mothership, ships=["corsair"]),
    ]),
    Chapter("Level 3", "Flying saucers", [
        Mission("shotgun", "Get off my lawn", "Strange lights over a farm on Roswell. You are on foot with a shotgun: A and D walk, W jumps, "
                "and the mouse aims and shoots. Jump over their phaser bolts, then walk to the hangar and get a ship.", "homestead",
                [Goal(raid_state, lambda w: w.raid.shot >= w.raid.total, nearest_gray),
                 Goal(lambda w: "Walk into the hangar", lambda w: w.player.at_door(w.base), lambda w: w.base.pos + 25 * perp(w.base.up))], ships=["any, you leave it behind"]),
        Mission("farm", "Cattle rustlers", "Flying saucers are stealing cows and people from the farms. Protect them: shoot the saucers down, "
                "by car or from the air. Whoever is on board floats back to safety.", "roswell",
                [Goal(farm_state, lambda w: kills(w) >= 4, nearest_enemy)], None, send_rustlers, ships=["buggy", "corsair"]),
        Mission("saucers", "They came from space", "Now they are after you. Destroy six flying saucers. Their beams throw rocks and drag you in, "
                "and some still go for the cows. A tractor beam of your own can throw rocks back.", "roswell",
                [shoot_down("Flying saucers", 6)], None, send("saucer", (1, 1, 2, 2), 4.0), ships=["corsair", "whaler"]),
        Mission("carrier", "Ayyy lmao", "The grays have turned a ray gun on themselves and on one of their saucers, and now they are giants. "
                "Shoot all three in the head, dodge their plasma, and bring down the saucer.", "roswell",
                [Goal(giants_state, lambda w: not w.boss.alive(w), lambda w: w.boss.place(w))],
                meet_giants, ships=["corsair", "longbow"]),
    ]),
    Chapter("Level 4", "The hive", [
        Mission("gold", "Gold rush", "This is what the war with the insects is about: rocks full of gold circle Sahra, their planet. Catch "
                "them with a harpoon or tractor beam and drop them in the bins on the moon Oasis.", "hive",
                [Goal(gold_state, lambda w: w.mine.tons >= NEED - 0.5, gold_place)], open_mine, ships=["whaler"]),
        Mission("spiders", "Eight legs", "Spiders hop between the rocks around Sahra, latch on to ships and cut them to pieces. Kill eight. "
                "Ant lions hurl boulders from the ground, so stay high.", "hive",
                [Goal(spider_state, lambda w: kills(w) >= SPIDERS, lambda w: w.bodies[1].pos if w.player and w.bugs[0].far(w.player) else loose_spider(w))],
                let_spiders_out, ships=["corsair", "longbow"]),
        Mission("whale", "Whale rider", "Something enormous has come, and it eats ships. Harpoon it and ride it until it gives in. Then feed "
                "it spiders, and shoot those that crawl on its skin.", "hive",
                [Goal(whale_state, lambda w: w.whale.tamed or w.whale.dead, lambda w: w.whale.body[0].pos),
                 Goal(hunt_state, lambda w: w.whale.eaten >= PREY or w.whale.dead, whale_prey)], bring_whale, ships=["whaler", "longbow"]),
        Mission("queen", "The queen", "The mother of them all sits on Sahra. Her eggs stick to ships and hatch there. Her shell stops shots "
                "from above, so attack from the side, or land near her. Only the whale can crack it open: harpoon it, ride it, and steer it at her.", "hive",
                [Goal(bite_state, lambda w: w.queen.dead or not w.queen.guarded(w), bite_place),
                 Goal(queen_state, lambda w: w.queen.dead, lambda w: w.queen.body[2].pos)], bring_queen, ships=["corsair", "longbow"]),
    ]),
    Chapter("Level 5", "Black holes", [
        Mission("needle", "Thread the needle", "Two black holes circle each other. Fly between them and get away. Brown "
                "circles show where they will be when you arrive.", "twins",
                [Goal(lambda w: f"Fly between the black holes ({middle(w):.0f} from the middle)", lambda w: w.threaded > w.mission.threads,
                      lambda w: np.zeros(2)),
                 Goal(lambda w: f"Get {CLEAR:,.0f} away from the middle ({middle(w):.0f} now)", lambda w: middle(w) > CLEAR)],
                ships=["scout", "two-stage"], flows=True),
        Mission("feed", "Feeding time", "Throw asteroids into the two holes. Every one brings them closer together, until they fall into each "
                "other. A tractor beam or harpoon can throw, or just push. Aim near a hole and it does the rest. Then keep your distance.", "twins",
                [Goal(feed_state, lambda w: w.merged and w.ripple > 2, hole_place)], lambda w: w.feed_them(), ships=["whaler"], flows=True),
        Mission("flyby", "Close pass", "The two holes have become one. Swing past it, close enough to feel it, and come back out. Your clock runs slow "
                "down there. It is only a black hole. Nothing lives in those.", "kraken",
                [Goal(lambda w: f"Get within {CLOSE:.0f} of a black hole's centre ({nearest_hole(w)[0]:.0f} now)",
                      lambda w: nearest_hole(w)[0] < CLOSE, lambda w: nearest_hole(w)[1]),
                 Goal(lambda w: f"Get {CLEAR:,.0f} away from the middle ({middle(w):.0f} now)", lambda w: middle(w) > CLEAR)],
                lambda w: w.sleep(), ships=["scout", "two-stage"], flows=True),
        Mission("kraken", "The hungry dark", "Somebody has moved into the black hole, and it has opened an eye. Shots go through its arms until "
                "you hit that eye, and it only opens when you come close. Then cut off all six. That is only the beginning.", "kraken",
                [Goal(arm_state, lambda w: w.kraken and w.kraken.phase != "arms", nearest_arm),
                 Goal(lambda w: "Get away from the hole! It is growing", lambda w: w.kraken.phase != "swell"),
                 Goal(thrown, lambda w: w.kraken.phase not in ("swell", "throw")),
                 Goal(beam_state, lambda w: w.kraken.phase in ("man", "judged", "dead"), lambda w: w.kraken.hole.pos),
                 Goal(lambda w: "Shoot him, or just fly into him", lambda w: w.kraken.phase in ("judged", "dead"), lambda w: w.kraken.eye.pos)],
                awaken, ships=["corsair", "longbow"]),
    ]),
]
MISSIONS = [m for chapter in CHAPTERS for m in chapter.missions]

def chapter(mission):
    """The level of the campaign a mission belongs to, or None."""
    return next((c for c in CHAPTERS if mission in c.missions), None)


def label(mission):
    level = chapter(mission)
    return f"{level.name}, mission {level.missions.index(mission) + 1}"


def follows(mission):
    """The next mission of the same level, or None if it was the last."""
    level = chapter(mission)
    rest = level.missions[level.missions.index(mission) + 1:] if level else []
    return rest[0] if rest else None


def after(mission):
    """The next mission, or the same one if it is the last."""
    return MISSIONS[min(MISSIONS.index(mission) + 1, len(MISSIONS) - 1)]


def completed():
    try:
        return set((parts.SAVE_DIR / DONE_FILE).read_text().split())
    except OSError:
        return set()


def complete(mission):
    parts.SAVE_DIR.mkdir(exist_ok=True)
    (parts.SAVE_DIR / DONE_FILE).write_text("\n".join(sorted(completed() | {mission.key})) + "\n")
