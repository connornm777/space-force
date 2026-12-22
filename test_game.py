"""Physics checks. Run with: python -m pytest"""
import math
import random

import numpy as np
import pytest

from craft import MAX_COMPRESSION, Craft, full_thrust_stress
from parts import Design, Part
import hostiles
import radar
from world import DT, HOLE_GROWTH, Asteroid, World


def run(world, seconds, keys=(), turn=0):
    for _ in range(int(seconds / DT)):
        world.hold(set(keys), turn)
        world.step()


def empty_space(craft):
    """A world with no gravity and nothing in it but this craft."""
    w = World(Design().flight_parts())
    w.gravity = lambda points: np.zeros_like(points)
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


def test_turning_with_gyro_is_safe_and_stops():
    w = empty_space(Craft(Design.load("scout").flight_parts(), (0, 0)))
    run(w, 3, turn=1)
    assert 1.5 < w.player.spin < 2.5
    run(w, 1)
    assert abs(w.player.spin) < 0.01 and len(w.crafts) == 1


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
    return empty_space(Craft([Part("command", 0, 0), Part("battery", 0, -1), *extra], (0, 0)))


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
    assert 0.1 < small < 0.5 and big > 5 * small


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


def test_force_field_pushes_everything_once_and_light_things_more():
    w = armed(Part("field", 0, 1, keys=["g"]))
    light = Asteroid(w.player.pos + (40, 0), (0, 0), 2)
    heavy = Asteroid(w.player.pos - (40, 0), (0, 0), 7)
    w.asteroids = [light, heavy]
    w.press("g")
    run(w, 1)
    assert light.vel[0] > -heavy.vel[0] > 0.3
    assert w.player.charge() < 85 and np.hypot(*w.player.vel) == 0
    w.player.batteries[0].charge = 0
    w.press("g")
    assert not w.fields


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
