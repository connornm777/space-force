"""Physics checks. Run with: python -m pytest"""
import math
import random

import numpy as np
import pytest

from craft import MAX_COMPRESSION, Craft, full_thrust_stress
from parts import Design, Part
import hostiles
import missiles
import radar
import sound
import weapons
from world import DT, HOLE_GROWTH, Asteroid, World


def run(world, seconds, keys=(), turn=None):
    for _ in range(int(seconds / DT)):
        world.hold(set(keys), turn)
        world.step()


def empty_space(craft):
    """A world with no gravity and nothing in it but this craft."""
    w = World(Design().flight_parts())
    w.gravity = lambda points: np.zeros_like(points)
    for body in w.bodies:
        body.surface_gravity = 0.0
    w.hostile_wait = math.inf
    w.populate = lambda: None
    craft.pos = np.array([26000.0, 5000.0])
    w.crafts, w.player = [craft], craft
    return w


def altitude(w):
    return np.hypot(*(w.player.pos - w.home.pos)) - w.home.radius


def test_stack_load_matches_hand_calculation():
    # engine pushing two tanks: each weld carries what is needed to accelerate the mass above it
    parts = [Part("tank", 0, 2), Part("tank", 0, 1), Part("thruster", 0, 0, on=True)]
    c = Craft(parts, (0, 0))
    load = c.weld_loads(c.engine_forces(0), np.zeros(3))
    acc = 260 / c.mass
    expected = {(1, 0): 4.5 * acc, (2, 1): 9.0 * acc}
    for joint, got in zip(c.joints, load):
        assert got == pytest.approx(expected[joint] / MAX_COMPRESSION)


def test_cross_brace_loop_shares_load():
    parts = [Part("strut", x, y) for x in (0, 1) for y in (0, 1)]
    c = Craft(parts, (0, 0))
    F = np.array([(0, 100.0) if p.y == 0 else (0, 0) for p in parts])
    by_joint = dict(zip(c.joints, c.weld_loads(F, np.zeros(4))))
    uprights = [v for (a, b), v in by_joint.items() if parts[a].x == parts[b].x]
    assert uprights[0] == pytest.approx(uprights[1])


def test_long_arm_with_engine_breaks_and_brace_helps():
    bare = [Part("command", 0, 0)] + [Part("tank", x, 0) for x in range(1, 8)] + [Part("thruster", 8, 0, keys=["w"])]
    _, stress = full_thrust_stress(bare)
    assert stress.max() > 1
    braced = bare + [Part("strut", x, 1) for x in range(0, 9)]
    _, stress2 = full_thrust_stress(braced)
    assert stress2.max() < stress.max()


@pytest.mark.parametrize("name", ["scout", "two-stage", "heavy-lifter"])
def test_starter_ships_stand_fly_and_hold_together(name):
    w = World(Design.load(name).flight_parts())
    n = len(w.player.parts)
    run(w, 5)
    assert abs(altitude(w)) < 12 and abs(w.player.angle) < 0.02 and w.player.landed
    if name == "heavy-lifter":
        w.press("space")
    run(w, 6, "w")
    assert altitude(w) > 50
    assert len(w.player.parts) == n


def test_blocked_engine_and_stage_separation():
    w = World(Design.load("two-stage").flight_parts())
    run(w, 2, "w")
    engines = sorted((p for p in w.player.parts if p.kind == "thruster"), key=lambda p: p.y)
    assert engines[0].firing and not engines[1].firing
    upper_fuel = sum(p.fuel for p in w.player.parts if p.kind == "tank" and p.y > -4)
    assert upper_fuel == pytest.approx(8)          # fuel does not cross the separator
    w.press("x")
    assert len(w.crafts) == 2 and engines[0] not in w.player.parts
    run(w, 1, "w")
    assert engines[1].firing


def test_splitting_conserves_momentum():
    c = Craft(Design.load("two-stage").flight_parts(), (10, 20), 0.7, (3, -4), 0.5)
    pieces = c.pieces((), [k for k, (a, b) in enumerate(c.joints)
                           if {c.parts[a].y, c.parts[b].y} == {-3, -4}])
    assert len(pieces) == 2
    np.testing.assert_allclose(sum(p.mass * p.vel for p in pieces), c.mass * c.vel)
    np.testing.assert_allclose(sum(p.mass * p.pos for p in pieces), c.mass * c.pos)


def test_spinning_too_fast_tears_ship_apart():
    parts = [Part("command", 0, 0)] + [Part("tank", 0, -y) for y in range(1, 9)]
    calm, wild = (Craft([Part(p.kind, p.x, p.y) for p in parts], (0, 0), spin=s) for s in (0.5, 8))
    for craft, survives in ((calm, True), (wild, False)):
        w = empty_space(craft)
        run(w, 0.1)
        assert (len(w.crafts) == 1) == survives


@pytest.mark.parametrize("speed,survives", [(2, True), (60, False)])
def test_landing(speed, survives):
    w = World(Design.load("scout").flight_parts())
    w.player.pos = w.player.pos + (0, 1)
    w.player.vel = np.array([0.0, -speed])
    n = len(w.player.parts)
    run(w, 3)
    assert (w.player is not None and len(w.player.parts) == n) == survives


def total_spin(c):
    return c.spin * c.inertia + c.command.wheel


def test_spin_carries_on_when_you_let_go_and_down_stops_it():
    w = empty_space(Craft([Part("command", 0, 0), Part("armor", 0, 1), Part("armor", 0, -1)], (0, 0)))
    c = w.player
    run(w, 0.5, turn=1)
    spin = c.spin
    assert spin > 0.5 and total_spin(c) == pytest.approx(0, abs=1e-6)     # the wheel took the other half
    run(w, 5, turn=None)
    assert c.spin == pytest.approx(spin)
    run(w, 3, turn=0)
    assert c.spin == pytest.approx(0, abs=1e-6) and c.command.wheel == pytest.approx(0, abs=1e-6)


def test_wheel_fills_up_so_big_ships_need_thrusters():
    big = [Part("command", 0, 0)] + [Part("armor", 0, y) for y in range(-9, 0)]
    w = empty_space(Craft(big, (0, 0)))
    run(w, 10, turn=1)
    assert abs(w.player.command.wheel) == pytest.approx(150)
    slow = w.player.spin
    w = empty_space(Craft(big + [Part("tank", 0, 1), Part("side", 1, 1, 3), Part("side", -1, -9, 1)], (0, 0)))
    run(w, 10, turn=1)
    assert w.player.spin > 2 * slow


def test_side_thrusters_use_a_quarter_of_the_fuel():
    used = {}
    for kind in ("rcs", "side"):
        c = Craft([Part("command", 0, 0), Part("tank", 0, -1), Part(kind, 1, 0, 3, on=True)], (0, 0))
        push = np.abs(c.engine_forces(0.5)).sum()
        used[kind] = (4 - c.parts[1].fuel) / push
    assert used["side"] == pytest.approx(used["rcs"] / 4)


def test_breaking_up_conserves_angular_momentum():
    c = Craft(Design.load("two-stage").flight_parts(), (10, 20), 0.7, (3, -4), 0.5)
    pieces = c.pieces((), range(0, len(c.joints), 3))
    def about_origin(p):
        return p.spin * p.inertia + p.mass * (p.pos[0] * p.vel[1] - p.pos[1] * p.vel[0])
    assert len(pieces) > 1
    assert sum(map(about_origin, pieces)) == pytest.approx(about_origin(c))


def test_orbit_start_stays_in_orbit():
    w = World(Design.load("scout").flight_parts(), "orbit")
    w.populate = lambda: None
    w.hostile_wait = math.inf
    start = altitude(w)
    run(w, 60)
    assert altitude(w) == pytest.approx(start, rel=0.02)


def test_designs_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr("parts.SAVE_DIR", tmp_path)
    d = Design.load("scout")
    d.name = "copy"
    d.save()
    again = Design.load("copy")
    assert {c: (p.kind, p.rot, p.keys) for c, p in d.parts.items()} == \
           {c: (p.kind, p.rot, p.keys) for c, p in again.parts.items()}


def quiet_hole_level(name="scout"):
    w = World(Design.load(name).flight_parts(), "hole")
    w.populate = lambda: None
    w.asteroids = []
    w.hostile_wait = math.inf
    return w, w.bodies[0]


def test_radar_echo_takes_the_round_trip():
    w = empty_space(Craft(Design().flight_parts(), (0, 0)))
    w.asteroids = [Asteroid(w.player.pos + (400, 0), (0, 0), 4)]
    w.press("r")
    there_and_back = 2 * 400 / radar.SPEED
    run(w, there_and_back - 0.1)
    assert not w.radar.blips
    run(w, 0.2)
    assert len(w.radar.blips) == 1
    np.testing.assert_allclose(w.radar.blips[0][0], w.asteroids[0].pos)


def test_planets_echo_and_hide_things_but_black_holes_are_silent():
    w = World(Design.load("scout").flight_parts(), "orbit")
    w.populate = lambda: None
    w.asteroids = []
    w.press("r")
    run(w, 3)
    assert len(w.radar.blips) > 10
    assert radar.hides(w.home, w.home.pos + (0, 850), w.home.pos - (0, 850))

    w, hole = quiet_hole_level()
    w.player.pos = hole.pos + (0, 400.0)
    w.press("r")
    run(w, 2.5)
    assert not w.radar.blips and not w.radar.echoes


def test_hole_grows_with_what_it_eats():
    w, hole = quiet_hole_level()
    before, light = hole.radius, hole.light_speed
    rock = Asteroid(hole.pos + (hole.radius + 40, 0), (0, 0), 6)
    w.asteroids = [rock]
    run(w, 5)
    assert not w.asteroids
    assert hole.radius == pytest.approx(before + rock.mass * HOLE_GROWTH)
    assert hole.light_speed == pytest.approx(light)      # mass and radius grew together


def test_orbits_are_stable_far_out_and_not_inside_three_radii():
    for factor, falls in ((11, False), (2.6, True)):
        w, hole = quiet_hole_level()
        r = factor * hole.radius
        rock = Asteroid(hole.pos + (r, 0), (0, 0.99 * hole.orbit_speed(r)), 3)
        w.asteroids = [rock]
        run(w, 60)
        assert (rock not in w.asteroids) == falls


def test_time_runs_faster_far_away_as_seen_from_near_the_hole():
    w, hole = quiet_hole_level()
    w.player.pos = hole.pos + (0, 1.5 * hole.radius)
    assert w.clock_ratio(w.player.pos) == pytest.approx(1)
    assert w.clock_ratio(hole.pos + (3000.0, 0)) > 1.6


def test_ship_falling_in_is_torn_up_and_lost():
    w, hole = quiet_hole_level("two-stage")
    start = hole.radius
    w.player.pos = hole.pos + (0, 300.0)
    w.player.vel = np.zeros(2)
    most = 0
    for _ in range(600):
        w.step()
        most = max(most, len(w.crafts))
    assert w.player is None and hole.radius > start and most > 1


def test_orbit_start_in_hole_level_is_safe():
    w, hole = quiet_hole_level()
    n = len(w.player.parts)
    run(w, 90)
    assert len(w.player.parts) == n
    assert np.hypot(*w.player.pos) == pytest.approx(700, rel=0.03)


# ---------------------------------------------------------------- weapons, power, hostiles

def armed(*extra):
    """A lone ship in empty space with a battery and the given parts around it."""
    return empty_space(Craft([Part("command", 0, 0, keys=["r"]), Part("battery", 0, -1), *extra], (0, 0)))


def seconds_to_split(radius):
    w = armed(Part("laser", 0, 1, keys=["l"]), *[Part("battery", x, -1) for x in (1, 2, -1, -2)])
    rock = Asteroid(w.player.pos + (60, 0), (0, 0), radius)
    w.asteroids = [rock]
    for n in range(1200):
        w.hold({"l"}, 0, rock.pos)
        w.step()
        if rock not in w.asteroids:
            return n * DT


def test_laser_hits_where_it_points_and_big_rocks_take_longer():
    small, big = seconds_to_split(2), seconds_to_split(6)
    assert 0.2 < small < 1 and big > 5 * small


def test_laser_fires_on_click_and_needs_charge():
    w = armed(Part("laser", 0, 1))
    w.hold(set(), 0, w.player.pos + (50, 0), trigger=True)
    w.step()
    assert len(w.beams) == 1 and w.player.charge() < 100
    w.player.batteries[0].charge = 0
    w.player.recharge = lambda amount: None
    w.step()
    assert not w.beams


def test_ion_thruster_uses_charge_not_fuel():
    w = armed(Part("ion", 0, -2, keys=["i"]))
    run(w, 5, {"i"})
    assert w.player.vel[1] > 10 and w.player.charge() < 90


def test_gun_recoil_and_range():
    w = armed(Part("gun", 0, 1, keys=["f"]))
    run(w, 0.1, {"f"})
    assert w.player.vel[1] < -0.3
    shot = w.bullets[0]
    start = shot.pos.copy()
    run(w, 6)
    assert shot in w.bullets and np.hypot(*(shot.pos - start)) > 700


def shot_at_shielded_ship(miss_by, on=True, hostile=True):
    """Fire one bullet past the ship's middle at this distance. Returns the ship's world and the bullet."""
    w = armed(Part("field", 0, 1, keys=["g"]), Part("armor", 1, 0), Part("armor", -1, 0))
    if on:
        w.press("g")
    bullet = weapons.Bullet(w.player.pos + (miss_by, 60.0), np.array([0, -weapons.BULLET_SPEED]), hostile)
    w.bullets = [bullet]
    run(w, 1.5)
    return w, bullet


def test_force_field_turns_glancing_shots_but_not_direct_ones():
    w, bullet = shot_at_shielded_ship(1.2)
    assert bullet in w.bullets and all(p.damage == 0 for p in w.player.parts)
    w, bullet = shot_at_shielded_ship(1.2, on=False)
    assert bullet not in w.bullets                       # the same shot hits without the field
    w, bullet = shot_at_shielded_ship(0.1)
    assert bullet not in w.bullets and any(p.damage > 0 for p in w.player.parts)


def test_force_field_toggles_stays_on_and_drains_the_battery():
    w = armed(Part("field", 0, 1, keys=["g"]), Part("gun", 1, 0, keys=["f"]))
    w.press("g")
    run(w, 3)
    assert w.player.field_hits is not None and w.player.charge() == pytest.approx(100 - 3 * 3, abs=1)
    run(w, 0.1, {"f"})
    np.testing.assert_allclose(np.hypot(*(w.bullets[0].vel - w.player.vel)), weapons.BULLET_SPEED, rtol=0.05)
    w.press("g")
    run(w, 0.1)
    assert w.player.field_hits is None
    w.press("g")
    w.player.batteries[0].charge = 0.1
    run(w, 1)
    assert not any(p.on for p in w.player.parts if p.kind == "field")


def test_force_field_pushes_a_drifting_rock_back_and_conserves_momentum():
    w = armed(Part("field", 0, 1, keys=["g"]))
    w.press("g")
    rock = Asteroid(w.player.pos + (0, 40.0), (0, -10), 4)
    w.asteroids = [rock]
    run(w, 4)
    assert rock.vel[1] > 0 or w.player.vel[1] < rock.vel[1]
    assert len(w.player.parts) == 3
    assert rock.mass * rock.vel[1] + w.player.mass * w.player.vel[1] == pytest.approx(-10 * rock.mass)


def test_three_hits_destroy_a_part_but_armor_lasts():
    w = armed(Part("tank", 1, 0), Part("armor", -1, 0))
    for _ in range(3):
        w.hurt(w.player, [p.kind for p in w.player.parts].index("armor"), 0.34)
        w.hurt(w.player, [p.kind for p in w.player.parts].index("tank"), 0.34)
    kinds = [p.kind for p in w.player.parts]
    assert "tank" not in kinds and "armor" in kinds


@pytest.mark.parametrize("name", ["raider", "gunboat"])
def test_hostile_closes_in_and_does_damage(name):
    np.random.seed(1)
    random.seed(1)
    w = empty_space(Craft(Design.load("scout").flight_parts(), (0, 0)))
    foe = hostiles.spawn(w, name)
    n = len(w.player.parts)
    closest = 1e9
    for _ in range(60 * 60):
        w.step()
        if w.player is None or len(w.player.parts) < n:
            break
        closest = min(closest, np.hypot(*(foe.pos - w.player.pos)))
    assert closest < 200
    assert w.player is None or len(w.player.parts) < n


def test_hostile_can_be_shot_down(monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)   # hold it still
    w = armed(Part("gun", 0, 1, keys=["f"]))
    foe = Craft([Part("command", 0, 0), Part("tank", 0, -1)], w.player.pos + (0, 40))
    w.crafts.append(foe)
    before = w.score
    run(w, 4, {"f"})
    assert w.score >= before + 100 and not hostiles.enemies(w)


def test_laser_bends_like_light_near_a_hole_and_is_straight_elsewhere():
    w, hole = quiet_hole_level()
    # passing at a distance, light turns by about 2 * horizon / distance; add the next term too
    hole.surface_gravity *= hole.radius / 3
    hole.radius = 3.0
    path = weapons.light_path(w, np.array([-600.0, 90.0]), np.array([1.0, 0.0]))
    a, b = path[1] - path[0], path[-1] - path[-2]
    turned = math.atan2(a[1], a[0]) - math.atan2(b[1], b[0])
    x = 3 / 90
    assert turned == pytest.approx(2 * x + (15 * math.pi / 16) * x ** 2, rel=0.05)

    solar = World(Design().flight_parts())
    assert len(weapons.light_path(solar, solar.home.pos + (0, 900.0), np.array([1.0, 0.0]))) == 2


def test_laser_aimed_too_close_falls_in():
    w, hole = quiet_hole_level("corsair")
    w.hold({"l"}, None, hole.pos + (2.0 * hole.radius, 0))     # a straight line would miss
    w.step()
    end = w.beams[0][0][-1]
    assert np.hypot(*(end - hole.pos)) == pytest.approx(hole.radius, rel=0.02)


# ---------------------------------------------------------------- ammo, turrets, missiles

def test_guns_share_ammo_stores_and_stop_when_empty():
    w = armed(Part("gun", 0, 1, keys=["f"]))
    run(w, 10, {"f"})
    assert w.player.ammo() == 0
    fired = len(w.bullets)
    run(w, 1, {"f"})
    assert len(w.bullets) <= fired
    assert armed(Part("gun", 0, 1), Part("ammo", 1, 0)).player.ammo() == 340


def test_turret_shoots_towards_the_mouse():
    w = armed(Part("turret", 0, 1))
    w.hold(set(), None, w.player.pos + (100.0, -50), trigger=True)
    w.step()
    v = w.bullets[0].vel
    assert math.atan2(v[1], v[0]) == pytest.approx(math.atan2(-51, 100), abs=0.03)


def shoot_missile(w, thing, hold=0.6):
    """Hold M with the mouse on something, then let go."""
    w.press("m")
    for _ in range(int(hold / DT)):
        w.hold({"m"}, None, thing.pos)
        w.step()
    w.release("m")


def test_missile_needs_a_lock_and_fires_one_at_a_time():
    w = armed(Part("missile", 1, 0, keys=["m"]), Part("missile", -1, 0, keys=["m"]), Part("rack", 0, 1))
    rock = Asteroid(w.player.pos + (0, 28.0), (0, 0), 3)
    w.asteroids = [rock]
    assert w.player.missile_count() == 6
    w.press("r")
    run(w, 0.5)
    shoot_missile(w, rock, hold=0.1)
    assert not w.missiles                              # let go too early
    shoot_missile(w, Asteroid(w.player.pos - (0, 25.0), (0, 0), 3))
    assert not w.missiles                              # nothing there
    shoot_missile(w, rock)
    assert len(w.missiles) == 1 and w.player.missile_count() == 5


def test_missile_prefers_ships_over_rocks_under_the_mouse(monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    w = armed(Part("missile", 0, 1, keys=["m"]))
    foe = Craft([Part("command", 0, 0)], w.player.pos + (0, 25))
    w.crafts.append(foe)
    w.asteroids = [Asteroid(foe.pos + (4, 0), (0, 0), 2)]
    w.press("r")
    run(w, 0.5)
    shoot_missile(w, w.asteroids[0])
    assert w.missiles[0].target.token is foe.parts[0]


@pytest.mark.parametrize("place,vel", [((0, 28.0), (0, 0)), ((150.0, 120), (-20, 30)), ((-300.0, -50), (40, 10))])
def test_missile_homes_in_on_a_moving_hostile(monkeypatch, place, vel):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    w = World(Design.load("corsair").flight_parts(), "orbit")
    w.populate = lambda: None
    w.hostile_wait = math.inf
    foe = Craft([Part("command", 0, 0), Part("tank", 0, -1)], w.player.pos + place, 0, w.player.vel + vel)
    w.crafts.append(foe)
    w.press("r")
    run(w, 2.5)
    shoot_missile(w, foe)
    assert len(w.missiles) == 1
    run(w, 8)
    assert not hostiles.enemies(w) and not w.missiles


def test_missile_hits_a_dodging_hostile_ship():
    random.seed(5)
    w = World(Design.load("corsair").flight_parts(), "orbit")
    w.populate = lambda: None
    w.hostile_wait = math.inf
    foe = None
    while foe is None:             # no room if it would start too near the ground
        foe = hostiles.spawn(w, "raider")
    foe.pos = w.player.pos + (180.0, 60)
    parts = len(foe.parts)
    w.press("r")
    run(w, 1.5)
    shoot_missile(w, foe)
    assert len(w.missiles) == 1
    run(w, 6)
    assert not hostiles.enemies(w) or len(hostiles.enemies(w)[0].parts) < parts


def test_missile_gives_up_when_its_target_is_gone():
    w = armed(Part("missile", 0, 1, keys=["m"]))
    rock = Asteroid(w.player.pos + (0, 28.0), (0, 0), 3)
    w.asteroids = [rock]
    w.press("r")
    run(w, 0.5)
    shoot_missile(w, rock)
    w.asteroids = []
    run(w, 1)
    assert w.missiles[0].target is None and not w.missiles[0].burning


# ---------------------------------------------------------------- radar tracks

def test_radar_tracks_what_it_reaches_for_a_while():
    w = armed()
    rock = Asteroid(w.player.pos + (0, 200.0), (0, 0), 4)
    w.asteroids = [rock]
    run(w, 1)
    assert not w.radar.tracks
    w.press("r")
    run(w, 1)
    assert w.radar.tracks[id(rock)].thing is rock
    run(w, radar.TRACK_TIME)
    assert not w.radar.tracks


def test_track_follows_a_ship_that_loses_parts_and_ends_when_it_dies(monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    w = armed()
    w.crafts.append(Craft([Part("command", 0, 0), Part("tank", 0, -1)], w.player.pos + (0, 100.0)))
    w.press("r")
    run(w, 1)
    w.hurt(w.crafts[1], 1, 5)
    run(w, 0.1)
    track, = w.radar.tracks.values()
    assert len(track.thing.parts) == 1 and track.ship
    w.hurt(track.thing, 0, 5)
    run(w, 0.1)
    assert not w.radar.tracks


def tracked_shot(kind, pulse):
    """Fire at a rock crossing in orbit, with the mouse on it. Did it hit?"""
    w = World([Part("command", 0, 0, keys=["r"]), Part(kind, 0, 1, keys=["f"])], "orbit")
    w.populate = lambda: None
    w.hostile_wait = math.inf
    rock = Asteroid(w.player.pos + (-40.0, 170), w.player.vel + (35, 0), 3)
    w.asteroids = [rock]
    if pulse:
        w.press("r")
    run(w, 1)
    for n in range(240):
        w.hold({"f"} if n < 2 else set(), None, rock.pos)
        w.step()
    return rock not in w.asteroids


def test_turret_leads_only_tracked_targets():
    assert tracked_shot("turret", pulse=True)
    assert not tracked_shot("turret", pulse=False)


def test_no_missile_lock_without_a_track():
    w = armed(Part("missile", 0, 1, keys=["m"]))
    rock = Asteroid(w.player.pos + (0, 28.0), (0, 0), 3)
    w.asteroids = [rock]
    shoot_missile(w, rock)
    assert not w.missiles
    w.press("r")
    run(w, 0.5)
    shoot_missile(w, rock)
    assert len(w.missiles) == 1


def test_sounds_are_clean_and_loops_have_no_seam():
    rng = np.random.default_rng(1)
    loops = sound.make_loops(rng)
    for name, wave in {**sound.make_effects(rng), **loops}.items():
        assert np.isfinite(wave).all() and 0.05 < np.abs(wave).max() <= 1, name
    for name, wave in loops.items():
        jump = np.abs(wave[0] - wave[-1]).max()
        assert jump <= 1.5 * np.abs(np.diff(wave, axis=0)).max(), name


def test_every_noise_the_world_makes_has_a_sound():
    import re
    from pathlib import Path
    made = set(sound.make_effects(np.random.default_rng(1)))
    for file in ("world", "weapons", "missiles", "hostiles", "radar"):
        for call in re.findall(r"noise\((.*)", (Path(sound.__file__).parent / f"{file}.py").read_text()):
            if not call.startswith("self"):
                assert set(re.findall(r'"([a-z-]+)"', call)) <= made, call


def test_far_sounds_are_quiet_and_engines_are_heard():
    here = np.zeros(2)
    assert sound.nearness(here, (0, 0)) == 1
    assert sound.nearness(here, (600, 0)) < 0.02
    craft = Craft([Part("command", 0, 1), Part("tank", 0, 0), Part("thruster", 0, -1, keys=["w"])], (0, 0))
    w = empty_space(craft)
    assert sound.flight_loops(w, craft.pos)["engine"] == 0
    run(w, 0.1, ["w"])
    assert sound.flight_loops(w, craft.pos)["engine"] > 0.3


def test_volume_is_remembered_and_mute_keeps_it(tmp_path, monkeypatch):
    monkeypatch.setattr("parts.SAVE_DIR", tmp_path)
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    a = sound.Sound()
    before = a.volume
    assert a.change(sound.pygame.K_F3) and a.change(sound.pygame.K_F2)
    assert a.master == 0
    b = sound.Sound()
    assert b.muted and b.volume == pytest.approx(before - sound.STEP)
    assert "volume" not in Design.names()
