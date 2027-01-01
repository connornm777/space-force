"""Physics checks. Run with: python -m pytest"""
import copy
import dataclasses
import json
import math
import random
from types import SimpleNamespace

import numpy as np
import pygame
import pytest

from base import Pad
from computer import SIDES, Computer
from controls import Controls
from craft import MAX_COMPRESSION, Craft, cross, full_thrust_stress, perp
from editor import Editor
import flight
from flight import Flight
from parts import Design, Part
import fort
import harpoon
import hostiles
import intro
import levels
import lightning
import air
import archangel
import arrival
import career
import comet
import doom
import bug
import queen
import spiders
import kraken
import mining
import missiles
import onfoot
import missions
import music
import parts
import radar
import rail
import ui
import saucers
import sights
import sound
import tractor
import visitors
import twins
import droplet
import ending
import warp
import weapons
import whale
from world import DT, HOLE_GROWTH, Asteroid, World


def run(world, seconds, keys=(), turn=None, aim=None, fire=None, push=(0.0, 0.0)):
    """Fly for a while. `aim` is where the mouse points, measured from the ship, and `fire` the weapon key it uses."""
    for _ in range(int(seconds / DT)):
        world.hold(set(keys), turn, None if aim is None or world.player is None else world.player.pos + aim, fire, push)
        world.step()


def pilot(world, seconds, stick="", computer=None):
    """Fly with the flight computer, holding down these flight controls (comma separated)."""
    computer = computer or Computer()
    for _ in range(int(seconds / DT)):
        push, turn = computer.fly(world, set(stick.split(",")))
        world.hold(set(), turn, push=push)
        world.step()
    return computer


@pytest.fixture(autouse=True)
def own_saves(tmp_path, monkeypatch):
    """Tests never read or write the player's saves."""
    monkeypatch.setattr(parts, "SAVE_DIR", tmp_path)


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
    pilot(w, 6, "forward")
    assert altitude(w) > 35
    assert len(w.player.parts) == n


def test_blocked_engine_and_stage_separation():
    w = World(Design.load("two-stage").flight_parts())
    pilot(w, 2, "forward")
    engines = sorted((p for p in w.player.parts if p.kind == "thruster"), key=lambda p: p.y)
    assert engines[0].firing and not engines[1].firing
    upper_fuel = sum(p.fuel for p in w.player.parts if p.kind == "tank" and p.y > -4)
    assert upper_fuel == pytest.approx(8)          # fuel does not cross the separator
    w.press("space")
    assert len(w.crafts) == 2 and engines[0] not in w.player.parts
    pilot(w, 1, "forward")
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
    return c.spin * c.inertia + c.held_spin()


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
    for kind in ("thruster", "side"):
        c = Craft([Part("command", 0, 0), Part("tank", 0, -1), Part(kind, 1, 0, 3, on=True)], (0, 0))
        push = np.abs(c.engine_forces(0.5)).sum()
        used[kind] = (4 - c.parts[1].fuel) / push
    assert used["side"] == pytest.approx(used["thruster"] / 4)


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


def test_time_runs_the_same_everywhere_near_a_hole():
    for level in ("hole", "twins"):
        ways = []
        for near in (1.3, 8.0):
            w = World(Design.load("scout").flight_parts(), level) if level == "hole" else levels.make_world(Design.load("scout").flight_parts(), level)
            w.populate, w.hostile_wait = (lambda: None), math.inf
            hole = w.bodies[0]
            w.player.pos = hole.pos + (0, near * hole.radius)       # how close the pilot is makes no difference to a rock
            rock = Asteroid((1500.0, 0), (0, 20.0), 3)
            w.asteroids = [rock]
            for _ in range(30):
                w.step()
            ways.append(rock.pos)
        assert ways[0] == pytest.approx(ways[1], abs=0.5)
        assert ways[0][1] == pytest.approx(20 * 30 * DT, abs=1)


@pytest.mark.parametrize("weapon", ["1", "4"])
def test_aiming_at_the_eye_of_the_last_boss(weapon):
    """The eye sits exactly at the middle of its hole, and predicting its way once divided by that distance, 0."""
    w = lair()
    eye = w.kraken.pupil
    w.kraken.lid = 1.0
    w.kraken.look(w, DT)
    assert eye in w.asteroids
    sight = sights.Sight()
    w.radar.update(w, DT)
    sight.update(w, "gun" if weapon == "1" else "plasma", weapon, eye.pos, 30.0, DT)
    assert sight.thing is not None and sight.mark is not None
    ghost = radar.Contact(eye)
    w.coast(ghost, DT)
    assert np.isfinite(ghost.pos).all()


def test_a_laser_inside_a_hole_can_be_drawn():
    w, hole = quiet_hole_level()
    for world in (w, levels.make_world(Design.load("scout").flight_parts(), "twins")):
        points = weapons.light_path(world, world.bodies[0].pos + (1.0, 0), np.array([1.0, 0.0]))
        assert len(points) == 2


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
        w.hold(set(), 0, rock.pos, "l")
        w.step()
        if rock not in w.asteroids:
            return n * DT


def test_laser_hits_where_it_points_and_big_rocks_take_longer():
    small, big = seconds_to_split(2), seconds_to_split(6)
    assert 0.2 < small < 1 and big > 5 * small


def test_laser_fires_on_click_and_needs_charge():
    w = armed(Part("laser", 0, 1, keys=["l"]))
    w.hold(set(), 0, w.player.pos + (50, 0), "l")
    w.step()
    assert len(w.beams) == 1 and w.player.charge() < 200
    w.player.batteries[0].charge = 0
    w.player.recharge = lambda amount: None
    w.step()
    assert not w.beams


def test_fuel_lasts():
    c = Craft([Part("command", 0, 0), Part("tank", 0, -1), Part("thruster", 0, -2, on=True)], (0, 0))
    seconds = 0
    while c.parts[1].fuel > 0:
        c.engine_forces(1.0)
        seconds += 1
    assert 45 < seconds < 55


def test_only_solar_panels_and_landing_charge_batteries():
    ship = [Part("command", 0, 0), Part("battery", 0, -1, charge=100.0), Part("ion", 0, -2, keys=["i"])]
    w = empty_space(Craft(copy.deepcopy(ship), (0, 0)))
    run(w, 5)
    assert w.player.charge() == 100
    w = empty_space(Craft(copy.deepcopy(ship) + [Part("solar", 0, 1)], (0, 0)))
    run(w, 5)
    assert w.player.charge() == pytest.approx(120, abs=1)
    run(w, 40, {"i"})                                    # one panel keeps one ion thruster going
    assert w.player.charge() == pytest.approx(120, abs=1)
    w = World(copy.deepcopy(ship), "pad")
    run(w, 3)
    assert w.player.charge() > 150


def test_old_small_thrusters_become_side_thrusters(tmp_path):
    row = {"kind": "rcs", "x": 1, "y": 0, "rot": 2, "toggle": False, "layout": 5}
    (tmp_path / "old.json").write_text(json.dumps([{**row, "kind": "command", "x": 0, "keys": []},
                                                   {**row, "keys": [], "manual": False},
                                                   {**row, "x": -1, "keys": ["g"], "manual": True}]))
    parts = Design.load("old", tmp_path).flight_parts()
    assert [(p.kind, p.keys) for p in parts[1:]] == [("side", []), ("side", ["g"])]


def test_ion_thruster_uses_charge_not_fuel():
    w = armed(Part("ion", 0, -2, keys=["i"]))
    w.player.recharge = lambda amount: None
    run(w, 5, {"i"})
    assert w.player.vel[1] > 10 and w.player.charge() < 190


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
    assert w.player.field_hits is not None and w.player.charge() == pytest.approx(200 - 3 * 8, abs=1)
    run(w, 0.1, fire="f", aim=(50, 0))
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
    run(w, 4, fire="f", aim=(0, 40))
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
    way = hole.pos + (2.0 * hole.radius, 0) - w.player.pos
    w.player.angle = math.atan2(way[1], way[0]) - math.pi / 2       # so its own hull is not in the way
    w.hold(set(), None, hole.pos + (2.0 * hole.radius, 0), "2")     # a straight line would miss
    w.step()
    end = w.beams[0][0][-1]
    assert np.hypot(*(end - hole.pos)) == pytest.approx(hole.radius, rel=0.02)


# ---------------------------------------------------------------- guns, bombs, sight

def test_gun_recoil_and_range():
    w = armed(Part("gun", 0, 1, keys=["f"]))
    run(w, 0.1, fire="f", aim=(0, 50))
    assert w.player.vel[1] < -0.2
    shot = w.bullets[0]
    start = shot.pos.copy()
    run(w, 11)
    assert shot in w.bullets and np.hypot(*(shot.pos - start)) > 2000


def test_guns_share_ammo_stores_and_stop_when_empty():
    w = armed(Part("gun", 0, 1, keys=["f"], ammo=50))
    run(w, 12, fire="f", aim=(0, 50))
    assert w.player.ammo() == 0
    fired = len(w.bullets)
    run(w, 1, fire="f", aim=(0, 50))
    assert len(w.bullets) <= fired
    assert armed(Part("gun", 0, 1), Part("ammo", 1, 0)).player.ammo() == 1150


def test_click_fires_only_the_chosen_group():
    for key, shots, beams in (("f", 1, 0), ("l", 0, 1), ("x", 1, 1), (None, 0, 0)):
        w = armed(Part("gun", 1, 0, keys=["f", "x"]), Part("laser", -1, 0, keys=["l", "x"]))
        w.hold(set(), None, w.player.pos + (50.0, 100), key)
        w.step()
        assert (len(w.bullets), len(w.beams)) == (shots, beams)
        for b in w.bullets:
            v = b.vel - w.player.vel
            assert math.atan2(v[1], v[0]) == pytest.approx(math.atan2(100, 49), abs=0.03)


def test_old_designs_open_without_removed_parts(tmp_path, monkeypatch):
    monkeypatch.setattr("parts.SAVE_DIR", tmp_path)
    rows = [{"kind": k, "x": x, "y": 0, "rot": 0, "keys": keys, "toggle": False}
            for x, (k, keys) in enumerate([("command", ["r"]), ("turret", ["t"]), ("bomb", ["b"]), ("missile", ["m"]), ("gun", ["f"])])]
    (tmp_path / "old.json").write_text(json.dumps(rows))
    d = Design.load("old")
    assert [(p.kind, p.keys) for p in d.parts.values()] == \
           [("command", []), ("gun", ["t"]), ("strut", []), ("missile", ["2"]), ("gun", ["1"])]
    assert len(d.connected()) == 5


def shoot_missile(w, thing, hold=0.6, key="v"):
    """Hold the click on something, then let go."""
    for _ in range(int(hold / DT)):
        w.hold(set(), None, thing.pos, key)
        w.step()
    w.hold(set(), None, thing.pos)


def test_missile_needs_a_lock_and_fires_one_at_a_time():
    w = armed(Part("missile", 1, 0, keys=["v"]), Part("missile", -1, 0, keys=["v"]), Part("rack", 0, 1))
    rock = Asteroid(w.player.pos + (0, 28.0), (0, -1.5), 3)
    w.asteroids = [rock]
    assert w.player.missile_count() == 14
    run(w, 0.5)
    shoot_missile(w, rock, hold=0.1)
    assert not w.missiles                              # let go too early
    shoot_missile(w, Asteroid(w.player.pos - (0, 25.0), (0, 0), 3))
    assert not w.missiles                              # nothing there
    shoot_missile(w, rock)
    assert len(w.missiles) == 1 and w.player.missile_count() == 13


def test_missile_prefers_ships_over_rocks_under_the_mouse(monkeypatch):
    monkeypatch.setattr(hostiles, "give_up", lambda *args: None)
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    w = armed(Part("missile", 0, 1, keys=["v"]))
    foe = Craft([Part("command", 0, 0)], w.player.pos + (0, 25))
    w.crafts.append(foe)
    w.asteroids = [Asteroid(foe.pos + (4, 0), (0, 0), 2)]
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
    run(w, 2.5)
    shoot_missile(w, foe, key="3")
    assert len(w.missiles) == 1
    run(w, 14)
    assert not hostiles.enemies(w) and not w.missiles


def test_missile_gives_up_when_its_target_is_gone():
    w = armed(Part("missile", 0, 1, keys=["v"]))
    rock = Asteroid(w.player.pos + (0, 28.0), (0, -1.5), 3)
    w.asteroids = [rock]
    run(w, 0.5)
    shoot_missile(w, rock)
    w.asteroids = []
    run(w, 1)
    assert w.missiles[0].target is None and not w.missiles[0].burning


def test_no_missile_lock_on_what_radar_does_not_see():
    w = armed(Part("missile", 0, 1, keys=["v"]))
    rock = Asteroid(w.player.pos + (0, 28.0), (0, -1.5), 3)
    w.asteroids = [rock]
    w.radar_range = 0
    shoot_missile(w, rock)
    assert not w.missiles
    del w.radar_range
    run(w, 0.5)
    shoot_missile(w, rock)
    assert len(w.missiles) == 1


@pytest.mark.parametrize("kind", ["gun", "laser"])
def test_missile_can_be_shot_down(kind):
    w = armed(Part(kind, 0, 1, keys=["f"]))
    m = missiles.Missile(w.player.pos + (60.0, 0), np.zeros(2), 0.0, None)
    m.age = 1.0
    w.missiles = [m]
    for _ in range(90):
        w.hold(set(), None, m.pos, "f")
        w.step()
    assert not w.missiles and len(w.player.parts) == 3


def test_hostile_ships_shoot_at_missiles_that_get_close():
    random.seed(2)
    w = armed()
    foe = hostiles.spawn(w, "gunboat")
    foe.angle, foe.spin = -math.pi / 2, 0.0                        # nose towards it, so both lasers have a clear line
    m = missiles.Missile(foe.pos + (60.0, 0), foe.vel.copy(), 0.0, None)
    m.age = 1.0
    w.missiles = [m]
    for _ in range(300):
        m.pos = foe.pos + (60.0, 0)                                # it stays that close
        w.step()
    assert not w.missiles and foe in w.crafts


def test_weapon_keys_select_and_the_mouse_fires(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((800, 600))
    silent = SimpleNamespace(play=lambda *a: None, play_from=lambda *a: None, update=lambda *a: None)
    f = Flight(lambda: Design.load("corsair").flight_parts(), "orbit", None, silent)
    w = f.world
    w.populate = lambda: None
    send = lambda kind, **data: f.handle(pygame.event.Event(kind, **data))
    click = lambda down: send(pygame.MOUSEBUTTONDOWN if down else pygame.MOUSEBUTTONUP, button=1, pos=(0, 0))
    send(pygame.KEYDOWN, key=pygame.K_2)
    f.update(DT)
    assert not w.beams and not w.bullets             # choosing does not fire
    click(True)
    f.update(DT)
    assert w.beams and not w.bullets
    send(pygame.KEYDOWN, key=pygame.K_1)
    f.update(DT)
    assert w.bullets and not w.beams
    send(pygame.KEYDOWN, key=pygame.K_3)
    f.update(DT)
    assert w.targeting
    click(False)
    f.update(DT)
    assert not w.targeting and not w.missiles        # nothing was locked
    f.update(DT)
    before = f.shown_zoom
    send(pygame.MOUSEWHEEL, x=0, y=1)
    f.update(DT)
    assert f.shown_zoom > before and f.chosen_weapons() == "3"       # the wheel zooms and leaves the weapons alone


# ---------------------------------------------------------------- radar tracks



def test_track_follows_a_ship_that_loses_parts_and_ends_when_it_dies(monkeypatch):
    monkeypatch.setattr(hostiles, "give_up", lambda *args: None)
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    w = armed()
    w.crafts.append(Craft([Part("command", 0, 0), Part("tank", 0, -1)], w.player.pos + (0, 100.0)))
    run(w, 1)
    w.hurt(w.crafts[1], 1, 5)
    run(w, 0.1)
    track, = w.radar.tracks.values()
    assert len(track.thing.parts) == 1 and track.ship
    w.hurt(track.thing, 0, 5)
    run(w, 0.1)
    assert not w.radar.tracks


@pytest.mark.parametrize("kind", ["gun", "plasma"])
def test_shots_go_where_the_mouse_is_and_do_not_lead(kind):
    w = armed(Part(kind, 0, 1, keys=["1"]))
    rock = Asteroid(w.player.pos + (0, 170.0), (35, 0), 2.5)
    w.asteroids = [rock]
    run(w, 0.1)
    w.hold(set(), None, rock.pos, "1")
    w.step()
    shot = w.bullets[0]
    way = shot.vel - w.player.vel
    assert abs(way[0] / way[1]) < 0.06             # leading it would take 0.09 or more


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
    for file in ("world", "weapons", "missiles", "missions", "mothership", "hostiles", "radar", "rail"):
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
    assert a.change(sound.pygame.K_F3)
    a.set("music", 0.4)
    a.mute()
    assert a.master == 0
    b = sound.Sound()
    assert b.muted and b.volume == pytest.approx(before - sound.STEP) and b.mix == {"music": 0.4, "effects": 1.0, "ambience": 1.0, "levels": 1.0}
    (tmp_path / sound.VOLUME_FILE).write_text("0.5 on")           # from before there was a mix
    c = sound.Sound()
    assert c.volume == 0.5 and not c.muted and c.mix["music"] == 1
    assert "volume" not in Design.names()


# ---------------------------------------------------------------- missions

def find_mission(key):
    return next(m for m in missions.MISSIONS if m.key == key)


def mission(key, ship="scout", place=None):
    """Start a mission, if asked for in the free flight `place` instead of on its own map."""
    m = find_mission(key)
    w = levels.make_world(Design.load(ship).flight_parts(), dataclasses.replace(m, start=place, setup=None) if place else m)
    w.populate = lambda: None
    return w


def fly_down(w, seconds, stage=99):
    """A simple autopilot: stop the sideways speed, fall, then brake for a soft landing."""
    for _ in range(int(seconds / DT)):
        c = w.player
        b = w.nearest_body(c.pos)
        up = c.pos - b.pos
        height = math.hypot(*up)
        up = up / height
        climb = float(c.vel @ up)
        sideways = c.vel - climb * up
        if math.hypot(*sideways) > 1 and height > b.radius + 60:
            push, burn = -sideways, True
        else:
            push, burn = up * 10 - sideways, climb < -max(1.0, min(12.0, 0.2 * (height - b.radius - 4)))
        off = (math.atan2(push[1], push[0]) - math.pi / 2 - c.angle + math.pi) % (2 * math.pi) - math.pi
        w.hold(set(), max(-0.9, min(0.9, 1.5 * off)), push=(0, 1e4) if burn and abs(off) < 0.2 and not c.landed else (0, 0))
        w.step()
        if w.mission.done or w.mission.stage >= stage:
            return


def put_in_orbit(w, name, radius):
    missions.orbit(name, radius)(w)
    w.player.landed = None if not isinstance(w.player.landed, bool) else False


def test_the_moon_mission_is_won_by_landing_on_pebble():
    w = mission("trip")
    run(w, 5)
    assert w.at_base() and w.mission.stage == 0              # still on the pad at Home
    put_in_orbit(w, "Pebble", 400)
    fly_down(w, 180, 1)
    assert w.mission.done and w.player


def test_a_lap_has_some_room_at_the_hangar():
    w = mission("lap")
    run(w, 3)
    assert w.mission.stage == 0
    put_in_orbit(w, "Home", 800)
    lap = 2 * math.pi * 800 / w.home.orbit_speed(800)
    run(w, 0.4 * lap)
    assert 0.35 < abs(w.mission.turned) / (2 * math.pi) < 0.45 and "44%" in w.mission.goal.text(w)
    w.base.place(w.player)
    run(w, 3)                                        # back at the hangar much too early
    assert w.mission.turned == 0 and w.mission.stage == 0
    put_in_orbit(w, "Home", 800)
    run(w, 0.92 * lap)                               # it comes down a little before the place where it took off
    assert w.mission.stage == 1
    w.base.place(w.player)
    run(w, 3)
    assert w.mission.done


def test_touching_the_ground_on_the_way_does_not_undo_a_lap():
    w = mission("lap")
    run(w, 3)
    put_in_orbit(w, "Home", 800)
    run(w, 0.5 * 2 * math.pi * 800 / w.home.orbit_speed(800))
    so_far = abs(w.mission.turned)
    Pad(w.home, -math.pi / 2).place(w.player)
    run(w, 4)
    assert w.player.landed and abs(w.mission.turned) == pytest.approx(so_far, abs=0.3) and w.mission.stage == 0


@pytest.mark.parametrize("stands", (0.0, 3.0))
def test_a_lap_counts_however_soon_the_ship_takes_off_and_is_saved_at_the_hangar(monkeypatch, stands):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import main
    game = main.Game()
    game.editor.career.win(missions.MISSIONS[0])
    game.editor.enter_career()
    build_first(game.editor)
    press = lambda key: game.frame([pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="")], DT)
    press(pygame.K_RETURN)
    f = game.screen
    w = f.world
    for _ in range(int(stands / DT)):
        game.frame([], DT)
    w.populate, w.asteroids = lambda: None, []
    put_in_orbit(w, "Home", 800)
    run(w, 2 * math.pi * 800 / w.home.orbit_speed(800))
    shown = []
    real = flight.text
    monkeypatch.setattr(flight, "text", lambda surf, line, *a, **k: (shown.append(str(line)), real(surf, line, *a, **k))[1])
    game.frame([], DT)
    assert w.mission.stage == 1 and not any("Mission complete" in line for line in shown)        # the pad comes first
    press(pygame.K_SPACE)
    assert game.screen is f
    Pad(w.home, 0.0).place(w.player)
    for _ in range(180):
        game.frame([], DT)
    assert w.player.landed and not w.mission.done                   # on Home, but not on the pad
    w.base.place(w.player)
    shown.clear()
    for _ in range(180):
        game.frame([], DT)
    assert w.mission.done and any("Mission complete" in line for line in shown) and "100% intact, on the landing pad" in w.mission.landing
    press(pygame.K_SPACE)
    assert game.screen is game.editor and "lap" in career.Career().done and game.editor.start.key == "trip"


def arrived(where, lost=False):
    """The flight to Rust, with the ship standing at this angle on it, or shot to pieces there."""
    w = mission("crossing")
    w.populate, w.asteroids = lambda: None, []
    run(w, 1)
    Pad(w.pads[1].body, where).place(w.player)
    before = w.score
    run(w, 0.1)
    if lost:
        w.break_up(w.player, range(len(w.player.parts)), ())
    run(w, 3)
    return w, w.score - before


def test_coming_down_anywhere_on_rust_wins_and_a_better_landing_scores_more():
    away, wreck = arrived(0.0), arrived(0.0, True)
    assert away[0].mission.done and wreck[0].mission.done and wreck[0].player is None
    assert (away[1], wreck[1]) == (600, 100)
    assert "100% intact" in away[0].mission.landing and "Crash landing" in wreck[0].mission.landing


@pytest.mark.parametrize("how", ("flying", "lost"))
def test_a_win_is_saved_in_flight_and_space_leads_to_the_hangar(monkeypatch, how):
    f, screen = campaign_flight(monkeypatch, "rocks")
    gone = []
    f.leave = lambda: gone.append(f.world)
    w = f.world
    w.populate, w.asteroids = lambda: None, []
    put_in_orbit(w, "Home", 800)
    space = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE, mod=0, unicode="")
    f.handle(space)
    assert not gone                                                 # not before the mission is won
    w.broken = 20
    for _ in range(60 * 12):
        f.update(DT)
    assert f.recorded and "rocks" in missions.completed() and w.mission.mission.key == "rocks"      # the next one waits for the hangar
    if how == "lost":
        w.break_up(w.player, range(len(w.player.parts)), ())
        f.update(DT)
    f.draw(screen)
    f.handle(space)
    assert gone == [w] and f.at_hangar and missions.works(w.player)
    f.come_out(f.parts_factory)
    for _ in range(120):
        f.update(DT)
    f.draw(screen)
    assert f.world.mission.mission.key == "lap" and f.world.base.holds(f.world.player)


def test_only_the_hangar_refuels_and_reloads():
    w = World(Design.load("corsair").flight_parts(), "pad")
    w.populate, w.hostile_wait = lambda: None, math.inf
    for p in w.player.parts:
        p.fuel, p.ammo, p.damage = p.fuel / 2, p.ammo // 2, 0.3
    state = lambda: (sum(p.fuel for p in w.player.parts), sum(p.ammo for p in w.player.parts), -sum(p.damage for p in w.player.parts))
    before = state()
    Pad(w.home, 0.0).place(w.player)
    run(w, 4)
    assert w.player.landed and not w.at_base() and state() == pytest.approx(before)
    w.base.place(w.player)
    run(w, 4)
    assert all(now > was for now, was in zip(state(), before))


def test_twenty_rocks_circle_low_over_home():
    w = levels.make_world(Design.load("scout").flight_parts(), find_mission("rocks"))
    run(w, 3)
    low = [a for a in w.asteroids if np.hypot(*(a.pos - w.home.pos)) < w.home.radius + 500]
    assert len(low) >= missions.ROCKS and not hostiles.enemies(w)
    w.broken += 20
    w.step()
    assert w.mission.done


# ---------------------------------------------------------------- the hangar, and missions that follow each other

def campaign_flight(monkeypatch, key, ship="corsair"):
    f, screen = flying(ship, monkeypatch, (900, 300))
    f.start = find_mission(key)
    f.restart()
    f.world.populate = lambda: None
    return f, screen


def win(f):
    f.world.mission.stage = len(f.world.mission.goals)
    f.update(DT)


def test_the_next_mission_of_a_level_starts_in_the_same_world(monkeypatch):
    f, screen = campaign_flight(monkeypatch, "rocks")
    w = f.world
    w.broken = 20
    f.update(DT)
    f.draw(screen)
    assert w.mission.done
    for _ in range(120):
        f.update(DT)
    f.draw(screen)
    assert w.mission.done and w.mission.mission.key == "rocks" and f.at_hangar and f.start.key == "lap"
    f.leave = lambda: None
    f.enter()
    f.come_out(f.parts_factory)
    f.update(DT)
    assert f.world is w and w.mission.mission.key == "lap" and not w.mission.done and not f.recorded
    for key in ("trip", "comet"):
        win(f)
        f.go_on()
        assert f.world is w and w.mission.mission.key == key
    assert w.peril and "Fly out" in w.mission.goal.text(w)
    f.draw(screen)
    win(f)
    f.draw(screen)
    assert f.start.key == "comet" and f.next_wait == 0           # the level is over


def test_every_level_can_be_flown_through(monkeypatch):
    for chapter in missions.CHAPTERS[1:]:
        f, screen = campaign_flight(monkeypatch, chapter.missions[0].key)
        for m in chapter.missions:
            assert f.world.mission.mission is m
            for _ in range(20):
                f.update(DT)
            f.draw(screen)
            assert f.world.player and not f.world.mission.done
            walks, f.leave = f.world.player.walker, lambda: None
            win(f)
            if walks:                                       # the ship builder starts the next one
                f.start = missions.follows(m)
            if missions.follows(m):
                f.go_on()
        assert missions.follows(m) is None


def test_the_last_boss_takes_the_place_of_the_two_holes(monkeypatch):
    f, screen = campaign_flight(monkeypatch, "feed")
    f.world.player.parts[0].damage = 0.3
    parts, w = list(f.world.player.parts), f.world
    win(f)
    f.go_on()
    assert f.world is not w and f.world.kraken is None and f.world.player is w.player and f.flash == 0        # nobody notices
    assert f.world.player.parts == parts and f.world.asteroids == w.asteroids and f.world.base.pos == pytest.approx(w.base.pos)
    f.draw(screen)
    quiet = f.world
    f.update(DT)
    win(f)
    f.go_on()                                                   # the same hole, and now it wakes up
    assert f.world is quiet and f.scene is quiet.arrival and not quiet.kraken
    for n in range(60 * 28):
        f.update(DT)
        if n % 40 == 0:
            f.draw(screen)
    assert quiet.kraken and not quiet.kraken.regrows and quiet.player and f.scene is None and not f.pan.any()


def test_a_black_ship_wakes_the_hole_and_can_be_skipped():
    w = mission("kraken")
    for _ in range(60 * 2):
        w.step()
    assert w.kraken is None and w.arrival.words and not w.mission.done
    run(w, arrival.DROPS - 1.5)
    assert w.arrival.chest is not None and w.arrival.man is None        # first the gold, and then he goes after it
    run(w, arrival.JUMPS - arrival.DROPS)
    assert w.arrival.chest is None and w.arrival.man is not None and not w.arrival.inside
    w.arrival.skip(w)
    w.step()
    assert w.kraken and w.arrival.inside and w.player


def test_the_hole_eats_gold_once_it_has_a_greedy_soul():
    random.seed(1)
    gold = lambda w: [a for a in w.asteroids if a.gold]
    assert not gold(mission("flyby"))
    w = mission("kraken")
    before = gold(w)
    assert len(before) > 10
    run(w, arrival.KNOCKS - 1)
    assert gold(w) == before and w.arrival.lump is not None and w.arrival.soul is None        # it circles in peace until the pirate is inside
    run(w, arrival.ENTERS + 2 - arrival.KNOCKS)
    assert w.arrival.inside and w.arrival.soul
    size = w.bodies[0].radius
    w.player.pos, w.player.vel = np.array([0.0, 1400.0]), np.array([w.bodies[0].orbit_speed(1400.0), 0.0])
    run(w, 40)
    left = gold(w)
    assert sum(a not in left for a in before) > 8 and len(left) > 4        # it keeps eating, and there is always more
    assert w.kraken.phase == "arms" and w.bodies[0].radius < size + 3


def test_the_merged_hole_settles_to_the_size_of_the_next_one():
    w = mission("feed", "whaler")
    w.populate = lambda: None
    w.plunge, w.apart = 0.1, 1.0
    w.bodies[0].feed(twins.MEAL)
    run(w, twins.SETTLE + 1)
    assert w.merged and w.bodies[0].radius == pytest.approx(kraken.HORIZON) and w.bodies[0].surface_gravity == pytest.approx(kraken.SURFACE_GRAVITY)


def test_a_ship_changed_in_the_hangar_comes_out_into_the_same_world(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import main
    game = main.Game()
    game.editor.career.done = set(career.STEPS)                 # everything is unlocked
    game.editor.switch(False)
    press = lambda key: game.frame([pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="")], DT)
    def pick(n):                                                # from the pause menu
        press(pygame.K_ESCAPE)
        game.frame([], DT)
        spot = game.screen.choices.items[n][0].center
        game.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=spot)], DT)
    game.editor.choose(find_mission("rocks"))
    press(pygame.K_RETURN)
    f = game.screen
    f.world.broken = 7
    for _ in range(20):
        game.frame([], DT)
    press(pygame.K_SPACE)
    assert game.screen is game.editor and game.parked is f
    game.editor.go(levels.TEST)                                 # a test flight does not disturb it
    assert game.screen is not f
    pick(-1)
    assert game.screen is game.editor
    game.editor.open("corsair")
    game.editor.choose(find_mission("rocks"))
    press(pygame.K_RETURN)
    w = f.world
    assert game.screen is f and missions.broken(w) == 7 and len(w.player.parts) == len(Design.load("corsair").parts)
    assert w.crafts == [w.player]
    for _ in range(30):
        game.frame([], DT)
    assert w.at_base()
    w.player.pos = w.player.pos + (0, 500.0)
    game.frame([], DT)
    f.world.broken += 5
    press(pygame.K_SPACE)                                       # the hangar is far away
    assert game.screen is f
    press(pygame.K_ESCAPE)
    time = w.time
    game.frame([], DT)
    assert game.screen is f and f.paused and w.time == time
    press(pygame.K_ESCAPE)
    game.frame([], DT)
    assert game.screen is f and not f.paused and w.time > time
    pick(-1)
    assert game.screen is game.editor and game.parked is f      # everything is as it was at the last landing
    press(pygame.K_RETURN)
    assert game.screen is f and f.world is not w and missions.broken(f.world) == 7
    f.restart()
    f.world.player.pos = f.world.player.pos + (0, 500.0)        # never landed at the hangar: from the start
    pick(-1)
    assert game.screen is game.editor and game.parked is None


def test_pause_menu_leads_to_help_and_sound(monkeypatch):
    f, screen = flying("corsair", monkeypatch, (900, 300))
    f.speaker.set_options = lambda on: setattr(f.speaker, "options", on)
    for n, check in ((0, lambda: not f.paused), (1, lambda: f.help), (2, lambda: f.speaker.options)):
        f.pause()
        f.draw(screen)
        f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=f.choices.items[n][0].center))
        assert check()
        f.speaker.set_options(False)
        f.help = False
    w = f.world
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F5))
    assert f.world is not w and not f.paused


def test_landing_at_the_hangar_saves_the_flight_and_losing_the_ship_goes_back_to_it(monkeypatch):
    f, screen = campaign_flight(monkeypatch, "rocks")
    gone = []
    f.leave = lambda: gone.append(f.world)
    def fly(seconds):
        for _ in range(int(seconds * 60)):
            f.update(DT)
    fly(1)
    assert f.saved is None
    f.world.player.pos = f.world.player.pos + (0, 500.0)
    fly(0.1)
    f.world.broken = 9
    f.world.base.place(f.world.player)
    fly(1)
    assert f.saved and any("saved" in m for m, _ in f.messages)
    f.world.broken = 15
    f.world.player.pos = f.world.player.pos + (0, 500.0)
    fly(0.1)
    f.world.break_up(f.world.player, range(len(f.world.player.parts)), ())
    fly(0.1)
    assert f.world.player is None
    f.draw(screen)
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE, mod=0, unicode=""))
    assert gone == [f.world] and f.at_hangar and missions.broken(f.world) == 9
    f.come_out(f.parts_factory)
    fly(1)
    f.draw(screen)
    assert f.world.mission.mission is find_mission("rocks") and not f.world.mission.done


def test_a_win_that_was_saved_is_still_won_after_giving_up_the_next_flight(monkeypatch):
    f, screen = campaign_flight(monkeypatch, "rocks")
    f.leave = lambda: None
    win(f)
    f.docked = False
    f.update(DT)
    assert f.saved.mission.done and f.start.key == "lap"
    f.world.player.pos = f.world.player.pos + (0, 500.0)
    f.next_wait = 0.0
    f.go_on()
    f.give_up()
    assert f.world.mission.done
    f.come_out(f.parts_factory)
    for _ in range(60):
        f.update(DT)
    assert f.world.mission.mission.key == "lap" and f.saved.mission.mission.key == "lap"


def test_station_holds_a_ship_and_fills_it_up():
    w = levels.make_world(Design.load("scout").flight_parts(), "twins")
    w.populate, w.asteroids = lambda: None, []
    tank = next(p for p in w.player.parts if p.kind == "tank")
    tank.fuel = 1.0
    w.player.vel = w.player.vel + (3.0, 0)
    run(w, 20)
    assert w.at_base() and tank.fuel > 3
    w.player.vel = w.player.vel + (0, 20.0)
    run(w, 5)
    assert not w.at_base()


def test_battle_of_rust_sends_five_ships_once_the_player_is_up(monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    w = mission("rust")
    run(w, 8)
    assert not hostiles.ships(w) and "Take off" in w.mission.goal.text(w)
    put_in_orbit(w, "Rust", 900)
    seen, most = set(), 0
    for _ in range(int(60 / DT)):
        w.step()
        foes = hostiles.ships(w)
        most = max(most, len(foes))
        for foe in foes:
            if w.time % 6 < DT:
                w.hurt(foe, foe.parts.index(foe.command), 9)
            seen.add(id(foe.command))
    assert w.mission.done and missions.kills(w) == 5 == len(seen) and most == 2


def test_mothership_fights_holds_its_orbit_and_dies_with_its_core():
    random.seed(1)
    w = mission("mothership", "corsair")
    boss = w.boss.craft(w)
    assert not w.fort.buildings
    out = (boss.pos - w.boss.body.pos) / np.hypot(*(boss.pos - w.boss.body.pos))
    w.player.pos, w.player.vel = boss.pos + out * 450, boss.vel.copy()
    height = np.hypot(*(boss.pos - w.boss.body.pos))
    launched = False
    for _ in range(int(20 / DT)):
        w.step()
        launched |= any(m.hostile for m in w.missiles)
    boss = w.boss.craft(w)
    assert launched and np.hypot(*(boss.pos - w.boss.body.pos)) == pytest.approx(height, rel=0.02)
    assert boss.field_hits is not None and w.boss.hull(w) == 1
    w.hurt(boss, boss.parts.index(w.boss.core), 99)
    run(w, 1)
    assert len(w.crafts) > 2                                 # breaking up
    run(w, 3)
    assert w.mission.done and w.boss.hull(w) == 0 and w.score >= 1000


def test_hostile_missile_homes_on_the_player_and_can_be_shot():
    for shoot in (False, True):
        w = armed(Part("gun", 0, 1, keys=["f"]), Part("tank", 1, 0))
        foe = Craft([Part("command", 0, 0), Part("missile", 0, 1)], w.player.pos + (250.0, 0))
        w.crafts.append(foe)
        w.hostile_wait = math.inf
        missiles.launch(w, foe, 1, radar.Contact(w.player), hostile=True)
        m = w.missiles[0]
        hurt = False
        for _ in range(600):
            gap = m.pos - w.player.pos
            lead = (m.vel - w.player.vel) * np.hypot(*gap) / weapons.BULLET_SPEED
            w.hold(set(), None, m.pos + lead, "f" if shoot and np.hypot(*gap) < 120 else None)
            w.step()
            hurt |= w.player is None or len(w.player.parts) < 4 or any(p.damage for p in w.player.parts)
            if m not in w.missiles or w.player is None:
                break
        assert m not in w.missiles and hurt == (not shoot)


def test_completed_missions_are_remembered_and_lead_to_the_next(tmp_path, monkeypatch):
    monkeypatch.setattr("parts.SAVE_DIR", tmp_path)
    assert missions.completed() == set()
    first = missions.MISSIONS[0]
    missions.complete(first)
    missions.complete(first)
    assert missions.completed() == {"rocks"}
    assert missions.after(first) is missions.MISSIONS[1] and missions.after(missions.MISSIONS[-1]) is missions.MISSIONS[-1]
    assert "missions" not in Design.names()


# ---------------------------------------------------------------- flight computer

SHIPS = ["scout", "two-stage", "heavy-lifter", "corsair", "longbow", "whaler", "voyager"]


def in_space(name, **state):
    return empty_space(Craft(Design.load(name).flight_parts(), (0, 0), **state))


@pytest.mark.parametrize("name", SHIPS)
def test_pushing_goes_straight_without_spinning(name):
    for side, way in SIDES.items():
        w = in_space(name)
        if Computer().able(w, w.player)[side] == 0:
            continue
        pilot(w, 1.5, side)
        v = w.player.vel
        assert v @ way > 0.3 and abs(v[0] * way[1] - v[1] * way[0]) < 0.25 * (v @ way), (side, v)
        assert abs(w.player.spin) < 0.1


def test_lopsided_ship_still_flies_straight():
    ship = [Part("command", 0, 0), Part("tank", 0, -1), Part("tank", 1, -1), Part("tank", -1, -1),
            Part("thruster", 1, -2), Part("side", -1, -2)]
    w = empty_space(Craft(ship, (0, 0)))
    pilot(w, 2, "forward")
    assert w.player.vel[1] > 5 and abs(w.player.spin) < 0.1


def test_auto_balance_can_be_switched_and_is_remembered():
    w = in_space("scout", spin=1.5)
    c = Computer()
    assert c.controls.steady
    c.choose(w, "steady")
    pilot(w, 3, computer=c)
    assert not Controls().steady
    assert w.player.spin == pytest.approx(1.5, rel=0.01)
    c.choose(w, "steady")
    pilot(w, 3, computer=c)
    assert abs(w.player.spin) < 0.02
    held = w.player.angle
    pilot(w, 1, "turn left", c)
    assert w.player.angle > held + 0.3
    pilot(w, 3, computer=c)
    assert abs(w.player.spin) < 0.02
    assert Controls().steady


@pytest.mark.parametrize("name", SHIPS)
def test_hover_brings_any_starter_ship_to_a_standstill(name):
    w = in_space(name, vel=(14, 6), spin=0.6)
    n, c = len(w.player.parts), Computer()
    c.choose(w, "hover")
    pilot(w, 40, computer=c)
    assert np.hypot(*w.player.vel) < 1 and c.mode == "hover" and len(w.player.parts) == n


@pytest.mark.parametrize("name", SHIPS)
def test_hover_climbs_holds_and_lands_softly(name):
    w = World(Design.load(name).flight_parts())
    w.populate = lambda: None
    n, c = len(w.player.parts), Computer()
    run(w, 1)
    c.choose(w, "hover")
    pilot(w, 6, "forward", c)
    high = altitude(w)
    assert high > 20
    pilot(w, 4, computer=c)
    before = w.player.pos.copy()
    pilot(w, 4, computer=c)
    assert np.hypot(*(w.player.pos - before)) < 4
    pilot(w, 40, "back", c)
    assert w.player.landed and len(w.player.parts) == n


def test_hover_drifts_sideways_and_saves_a_falling_ship():
    w = World(Design.load("scout").flight_parts())
    w.populate = lambda: None
    w.player.pos = w.player.pos + (0, 150)
    w.player.vel, w.player.spin, w.player.angle = np.array([10.0, -12.0]), 1.0, 1.0
    c = Computer()
    c.choose(w, "hover")
    pilot(w, 15, computer=c)
    assert np.hypot(*w.player.vel) < 1.5
    pilot(w, 5, "right", c)
    assert w.player.vel[0] > 4


def test_engine_with_its_own_key_is_left_to_the_pilot():
    ship = [Part("command", 0, 0), Part("tank", 0, -1), Part("thruster", 0, -2, keys=["b"])]
    w = empty_space(Craft(ship, (0, 0)))
    pilot(w, 1, "forward")
    assert w.player.vel[1] == 0
    run(w, 1, "b")
    assert w.player.vel[1] > 5


def test_old_saves_go_automatic_but_keep_other_keys():
    row = {"kind": "thruster", "x": 0, "y": -2, "rot": 0, "toggle": False}
    rows = [{"kind": "command", "x": 0, "y": 0, "keys": ["r"]}, {**row, "keys": ["w"]},
            {**row, "x": 1, "keys": ["b"]}, {**row, "x": 2, "kind": "booster", "keys": ["space"]}]
    (parts.SAVE_DIR / "old.json").write_text(json.dumps(rows))
    keys = lambda d: [d.parts[x, -2].keys for x in (0, 1, 2)]
    ship = Design.load("old")
    assert keys(ship) == [[], ["b"], ["space"]]
    ship.parts[0, -2].keys = ["w"]                  # chosen on purpose, so it stays
    ship.save()
    assert keys(Design.load("old")) == [["w"], ["b"], ["space"]]


def test_flight_keys_can_be_changed_and_swap():
    c = Controls()
    c.change("forward", "s")
    again = Controls()
    assert again.action("s") == "forward" and again.action("w") == "back" and again.action("up") == "forward"
    assert again.action("b") is None and "controls" not in Design.names()


@pytest.mark.parametrize("name", SHIPS)
def test_hover_can_land_every_starter_ship_on_pebble_from_orbit(name):
    w = mission("trip", name)
    put_in_orbit(w, "Pebble", 400)
    n, c = len(w.player.parts), Computer()
    c.choose(w, "hover")
    for _ in range(150):
        pilot(w, 1, "back", c)
        if w.mission.stage:
            break
    assert w.mission.stage == 1 and len(w.player.parts) == n


def test_new_ion_thrusters_are_flown_by_the_computer_and_spare_the_battery():
    d = Design("new")
    for kind, x, y in (("battery", 0, -1), ("ion", 0, -2), ("ion", 1, -1), ("ion", -1, -1), ("laser", 0, 1)):
        d.place(kind, x, y, 0)
    assert d.parts[0, -2].automatic
    w = empty_space(Craft(d.flight_parts(), (0, 0)))
    pilot(w, 1, "forward")
    assert w.player.vel[1] > 3
    pilot(w, 60, "forward")
    assert 40 < w.player.charge() < 60


def test_small_pushes_use_ion_thrusters_before_fuel():
    c = in_space("corsair").player
    ions = [i for i, p in enumerate(c.parts) if p.kind == "ion"]
    used, _ = c.share_out([i for i, p in enumerate(c.parts) if p.automatic],
                          (0.0, 60.0), 0.0, 0.0, 0.0)
    assert set(ions) == set(used)


def test_old_right_hand_keys_move_left():
    def load(*rows):
        rows = [{"kind": k, "x": x, "y": 0, "rot": 0, "toggle": False, "keys": keys} for x, (k, keys) in enumerate(rows)]
        (parts.SAVE_DIR / "old.json").write_text(json.dumps(rows))
        return [p.keys for p in Design.load("old").parts.values()]
    assert load(("command", ["r"]), ("laser", ["l"]), ("missile", ["m"]), ("ion", ["i"])) == [[], ["1"], ["2"], []]
    assert load(("command", ["r"]), ("turret", ["t"]), ("laser", ["l"]), ("laser", ["p"])) == [[], ["t"], ["1"], ["p"]]
    ship = Design.load("old")
    ship.parts[2, 0].keys, ship.parts[2, 0].chosen = ["l"], True          # chosen on purpose, so it stays
    ship.save()
    assert Design.load("old").parts[2, 0].keys == ["l"]


def test_every_usual_key_is_under_the_left_hand():
    left = set("123456qwertasdfgzxcvb") | {"space"}
    assert {t.key for t in parts.PART_TYPES.values() if t.key} | set(Controls().keys.values()) <= left
    for name in SHIPS:
        assert {k for p in Design.load(name).parts.values() for k in p.keys} <= left


def test_usual_key_taken_by_another_action_is_left_out():
    c = Controls()
    c.change("steady", "x")
    text = (parts.SAVE_DIR / "controls.txt").read_text()
    (parts.SAVE_DIR / "controls.txt").write_text("".join(l for l in text.splitlines(True) if not l.startswith("hover")))
    assert Controls().keys["hover"] == "" and Controls().action("x") == "steady"


def test_auto_balance_fires_thrusters_against_a_spin():
    w = in_space("heavy-lifter", spin=1.2)
    pilot(w, 0.1)
    assert any(p.firing for p in w.player.parts if p.kind == "side")
    pilot(w, 6)
    assert abs(w.player.spin) < 0.02


# ---------------------------------------------------------------- levels and their menu

@pytest.mark.parametrize("level", levels.LEVELS, ids=lambda level: level.key)
def test_every_level_can_be_flown(level):
    w = levels.make_world(Design.load("scout").flight_parts(), level.key)
    w.hostile_wait = 0
    n = len(w.player.parts)
    w.asteroids.clear()
    pilot(w, 4)
    assert len(w.player.parts) == n
    points, _ = w.predict(w.player)
    assert w.player.landed or w.player.walker or len(points) > 10


def twin_world():
    w = levels.make_world(Design.load("scout").flight_parts(), "twins")
    w.asteroids, w.populate, w.hostile_wait = [], lambda: None, 1e9
    return w


def test_twin_holes_circle_each_other_and_pull_together():
    w = twin_world()
    a, b = w.bodies
    before = a.pos.copy()
    turn = 2 * math.pi / abs(w.rate)
    for _ in range(round(turn / 2 / DT)):
        w.phase += w.rate * DT
    w.place_holes()
    np.testing.assert_allclose(a.pos, -before, atol=5)
    assert np.hypot(*(a.pos - b.pos)) == pytest.approx(800)
    np.testing.assert_allclose(w.gravity(np.zeros((1, 2))), 0, atol=1e-6)      # balanced in the middle
    a.feed(2000)
    w.place_holes()
    assert np.hypot(*a.pos) < np.hypot(*b.pos)                    # the heavier one moves less


def test_predicted_path_between_moving_holes_is_right():
    w = twin_world()
    w.player.pos, w.player.vel = np.array([0.0, 900.0]), np.array([20.0, -30.0])
    ghost = SimpleNamespace(pos=w.player.pos.copy(), vel=w.player.vel.copy())
    path, _ = w.predict(ghost)
    run(w, 10)
    assert min(np.hypot(*(np.array(p) - w.player.pos)) for p in path) < 12


def test_flying_between_the_holes_counts_but_passing_outside_does_not():
    w = mission("needle")
    a, b = w.bodies
    line = (b.pos - a.pos) / 800
    across = np.array([-line[1], line[0]])
    def cross_at(place):
        w.player.pos, w.player.vel, w.side = place - across * 3, across * 100, None
        run(w, 0.1)
    cross_at(b.pos + line * 300)
    assert w.threaded == 0
    cross_at((a.pos + b.pos) / 2)
    assert w.threaded == 1 and w.mission.stage == 1
    w.player.pos = np.array([0.0, 1100.0])
    run(w, 0.1)
    assert w.mission.done


def test_level_menu_chooses_and_launches(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import main
    game = main.Game()
    game.editor.career.done = set(career.STEPS)                 # everything is unlocked
    game.editor.switch(False)
    press = lambda key: game.frame([pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="")], DT)
    press(pygame.K_TAB)
    assert game.screen is game.menu
    game.frame([], DT)
    seen = set()
    while True:                                  # all the way down, a screen at a time
        for rect, _ in game.menu.buttons.items[:-3]:
            game.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center)], DT)
            seen.add(getattr(game.editor.start, "key", game.editor.start))
        if game.menu.scroll >= game.menu.hidden:
            break
        game.menu.scroll = min(game.menu.hidden, game.menu.scroll + 300)
        game.frame([], DT)
    names = [level.key for level in levels.LEVELS if level.free] + [m.key for m in missions.MISSIONS]
    assert seen == set(names)
    press(pygame.K_ESCAPE)
    assert game.screen is game.editor
    game.editor.choose("twins")
    press(pygame.K_TAB)
    press(pygame.K_RETURN)
    assert game.screen.world.bodies[0].name == "Castor"


# ---------------------------------------------------------------- asteroids that crack and bounce

def shots_to_split(size):
    w = armed()
    rock = Asteroid(w.player.pos + (60, 0), (0, 0), size)
    w.asteroids = [rock]
    for n in range(1, 40):
        w.bullets = [weapons.Bullet(rock.pos - (size + 1, 0), np.array([220.0, 0]), False)]
        run(w, 0.05)
        if rock not in w.asteroids:
            return n
        assert 0 < rock.damage < 1


def test_big_rocks_crack_before_they_split():
    assert shots_to_split(2) == 1
    assert 4 <= shots_to_split(5) <= 6
    assert 10 <= shots_to_split(7) <= 15


def test_rocks_bounce_off_planets_and_come_to_rest():
    w = World(Design.load("scout").flight_parts(), "orbit")
    w.hostile_wait = math.inf
    home = w.home
    rock = Asteroid(home.pos + (0, home.radius + 60.0), (5, -20), 4)
    w.asteroids, w.populate = [rock], lambda: None
    highest, hit = 0, False
    for _ in range(int(40 / DT)):
        w.move_asteroids(DT)
        hit = hit or rock.vel @ (rock.pos - home.pos) > 0
        highest = max(highest, w.distance(rock.pos, home.pos) - home.radius if hit else 0)
        assert w.distance(rock.pos, home.pos) >= home.radius + 3.9
    assert rock in w.asteroids and 10 < highest < 55
    assert np.hypot(*rock.vel) < 1


# ---------------------------------------------------------------- the radar's warnings

def test_radar_follows_everything_and_warns_of_rocks_that_will_hit():
    w = armed()
    here = w.player.pos
    coming, passing, far = Asteroid(here + (0, 200.0), (0, -20), 4), Asteroid(here + (100.0, 100), (0, -20), 4), Asteroid(here - (1500.0, 0), (0, 0), 4)
    w.asteroids = [coming, passing, far]
    run(w, 0.1)
    tracks = {id(t.thing): t for t in w.radar.tracks.values()}
    assert set(tracks) == {id(coming), id(passing)} and tracks[id(passing)].impact is None
    assert tracks[id(coming)].impact == pytest.approx((200 - 4 - w.player.size - 2) / 20, abs=0.6)
    w.player.vel = np.array([15.0, 0])             # get out of the way
    run(w, 1)
    assert tracks[id(coming)].impact is None


def test_warnings_show_in_the_normal_view(monkeypatch):
    """What will hit is marked, also when it is off the screen, and what will miss is not."""
    f, screen = flying("corsair", monkeypatch, (0, 0))
    said = []
    monkeypatch.setattr(flight, "text", lambda surf, s, *rest: said.append(str(s)) or ui.text(surf, s, *rest))
    w = f.world
    def shown(offset, speed):
        w.asteroids = [Asteroid(w.player.pos + offset, w.player.vel + speed, 5)]
        w.radar.check = 0
        f.update(DT)
        said.clear()
        f.draw(screen)
        return [s for s in said if s.endswith(" s")]
    assert shown((0, 40.0), (0, -10.0)) and shown((0, 200.0), (0, -50.0)) and shown((-250.0, 0), (60.0, 0))
    assert not shown((0, 200.0), (20.0, 0)) and not shown((0, 40.0), (0, 10.0))
    p = w.player
    w.asteroids = []
    for far in (40.0, 300.0):                      # an enemy missile and a slug, on the screen and off it
        w.missiles = [missiles.Missile(p.pos + (far, 0), p.vel - (25, 0), math.pi, radar.Contact(p), True)]
        w.slugs = [rail.Slug(p.pos + (0, far), p.vel - (0, 150.0))]
        w.radar.check = 0
        f.update(DT)
        said.clear()
        f.draw(screen)
        assert len([s for s in said if s.endswith(" s")]) == 2


def test_radar_warns_of_slugs():
    w = armed()
    w.slugs = [rail.Slug(w.player.pos + (400.0, 0), np.array([-200.0, 0])), rail.Slug(w.player.pos + (400.0, 0), np.array([200.0, 0]))]
    w.step()
    (slug, seconds, way), = w.radar.slugs
    assert slug is w.slugs[0] and 1 < seconds < 2.1 and way


def test_radar_shows_enemies_at_once(monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    w = armed()
    hostiles.spawn(w, "raider")
    run(w, 0.1)
    track, = w.radar.tracks.values()
    assert track.ship and [n[0] for n in w.noises].count("contact") == 1


@pytest.mark.parametrize("start", ["orbit", "hole", "twins"])
def test_collision_forecast_agrees_with_what_happens(start):
    """Send rocks at the ship and past it, and compare the forecast with a real flight."""
    random.seed(5)
    np.random.seed(5)
    w = levels.make_world(Design.load("scout").flight_parts(), start)
    w.populate, w.hostile_wait, w.collide = (lambda: None), math.inf, lambda: None
    speed, aside = 12, 3
    w.shove = lambda *args: None                   # the forecast knows nothing of waves
    rocks = []
    for k in range(40):
        way = np.array([math.cos(k), math.sin(k)])
        pos = w.player.pos + 60 * way
        rocks.append(Asteroid(pos, w.player.vel * w.scale(pos) - way * speed * w.scale(pos) + np.random.uniform(-aside, aside, 2), 3))
    w.asteroids = rocks
    found = radar.collisions(w, rocks, 0)
    closest = {id(a): math.inf for a in rocks}
    for _ in range(int(9 / DT)):
        w.step()
        for a in w.asteroids:
            closest[id(a)] = min(closest[id(a)], w.distance(a.pos, w.player.pos) - a.size - w.player.size)
    sure = [a for a in rocks if abs(closest[id(a)]) > 2.5]
    hits = [a for a in sure if closest[id(a)] < 0]
    assert 3 < len(sure) - len(hits) and hits
    assert all((id(a) in found and found[id(a)] < 9.5) == (a in hits) for a in sure)


def test_old_flight_keys_and_part_keys_move_to_the_new_layout():
    parts.SAVE_DIR.mkdir(exist_ok=True)
    (parts.SAVE_DIR / "controls.txt").write_text("steady = 1\nstop = 2\nalong = 3\nagainst = g\nhover = 5\nslower = z\nfaster = c\n")
    keys = Controls().keys
    assert [keys[k] for k in ("steady", "hover", "follow")] == ["z", "x", "f"] and Controls().action("c") is Controls().action("v") is None
    (parts.SAVE_DIR / "controls.txt").write_text("stop = b\nhover = 1\nagainst = 2\nlayout = 2\n")
    keys = Controls().keys
    assert [keys[k] for k in ("hover", "follow")] == ["x", "f"]
    (parts.SAVE_DIR / "controls.txt").write_text("stop = x\nhover = f\nlayout = 3\n")
    keys = Controls().keys
    assert [keys[k] for k in ("hover", "follow")] == ["x", "f"]
    rows = [{"kind": k, "x": x, "y": 0, "rot": 0, "toggle": False, "keys": ks, "layout": 2}
            for x, (k, ks) in enumerate([("command", ["r"]), ("separator", ["x"]), ("booster", ["x", "space"]), ("separator", ["c"])])]
    (parts.SAVE_DIR / "older.json").write_text(json.dumps(rows))
    assert [p.keys for p in Design.load("older").parts.values()] == [[], ["b"], ["b", "space"], ["5"]]
    rows = [{"kind": k, "x": x, "y": 0, "rot": 0, "toggle": False, "keys": ks, "layout": 3}
            for x, (k, ks) in enumerate([("command", ["r"]), ("gun", ["f"]), ("laser", ["t"]), ("missile", ["v"]), ("gun", ["2"]),
                                         ("side", ["f"]), ("laser", ["1"])])]
    (parts.SAVE_DIR / "newer.json").write_text(json.dumps(rows))
    keys = [p.keys[0] for p in Design.load("newer").parts.values() if p.kind != "command"]
    assert keys[:3] == ["1", "2", "3"] and len(set(keys)) == 6 and not set(keys[3:]) & set("fvtzxc")


# ---------------------------------------------------------------- on a pretend screen

def flying(ship, monkeypatch, mouse):
    """A flight on a pretend screen, with the mouse there."""
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    screen = pygame.display.set_mode((1400, 860))
    silent = SimpleNamespace(play=lambda *a: None, play_from=lambda *a: None, update=lambda *a: None)
    design = Design(ship) if ship in ("droplet", "archangel") else Design.load(ship)
    f = Flight(design.flight_parts, "orbit", None, silent)
    f.world.populate, f.world.hostile_wait = (lambda: None), math.inf
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: mouse)
    return f, screen


def test_parts_that_are_gone_turn_into_others(tmp_path):
    row = {"x": 0, "y": 0, "rot": 0, "toggle": False, "layout": 5}
    (tmp_path / "old.json").write_text(json.dumps([{**row, "kind": "command", "keys": ["r"]},
                                                   {**row, "kind": "warp", "x": 1, "keys": ["t"]},
                                                   {**row, "kind": "drive", "x": 2, "keys": ["5"]},
                                                   {**row, "kind": "gun", "x": -1, "keys": ["r"]}]))
    old = Design.load("old", tmp_path).flight_parts()
    assert sorted((p.kind, p.x) for p in old) == [("command", 0), ("gun", -1), ("strut", 1), ("strut", 2)]
    keys = {p.kind: p.keys for p in old}
    assert keys["strut"] == [] and keys["gun"] != ["r"]


# ---------------------------------------------------------------- bullets, gyroscope, harpoon

def bullet_harm(speed):
    """Damage a gun shot does to a ship that moves along with it at this speed."""
    w = armed(Part("armor", 0, 1))
    w.player.vel = np.array([0, -float(speed)])
    w.bullets = [weapons.Bullet(w.player.pos + (0, 4.0), np.array([0, -weapons.BULLET_SPEED]), True)]
    run(w, 0.3)
    return max(p.damage for p in w.player.parts)


def test_running_from_a_bullet_softens_it():
    still, away, into = bullet_harm(0), bullet_harm(110), bullet_harm(-110)
    assert away == pytest.approx(still / 4, rel=0.05) and into == pytest.approx(still * 2.25, rel=0.05)


def test_bullets_fall_like_everything_else():
    w = World(Design.load("scout").flight_parts(), "orbit")
    w.populate, w.asteroids = (lambda: None), []
    shot, rock = weapons.Bullet(w.player.pos + (0, 50.0), np.array([100.0, 0]), False), Asteroid(w.player.pos + (0, 50.0), (100.0, 0), 2)
    w.bullets = [shot]
    run(w, 5)
    for _ in range(int(5 / DT)):
        w.coast(rock, DT)
    assert np.allclose(shot.pos, rock.pos, atol=0.1) and shot.vel[1] < -5


def test_gyroscope_turns_harder_and_holds_more_spin():
    ship = [Part("command", 0, 0), *[Part("armor", x, 0) for x in (-3, -2, -1, 1, 2, 3)]]
    plain, steady = (empty_space(Craft(copy.deepcopy(ship) + extra, (0, 0))) for extra in ([], [Part("gyro", 0, 1)]))
    for w in (plain, steady):
        w.player.spin = 2.0
        before = total_spin(w.player)
        run(w, 6, turn=0)
        assert total_spin(w.player) == pytest.approx(before, rel=0.01)
    assert abs(steady.player.spin) < 0.05 < 0.2 < plain.player.spin


def whaler(size=3.0, place=(0, 50.0), vel=(0, 0)):
    """The whaler in empty space with a rock hooked."""
    w = empty_space(Craft(Design.load("whaler").flight_parts(), (0, 0)))
    rock = Asteroid(w.player.pos + place, vel, size)
    w.asteroids = [rock]
    for _ in range(60):
        w.hold(set(), 0, rock.pos + np.array(vel) * 0.3, "2")
        w.step()
        if w.hooks and w.hooks[0].holding:
            break
    w.hold(set(), 0, rock.pos, None)
    w.step()
    assert w.hooks[0].catch is rock
    return w, rock


@pytest.mark.parametrize("size", [1.5, 3.0, 7.0])
def test_harpoon_winds_a_rock_in_without_ramming_the_ship(size):
    w, rock = whaler(size)
    parts, start = len(w.player.parts), math.hypot(*(rock.pos - w.player.pos))
    momentum = lambda: w.player.vel * w.player.mass + rock.vel * rock.mass
    before = momentum()
    run(w, 12, turn=0, fire="2", aim=(0, 50))
    gap = math.hypot(*(rock.pos - w.player.pos)) - rock.radius - w.player.radius
    assert 0.5 < gap < 6 < start and len(w.player.parts) == parts and all(p.damage == 0 for p in w.player.parts)
    assert np.allclose(momentum(), before, atol=1.0)


def test_a_rock_on_a_chain_circles_and_flies_off_when_let_go():
    w, rock = whaler(2.0, vel=(12.0, 0))
    run(w, 1.5, turn=0, fire="2", aim=(0, 50))
    speed = math.hypot(*(rock.vel - w.player.vel))
    assert speed > 14                                       # winding it in makes it faster
    run(w, 3)
    assert math.hypot(*(rock.pos - w.player.pos)) < 60
    harpoon.release(w)
    assert not w.hooks
    going = rock.vel.copy()
    run(w, 5)
    assert np.allclose(rock.vel, going) and math.hypot(*(rock.pos - w.player.pos)) > 70


def ground_hook():
    """The whaler standing still above Home with its hook in the ground below."""
    w = World(Design.load("whaler").flight_parts(), "orbit")
    w.populate, w.asteroids, w.hostile_wait = (lambda: None), [], math.inf
    w.player.pos, w.player.vel, w.player.angle = w.home.pos + (0, w.home.radius + 120.0), np.zeros(2), math.pi
    for _ in range(60):
        w.hold(set(), 0, w.home.pos, "2")
        w.step()
    assert w.hooks[0].ground and math.hypot(*(w.hooks[0].pos - w.home.pos)) == pytest.approx(w.home.radius)
    return w


def test_harpoon_hooks_a_planet_and_winds_the_ship_down_gently():
    w = ground_hook()
    parts = len(w.player.parts)
    run(w, 12, turn=0, fire="2", aim=(0, -50))
    assert w.player.landed and len(w.player.parts) == parts


def test_ship_swings_around_a_hook_in_the_ground():
    w = ground_hook()
    w.hold(set(), 0, w.home.pos, None)
    spot = w.hooks[0].pos.copy()
    w.hooks[0].length = 100.0
    w.player.pos, w.player.vel = spot + (0, 100.0), np.array([40.0, 0])
    far = 0
    for _ in range(90):
        w.step()
        far = max(far, math.hypot(*(w.player.pos - spot)))
    assert w.hooks and far < 112 and w.player.pos[0] - spot[0] > 40 and w.player.vel[1] < -20


def test_chain_ends():
    w, rock = whaler()
    w.shatter(rock, np.array([1.0, 0]))
    w.step()
    assert not w.hooks
    w, rock = whaler()
    rock.pos = rock.pos + (0, 500.0)
    w.step()
    assert not w.hooks and "The chain broke" in w.events
    w, rock = whaler()
    w.break_up(w.player, [w.player.parts.index(w.hooks[0].part)], ())
    w.step()
    assert not w.hooks
    w.hold(set(), None, w.player.pos + (0, 100.0), "2")
    w.step()
    assert not w.hooks                                       # no harpoon left
    w = empty_space(Craft(Design.load("whaler").flight_parts(), (0, 0)))
    run(w, 3, fire="2", aim=(0, 50))
    assert not w.hooks                                       # a miss, and one press shoots once


def test_harpoon_pulls_ships_and_right_click_lets_go(monkeypatch):
    f, screen = flying("whaler", monkeypatch, (700, 430 - 290))
    w = f.world
    foe = Craft(Design.load("raider", parts.ENEMY_DIR).flight_parts(), w.player.pos + (0, 45.0), 0.0, w.player.vel.copy())
    w.crafts.append(foe)
    w.boss = SimpleNamespace(alive=lambda w: True, core=foe.command, craft=lambda w: foe, update=lambda *a: None)          # it does not steer
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(700, 70)))
    for _ in range(120):
        f.update(DT)
        f.draw(screen)
    assert w.hooks and w.hooks[0].spot
    foe = next(c for c in w.crafts if c.command is foe.command)
    assert math.hypot(*(foe.pos - w.player.pos)) < 30
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(700, 70)))
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=(700, 70)))
    assert not w.hooks


# ---------------------------------------------------------------- battering ram and droplet

@pytest.mark.parametrize("name", ["raider", "gunboat"])
def test_ram_wrecks_a_ship_and_spares_its_own(name, monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    for ship, safe in (("rhino", True), ("corsair", False)):
        w = empty_space(Craft(Design.load(ship).flight_parts(), (0, 0)))
        w.hostile_wait = math.inf
        whole = len(w.player.parts)
        foe = hostiles.spawn(w, name, w.player.pos + (0.3, 20.0), np.zeros(2))
        foe.angle, before = 0.4, len(foe.parts)
        w.player.vel = np.array([0.0, 30.0])
        run(w, 2)
        foe = next((c for c in w.crafts if c.command is foe.command), None)
        assert foe is None or len(foe.parts) <= before // 2
        assert (len(w.player.parts) == whole) == safe


def test_ram_breaks_rocks():
    w = empty_space(Craft(Design.load("rhino").flight_parts(), (0, 0)))
    whole = len(w.player.parts)
    w.asteroids, w.player.vel = [Asteroid(w.player.pos + (0.3, 20.0), (0, 0), 4)], np.array([0.0, 30.0])
    run(w, 2)
    assert w.broken and len(w.player.parts) == whole


def droplet_world(start="orbit"):
    w = levels.make_world(Design("Droplet").flight_parts(), start)
    w.hostile_wait, w.populate, w.asteroids = math.inf, lambda: None, []
    return w


def test_droplet_is_fast_and_turns_on_the_spot():
    w, c = droplet_world(), Computer()
    pilot(w, 1.0, "forward", c)
    assert w.player.vel[1] > 500 and abs(w.player.vel[0]) < 10          # the old sideways speed is gone at once
    pilot(w, 0.2, "turn right", c)
    assert w.player.angle < -1.3
    pilot(w, 0.1, "", c)
    assert abs(w.player.spin) < 0.5
    pilot(w, 1.5, "forward", c)
    nose = np.array([-math.sin(w.player.angle), math.cos(w.player.angle)])
    assert w.player.vel @ nose > 600 and abs(cross(nose, w.player.vel)) < 30


def test_nothing_harms_the_droplet_and_it_goes_through_everything():
    for start in ("orbit", "hole", "twins"):
        w = droplet_world(start)
        body = min(w.bodies, key=lambda b: math.hypot(*(b.pos - w.player.pos)))
        for _ in range(240):                                 # straight into the ground, or an event horizon
            way = body.pos - w.player.pos
            w.player.angle = math.atan2(way[1], way[0]) - math.pi / 2
            w.hold(set(), None, None, None, (0.0, 1e9))
            w.step()
        assert w.player and np.isfinite(w.player.pos).all(), start
    w = droplet_world()
    w.hurt(w.player, 0, 99)
    assert w.player
    w.player.vel = np.zeros(2)
    rock, foe = Asteroid(w.player.pos + (0, 150.0), (0, 0), 6), hostiles.spawn(w, "gunboat", w.player.pos + (0, 220.0), np.zeros(2))
    w.asteroids = [rock]
    pilot(w, 1.0, "forward")
    assert rock not in w.asteroids and w.kills == 1
    assert w.player.vel[1] > 500                             # and it did not even slow down


@pytest.mark.parametrize("start", ["orbit", "hole", "twins"])
@pytest.mark.parametrize("place,vel", [((40.0, 60.0), None), ((-50.0, 5.0), (400.0, -100.0)), ((0, 70.0), (0, -600.0))])
def test_droplet_flies_through_the_place_clicked_and_stops_soon_after(start, place, vel):
    w = droplet_world(start)
    if vel:
        w.player.vel = np.array(vel)
    droplet.seek(w, w.player.pos + place)
    course, nearest, seconds = w.course, math.inf, 0.0
    while not course.passed and seconds < 5:
        w.step()
        seconds += DT
        nearest = min(nearest, w.distance(w.player.pos, course.pos))
    speed = math.hypot(*w.player.vel)
    assert course.passed and speed > 100 and nearest < speed * DT and seconds < 3
    run(w, 1.5)
    assert course.resting and w.distance(w.player.pos, course.pos) < 150


def test_droplet_chases_what_is_clicked():
    w = droplet_world()
    foe = hostiles.spawn(w, "gunboat", w.player.pos + (60.0, 60.0), w.player.vel + (-20.0, 30.0))
    run(w, 0.1)
    droplet.seek(w, foe.pos)
    run(w, 1.5)
    assert w.kills == 1


def test_clicking_flies_the_droplet_and_keys_take_over(monkeypatch):
    f, screen = flying("droplet", monkeypatch, (900, 300))
    click = lambda kind: f.handle(pygame.event.Event(kind, button=1, pos=(900, 300)))
    assert f.world.player.droplet
    click(pygame.MOUSEBUTTONDOWN)
    click(pygame.MOUSEBUTTONUP)
    goal = f.world.course.pos.copy()
    assert np.allclose(goal - f.world.player.pos, (200 / 6.5, 130 / 6.5), atol=0.5)
    for _ in range(20):
        f.update(DT)
        f.draw(screen)
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_w))
    f.update(DT)
    assert f.world.course is None
    f.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_w))


@pytest.mark.parametrize("name", ["droplet", "archangel"])
def test_hidden_ships_are_found_by_name(name, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    screen = pygame.display.set_mode((1400, 860))
    e = Editor(lambda *a: None, SimpleNamespace(play=lambda *a: None, update=lambda *a: None))
    assert name not in Design.names() and not e.craft.droplet
    e.typing, e.design.name = True, name.title()
    e.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode=""))
    assert e.craft.droplet and len(e.design.parts) == 1 and not e.typing
    assert e.craft.angel == (name == "archangel")
    e.draw(screen)


def test_archangel_is_huge_and_flies_and_wrecks_like_the_droplet(monkeypatch):
    w = levels.make_world(Design("Archangel").flight_parts(), "orbit")
    w.hostile_wait, w.populate, w.asteroids = math.inf, lambda: None, []
    w.player.pos = w.player.pos + (0, 500.0)
    assert w.player.angel and w.player.radius == archangel.RADIUS
    foe = hostiles.spawn(w, "gunboat", w.player.pos + (45.0, 150.0), np.zeros(2))       # only its rim gets there
    w.hurt(w.player, 0, 99)
    run(w, 2.5, push=(0.0, w.player.mass * droplet.ANGEL.acceleration))
    assert w.player and w.kills == 1 and foe not in w.crafts
    up = w.player.vel[1]
    run(w, 1)
    assert w.player.vel[1] > 0.8 * up > 0                              # it drifts on
    w.course, w.player.pos, w.player.vel = None, w.home.pos + (0, w.home.radius + 200.0), np.zeros(2)
    run(w, 15)
    assert w.player.landed and w.altitude(w.player.pos, w.home) == pytest.approx(archangel.RADIUS, abs=1)      # it stands on its rim
    f, screen = flying("archangel", monkeypatch, (900, 300))
    for f.zoom in (0.1, 1.0, 9.0):
        f.shown_zoom = f.zoom
        f.draw(screen)


def test_a_missile_can_be_dodged():
    def hurt(stick):
        w = World(Design.load("scout").flight_parts(), "orbit")
        w.populate, w.hostile_wait, p = (lambda: None), math.inf, w.player
        w.missiles = [missiles.Missile(p.pos + (300.0, 0), p.vel - (25, 0), math.pi, radar.Contact(p), True)]
        c = Computer()
        while w.missiles and w.player:
            pilot(w, DT, stick if w.distance(w.missiles[0].pos, w.player.pos) < 170 else "", c)
        return w.player is None or len(w.player.parts) < 13 or any(q.damage > 0.05 for q in w.player.parts)
    assert hurt("") and not hurt("forward")


# ---------------------------------------------------------------- rail gun

def rail_shot(seconds, aim=(0, 400.0)):
    """Arm the longbow's rail gun for so long in orbit and let go. Returns the world and the ship's velocity before."""
    w = World(Design.load("longbow").flight_parts(), "orbit")
    w.populate, w.hostile_wait = (lambda: None), math.inf
    for _ in range(int(seconds / DT)):
        w.hold(set(), 0, w.player.pos + aim, "3")
        w.step()
    before = w.player.vel.copy()
    w.hold(set(), 0, w.player.pos + aim, None)
    w.step()
    return w, before


def test_rail_gun_arms_slowly_and_kicks_with_the_slugs_momentum():
    w, before = rail_shot(rail.ARM_TIME + 0.1)
    slug, = w.slugs
    assert np.hypot(*(slug.vel - before)) == pytest.approx(rail.TOP_SPEED, rel=0.02)
    assert w.player.slug_count() == 11
    gravity = w.gravity(w.player.pos[None])[0]
    run(w, rail.RECOIL_TIME + 0.1)
    kick = w.player.vel - before - gravity * (rail.RECOIL_TIME + 0.1)
    assert kick[1] == pytest.approx(-rail.SLUG_MASS * rail.TOP_SPEED / w.player.mass, rel=0.05)
    assert len(w.player.parts) == len(Design.load("longbow").parts)
    half, before = rail_shot(rail.ARM_TIME / 2)
    assert np.hypot(*(half.slugs[0].vel - before)) == pytest.approx(rail.TOP_SPEED / 2, rel=0.03)
    assert not rail_shot(0.05)[0].slugs


def test_slugs_stay_in_orbit():
    w = World(Design.load("scout").flight_parts(), "orbit")
    w.populate, w.hostile_wait = (lambda: None), math.inf
    r = w.home.radius + 400
    slug = rail.Slug(w.home.pos - (0, r), np.array([w.home.orbit_speed(r), 0]))
    w.slugs = [slug]
    run(w, 60)
    assert w.slugs == [slug] and np.hypot(*(slug.pos - w.home.pos)) == pytest.approx(r, rel=0.02)
    assert np.hypot(*(slug.pos - w.home.pos + (0, r))) > 200


def slug_at(target, speed, offset=0.0):
    w = armed()
    w.player.pos = w.player.pos + (0, -300.0)
    target.pos = w.player.pos + (0, 400.0)
    (w.asteroids if isinstance(target, Asteroid) else w.crafts).append(target)
    w.slugs = [rail.Slug(target.pos + (offset, -60.0), np.array([0.0, speed]))]
    return w


def test_a_fast_slug_wrecks_ships_and_a_slow_one_does_not(monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    raider = lambda: Craft(Design.load("raider", parts.ENEMY_DIR).flight_parts(), (0, 0))
    w = slug_at(raider(), 600.0)
    run(w, 1)
    assert not hostiles.enemies(w) and w.kills == 1
    foe = raider()
    whole = len(foe.parts)
    w = slug_at(foe, 8.0)
    run(w, 10)
    assert len(hostiles.enemies(w)[0].parts) == whole


def test_slug_hits_keep_momentum():
    foe = Craft([Part("armor", x, y) for x in range(3) for y in range(3)], (0, 0))
    w = slug_at(foe, 100.0)
    run(w, 0.55)
    w.step()
    run(w, 0.3)
    wreck = [c for c in w.crafts if c is not w.player]
    total = sum(c.mass * c.vel[1] for c in wreck) + sum(s.mass * s.vel[1] for s in w.slugs)
    assert total <= rail.SLUG_MASS * 100 * 1.001 and total > 0.85 * rail.SLUG_MASS * 100


def test_slug_grinds_up_big_rocks_and_loses_speed():
    w = slug_at(Asteroid((0, 0), (0, 0), 7), 600.0)
    run(w, 0.5)
    assert not w.asteroids and 0 < w.slugs[0].vel[1] < 200


def test_slug_stores_hold_ten_and_none_means_no_shot():
    assert Craft([Part("command", 0, 0), Part("ammo", 0, 1), Part("slugs", 0, 2), Part("rail", 0, 3)], (0, 0)).slug_count() == 12
    w = armed(Part("rail", 0, 1, keys=["4"], slugs=0))
    for fire in ("4", None):
        for _ in range(60):
            w.hold(set(), None, w.player.pos + (0, 100.0), fire)
            w.step()
    assert not w.slugs and any("No slugs" in e for e in w.events)


def test_choosing_another_weapon_does_not_fire_the_rail_gun(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((800, 600))
    silent = SimpleNamespace(play=lambda *a: None, play_from=lambda *a: None, update=lambda *a: None)
    f = Flight(lambda: Design.load("longbow").flight_parts(), "orbit", None, silent)
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3))
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0)))
    for _ in range(30):
        f.update(DT)
    assert max(p.armed for p in f.world.player.parts) > 0.1
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
    f.update(DT)
    assert not f.world.slugs and not any(p.armed for p in f.world.player.parts)


# ---------------------------------------------------------------- the base on Anvil

def siege(at=2350.0, angle=1.2, ship="corsair"):
    w = mission("siege", ship)
    w.populate = lambda: None
    w.player.pos = w.fort.body.pos + at * np.array([math.cos(angle), math.sin(angle)])
    w.player.vel = np.zeros(2)
    return w


def test_base_stands_still_and_survives_its_own_guns():
    w = siege()
    w.fort.fired = True
    standing = [c for c in w.crafts if c.anchor is not None]
    places, sizes = [c.pos.copy() for c in standing], [len(c.parts) for c in standing]
    assert len(standing) == len(fort.BUILDINGS) + len(fort.GUNS)
    fired = 0
    for _ in range(int(20 / DT)):
        w.player.pos, w.player.vel = w.fort.body.pos + 2350 * np.array([math.cos(1.2), math.sin(1.2)]), np.zeros(2)
        w.player.pos = w.player.pos + (0, 300 * math.sin(w.time))       # never where they expect it
        before = len(w.slugs)
        w.step()
        fired += len(w.slugs) > before
    assert fired >= 3
    assert [len(c.parts) for c in standing] == sizes and all(c in w.crafts for c in standing)
    assert all(np.allclose(c.pos, p, atol=1e-6) for c, p in zip(standing, places))


def test_base_guns_hit_a_ship_that_coasts_from_far_away(monkeypatch):
    monkeypatch.setattr(fort, "SCATTER", 0.0)
    w = siege()
    w.fort.fired = True
    parts = len(w.player.parts)
    while w.player and len(w.player.parts) == parts and w.time < 15:
        w.step()
    assert w.time < 14


def test_first_shot_of_the_base_is_a_near_miss(monkeypatch):
    monkeypatch.setattr(fort, "SCATTER", 0.0)
    w = siege()
    nearest = math.inf
    while w.time < 11:
        w.step()
        w.slugs = w.slugs[:1]
        for s in w.slugs:
            nearest = min(nearest, math.hypot(*(s.pos - w.player.pos)))
    assert 25 < nearest < 70 and any("Rail guns are aiming" in e for e in w.events)


def test_planet_hides_the_ship_from_the_base_guns():
    w = siege(700.0, -math.pi / 2)
    w.player.vel = np.array([w.bodies[0].orbit_speed(700.0), 0.0])
    run(w, 6)
    assert not w.slugs and not w.fort.sights(w)


def test_siege_is_won_by_the_buildings_and_silences_the_guns():
    w = siege()
    run(w, 5)
    assert w.fort.sights(w) and not w.mission.done
    for e in list(w.fort.buildings):
        craft = e.craft(w)
        w.break_up(craft, [craft.parts.index(e.core)], ())
    run(w, 0.1)
    assert w.mission.done and w.kills == 3 and len(w.fort.guns) == 4
    run(w, 5)
    assert not w.fort.sights(w) and not w.slugs


def test_a_gun_without_its_barrel_counts_as_destroyed():
    w = siege()
    gun = w.fort.guns[0]
    craft = gun.craft(w)
    w.break_up(craft, [next(i for i, p in enumerate(craft.parts) if p.kind == "rail")], ())
    w.step()
    assert gun not in w.fort.guns and w.kills == 1
    ruin = [c for c in w.crafts if any(p is gun.core for p in c.parts)]
    assert ruin and ruin[0].anchor is not None


def test_guns_and_missiles_aim_at_buildings_without_expecting_them_to_fall():
    w = siege(700.0, math.pi / 2)
    building = w.fort.buildings[0].craft(w)
    lead = weapons.intercept(w, w.player.pos, w.player.vel, building)
    assert np.allclose(lead, building.pos, atol=8)      # a little high, as bullets fall


# ---------------------------------------------------------------- shock absorbers, zoom, part list

def on_legs(layers):
    """A small ship on two legs, each a strut and this many shock absorbers long."""
    ship = [Part("command", 0, 0), *(Part("tank", x, -1) for x in (-1, 0, 1)), Part("thruster", 0, -2)]
    return ship + [Part("strut", x, -2) for x in (-1, 1)] + [Part("shock", x, -3 - k) for x in (-1, 1) for k in range(layers)]


def hardest_landing(layers):
    for speed in range(2, 120, 2):
        w = World(on_legs(layers))
        w.populate, w.asteroids = (lambda: None), []
        n = len(w.player.parts)
        w.player.pos, w.player.vel = w.player.pos + (0, 1.0), np.array([0.0, -speed])
        run(w, 1)
        if w.player is None or len(w.player.parts) < n:
            return speed - 2


def test_every_layer_of_shock_absorbers_adds_the_same():
    bare, one, two = (hardest_landing(n) for n in range(3))
    assert one > 1.3 * bare and two - one == pytest.approx(one - bare, abs=4)


def test_shock_absorber_spares_the_ship_from_a_rock_but_not_from_the_push():
    felt = []
    for kind in ("strut", "shock"):
        w = empty_space(Craft([Part("command", 0, 0), Part("tank", 0, 1), Part(kind, 0, 2)], (0, 0)))
        w.asteroids = [Asteroid(w.player.pos + (0, 6), (0, -6), 1.5)]
        worst = 0
        for _ in range(60):
            w.step()
            worst = max(worst, w.player.stress.max())
        felt.append((worst, w.player.vel[1], len(w.player.parts)))
    (hard, push, _), (soft, same, whole) = felt
    assert soft < 0.5 * hard and same == pytest.approx(push, rel=0.3) and whole == 3


def test_wheel_zooms_the_main_view_as_far_as_radar_follows(monkeypatch):
    f, screen = flying("corsair", monkeypatch, (900, 300))
    def wheel(y):
        for _ in range(60):
            f.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=y))
            f.update(DT)
        f.draw(screen)
        return f.shown_zoom
    assert wheel(1) == pytest.approx(16, rel=0.01)
    assert 430 / wheel(-1) == pytest.approx(f.world.radar_range, rel=0.02)
    before = f.zoom
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))
    wheel(1)
    assert f.zoom == before                         # the map has its own zoom


def test_part_list_offers_every_part_in_rows_of_one_kind(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    screen = pygame.display.set_mode((1400, 860))
    listed = [k for kinds in parts.SECTIONS.values() for k in kinds]
    assert sorted(listed) == sorted(set(parts.PART_TYPES) - {"command"})
    e = Editor(lambda *a: None, SimpleNamespace(play=lambda *a: None, update=lambda *a: None))
    e.draw(screen)
    found, sizes = [], set()
    for rect, action in list(e.buttons.items)[1:len(listed) + 1]:
        action()
        found.append(e.tool)
        sizes.add(rect.size)
    assert found == listed and len(sizes) == 1


def test_separators_use_space():
    assert parts.PART_TYPES["separator"].key == "space"
    for name in ("two-stage", "heavy-lifter"):
        assert [p.keys for p in Design.load(name).parts.values() if p.kind == "separator"] == [["space"]]
    row = {"y": 0, "rot": 0, "toggle": False, "layout": 6}
    parts.SAVE_DIR.mkdir(exist_ok=True)
    for other, key in ((["g"], "space"), (["space"], "b")):       # unless Space already does something else
        (parts.SAVE_DIR / "old.json").write_text(json.dumps([{**row, "kind": "command", "x": 0, "keys": []},
            {**row, "kind": "separator", "x": 1, "keys": ["b"]}, {**row, "kind": "field", "x": 2, "keys": other}]))
        assert Design.load("old").parts[1, 0].keys == [key]


# ---------------------------------------------------------------- warp drive

def warping(*things, ship="voyager", warm=True):
    w = empty_space(Craft(Design.load(ship).flight_parts(), (0, 0), 0.0, (10.0, 5.0)))
    w.asteroids = [Asteroid(w.player.pos + at, (0, 0), 3) for at in things]
    w.press("t")
    if warm and w.warp:
        w.asteroids, things = [], w.asteroids
        run(w, warp.WARM_UP + 2 * DT)
        for a in things:
            a.pos = a.pos + (10 * w.time, 5 * w.time)
        w.asteroids = things
    return w


def test_warp_drive_warms_up_first_and_can_be_called_off_for_free():
    w = warping(warm=False)
    full = w.player.charge()
    w.hold(set(), None, w.player.pos + (50, 0), "1")
    w.step()
    pilot(w, 0.9 * warp.WARM_UP, "forward")
    assert w.warp and w.warp.warming > 0 and w.player.charge() >= full - 1 and not w.bullets
    assert np.hypot(*w.player.vel) < 200 and w.player.vel[1] > 6            # its engines still work
    w.press("t")
    assert w.warp is None and w.player.charge() >= full - 1
    w = warping()
    assert w.warp.warming == 0 and w.player.charge() == pytest.approx(full - warp.COST, abs=6)


def test_warp_goes_where_you_click_for_a_short_time_and_costs_a_lot():
    w = warping()
    start, n = w.player.pos.copy(), len(w.player.parts)
    w.course = droplet.Course(start + (900.0, 300.0))
    run(w, 3.6)
    assert w.warp and np.hypot(*(w.player.pos - start - (900, 300))) < 12 and np.hypot(*w.player.vel) < 30
    run(w, 1)
    assert w.warp and w.player.charge() == pytest.approx(400 - warp.COST, abs=6)       # no sun in there
    run(w, warp.LASTS - 4.4)
    assert w.warp is None and len(w.player.parts) == n
    np.testing.assert_allclose(w.player.vel, (10, 5), atol=0.5)             # back to the speed it had


def follow(w, degrees, seconds):
    """Keep the click held in this direction."""
    a = math.radians(degrees)
    for _ in range(int(seconds / DT)):
        if w.warp:
            w.course = droplet.Course(w.player.pos + 700 * np.array([math.cos(a), math.sin(a)]))
        w.step()


def turned(degrees, ship="voyager", slow=False):
    """Fly straight at full speed, then click this far to the side."""
    w = warping(ship=ship)
    c = w.player
    follow(w, 0, 1.7)
    assert np.hypot(*w.player.vel) > 650 and w.player.stress.max() < 0.01   # straight on is free
    if slow:
        w.course = droplet.Course(w.player.pos + (60.0, 0.0))
        run(w, 1.0)
    follow(w, degrees, 0.5)
    return w, len(c.parts)


@pytest.mark.parametrize("side", (1, -1))
def test_sharp_turns_in_warp_break_the_ship_and_gentle_ones_do_not(side):
    w, n = turned(8 * side)
    assert w.warp and len(w.player.parts) == n and w.player.stress.max() > 0.05
    w, n = turned(90 * side)
    assert w.warp is None and (w.player is None or len(w.player.parts) < n / 2)
    assert all(np.hypot(*c.vel) < 60 for c in w.crafts)                     # everything falls out of the bubble
    w, n = turned(90 * side, slow=True)                                     # slowing down first makes the same turn safe
    assert w.warp and len(w.player.parts) == n


def test_lines_show_the_turn_that_the_ship_survives():
    w, n = turned(0)
    assert 0.1 < w.warp.safe[1] < 0.6
    for share, holds in ((0.9, True), (1.6, False)):
        w, n = turned(0)
        follow(w, math.degrees(w.warp.heading + share * w.warp.safe[1]), 0.5)
        assert (w.player is not None and len(w.player.parts) == n) == holds


def test_anything_the_bubble_touches_is_lethal_but_unharmed():
    w = warping((300.0, 0.0))
    rock = w.asteroids[0]
    w.course = droplet.Course(w.player.pos + (600.0, 0.0))
    run(w, 3)
    assert w.player is None and rock in w.asteroids and "Hit an asteroid at warp speed" in w.events and w.warp is None
    w = World(Design.load("voyager").flight_parts(), "orbit")
    w.populate, w.asteroids = (lambda: None), []
    w.press("t")
    run(w, 2.6)
    w.course = droplet.Course(w.home.pos)
    run(w, 3)
    assert w.player is None and any("Hit Home" in e for e in w.events)


def test_when_warp_is_refused_and_what_it_switches_off():
    w = warping((8.0, 0.0))
    assert w.warp is None and "Too close to an asteroid to warp" in w.events
    w = warping()
    rounds = w.player.ammo()
    w.hold({"w"}, 1, w.player.pos + (50, 0), "1", (0, 500.0))
    w.step()
    assert not w.bullets and w.player.ammo() == rounds and w.player.spin == 0
    w.press("t")                                       # the key again bursts it
    assert w.warp is None
    w.press("t")
    run(w, 3)
    w.press("t")
    w.press("t")
    assert w.warp is None and any("battery charge" in e for e in w.events)
    landed = World(Design.load("voyager").flight_parts())
    run(landed, 1)
    landed.press("t")
    assert landed.warp is None


def test_held_click_from_the_warm_up_keeps_steering(monkeypatch):
    f, screen = flying("voyager", monkeypatch, (900, 100))
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t))
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(900, 100)))
    for _ in range(int(3.5 / DT)):
        f.world.asteroids = []
        f.update(DT)
        f.draw(screen)
    assert f.trigger and f.world.warp and np.hypot(*f.world.player.vel) > 100 and not f.world.bullets


def test_clicks_steer_the_bubble_and_do_not_fire_afterwards(monkeypatch):
    f, screen = flying("voyager", monkeypatch, (900, 100))
    f.world.asteroids = []
    f.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t))
    for _ in range(int(2.6 / DT)):
        f.update(DT)
    f.world.asteroids = []
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(900, 100)))
    assert f.world.warp and f.world.course and f.world.course.thing is None
    rounds = f.world.player.ammo()
    f.update(DT)
    f.draw(screen)
    assert f.world.player.vel[1] > 0
    f.world.warp.end(f.world)
    for _ in range(5):
        f.update(DT)
    assert not f.world.bullets and not f.world.beams and f.world.player.ammo() == rounds


# ---------------------------------------------------------------- plasma cannon and a stronger force field

def test_plasma_goes_through_a_ship_and_burns_each_part_on_its_way_once():
    ship = [Part("command", 0, 0), *(Part("armor", 0, y) for y in (1, 2, 3, -1, -2)), Part("strut", 4, 0), *(Part("strut", x, 0) for x in (1, 2, 3))]
    w = empty_space(Craft(ship, (0, 0)))
    bolt = weapons.Plasma(w.player.world_parts()[3] + (0, 20.0), np.array([0, -weapons.PLASMA_SPEED]), True)
    w.bullets = [bolt]
    run(w, 0.6)
    assert bolt in w.bullets and bolt.pos[1] < w.player.world_parts()[:, 1].min() - 5       # out on the other side
    line = [p for p in w.player.parts if p.x == 0 and p.kind == "armor"]
    assert all(0 < p.damage < 0.15 for p in line) and w.player.parts[0].damage > 0
    assert line[2].damage > line[4].damage                             # it cools on the way
    assert next(p for p in w.player.parts if p.x == 4).damage == 0


def test_plasma_cannon_runs_on_battery_and_is_slow():
    w = armed(Part("plasma", 0, 1, keys=["6"]))
    foe = Craft([Part("command", 0, 0), Part("tank", 0, 1)], w.player.pos + (0, 60.0))
    w.crafts.append(foe)
    foe.command.used = False
    w.hostile_wait = math.inf
    run(w, 0.1, fire="6", aim=(0, 60))
    assert len(w.bullets) == 1 and w.player.charge() == pytest.approx(200 - weapons.PLASMA_COST, abs=1)
    assert np.hypot(*(w.bullets[0].vel - w.player.vel)) < 0.6 * weapons.BULLET_SPEED
    run(w, 1, fire="6", aim=(0, 60))
    assert len(w.bullets) == 1                       # still reloading
    w.player.batteries[0].charge = 5
    run(w, 1, fire="6", aim=(0, 60))
    assert len(w.bullets) == 1 and w.player.charge() == pytest.approx(5, abs=1)


def test_plasma_burns_through_asteroids_and_stops_at_the_ground():
    w = armed()
    rocks = [Asteroid(w.player.pos + (100.0 + 20 * k, 100.0), (0, 0), 2) for k in range(3)]
    w.asteroids = list(rocks)
    w.bullets = [weapons.Plasma(w.player.pos + (80.0, 100.0), np.array([weapons.PLASMA_SPEED, 0]), False)]
    run(w, 1)
    assert all(a.damage > 0 or a not in w.asteroids for a in rocks) and w.bullets
    w = World(Design.load("scout").flight_parts(), "orbit")
    w.populate, w.asteroids = (lambda: None), []
    w.bullets = [weapons.Plasma(w.home.pos + (0, w.home.radius + 30.0), np.array([0, -weapons.PLASMA_SPEED]), False)]
    run(w, 1)
    assert not w.bullets


def test_force_field_softens_direct_hits_of_every_projectile():
    def harm(kind, on):
        w = armed(Part("field", 0, 1, keys=["g"]), Part("armor", 1, 0), Part("armor", -1, 0))
        if on:
            w.press("g")
            run(w, DT)
        here, way = w.player.pos + (0, 60.0), np.array([0, -1.0])
        if kind == "slug":
            w.slugs = [rail.Slug(here, way * rail.TOP_SPEED / 2)]
            while w.slugs[0].pos[1] > w.player.pos[1] + w.player.radius + 5:
                w.step()
            return np.hypot(*(w.slugs[0].vel - w.player.vel)) ** 2
        if kind == "blast":
            missiles.blast(w, w.player.pos + (0, 9.0), np.zeros(2))
        else:
            w.bullets = [(weapons.Bullet if kind == "bullet" else weapons.Plasma)(here, way * kind_speed[kind], True)]
            run(w, 1.2)
        return sum(p.damage for p in w.player.parts)
    kind_speed = {"bullet": weapons.BULLET_SPEED, "plasma": weapons.PLASMA_SPEED}
    for kind, most in (("bullet", 0.25), ("plasma", 0.8), ("slug", 0.75), ("blast", 0.75)):
        bare, shielded = harm(kind, False), harm(kind, True)
        assert 0 < shielded < most * bare, kind


# ---------------------------------------------------------------- weapon numbers, deleting ships, the giant planet

def weapon_keys(design):
    return {p.kind: p.keys for p in design.parts.values() if p.weapon}


def test_weapons_are_numbered_without_gaps_in_menu_order():
    d = Design("new")
    for x, kind in enumerate(("plasma", "harpoon", "laser", "strut"), 1):
        d.place(kind, x, 0)
    assert weapon_keys(d) == {"laser": ["1"], "harpoon": ["2"], "plasma": ["3"]}
    d.place("gun", 0, 1)
    assert weapon_keys(d) == {"gun": ["1"], "laser": ["2"], "harpoon": ["3"], "plasma": ["4"]}
    d.remove(3, 0)
    assert weapon_keys(d) == {"gun": ["1"], "harpoon": ["2"], "plasma": ["3"]}
    assert weapon_keys(Design.load("corsair")) == {"gun": ["1"], "laser": ["2"], "missile": ["3"], "plasma": ["4"]}


def test_picked_weapon_keys_stay_and_their_number_is_skipped():
    e = quiet_editor()
    e.design = Design("mine")
    for x, kind in enumerate(("gun", "laser", "harpoon"), 1):
        e.design.place(kind, x, 0)
    e.changed()
    pick = lambda x, key: (e.set("selected", [e.design.parts[x, 0]]), e.bind(key))
    pick(3, "1")
    assert weapon_keys(e.design) == {"harpoon": ["1"], "gun": ["2"], "laser": ["3"]}
    pick(1, "q")
    e.save()
    assert weapon_keys(Design.load("mine")) == {"harpoon": ["1"], "gun": ["q"], "laser": ["2"]}
    e.clear_keys()                               # back to a number
    assert weapon_keys(e.design) == {"harpoon": ["1"], "gun": ["2"], "laser": ["3"]}


def quiet_editor():
    pygame.init()
    pygame.display.set_mode((1280, 800))
    return Editor(lambda *a: None, SimpleNamespace(play=lambda *a: None, update=lambda *a: None))


def test_saved_ships_can_be_deleted_but_starter_ships_stay():
    e = quiet_editor()
    e.new()
    mine = e.design.name
    e.save()
    e.open("scout")
    e.design.place("strut", 5, 5)
    e.save()
    assert e.saved == {mine, "scout"} and (5, 5) in Design.load("scout").parts
    e.scroll = len(e.names) - 1                  # so that only the last ships are listed

    def press(name, label):
        """Click a button in the row of this ship."""
        e.scroll = e.names.index(name)
        e.draw(pygame.display.get_surface())
        rows = [b for b in e.buttons.items if b[0].x < 220 and b[0].width in ((26,) if label == "x" else (44,))]
        rect = rows[0 if label in ("x", "Yes") else 1][0]
        e.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))

    press(mine, "x")
    assert e.doomed == mine
    press(mine, "No")
    assert e.doomed is None and mine in Design.names()
    press(mine, "x")
    press(mine, "Yes")
    assert mine not in e.names and e.design.name == "scout"
    press("scout", "x")
    press("scout", "Yes")
    assert "scout" in e.names and (5, 5) not in e.design.parts and not e.saved
    Design.delete("scout")                       # there is nothing of the pilot's left to delete
    assert Design.load("scout").parts


# ---------------------------------------------------------------- tractor beam

def beaming(*things, beams=1, charge=None):
    """A ship with tractor beams, in empty space with these asteroids."""
    w = armed(*(Part("tractor", x, 0, keys=["6"]) for x in (1, -1)[:beams]))
    w.asteroids = list(things)
    for a in things:
        a.pos = a.pos + w.player.pos
    if charge is not None:
        w.player.batteries[0].charge = charge
    return w


@pytest.mark.parametrize("size", [1.5, 4.0, 7.0])
def test_tractor_beam_pulls_a_rock_in_and_stops_it_at_the_ship(size):
    rock = Asteroid((0, 90.0), (6.0, 0), size)
    w = beaming(rock)
    parts_before, total = len(w.player.parts), rock.mass * rock.vel + w.player.mass * w.player.vel
    for _ in range(int(9 / DT)):
        w.hold(set(), 0, rock.pos, "6")
        w.step()
    gap = np.hypot(*(rock.pos - w.player.pos)) - size - w.player.radius
    assert 0 < gap < 5 and np.hypot(*(rock.vel - w.player.vel)) < 1
    assert len(w.player.parts) == parts_before
    assert rock.mass * rock.vel + w.player.mass * w.player.vel == pytest.approx(total, abs=1e-6)
    w.hold(set(), 0, rock.pos, None)
    w.step()
    run(w, 2, turn=0)
    assert w.tractor.body(w) is rock and not w.tractor.pulling      # let go of the button, and it stays held there
    assert np.hypot(*(rock.pos - w.player.pos)) - size - w.player.radius == pytest.approx(gap, abs=1)


def test_tractor_beam_holds_a_rock_in_place_while_the_ship_moves():
    rock = Asteroid((0, 60.0), (8.0, 3.0), 3.0)
    w = beaming(rock)
    tractor.hold(w, rock.pos)
    w.player.vel = w.player.vel + (0, 5.0)
    before = w.player.charge()
    run(w, 5, turn=0)
    assert rock.pos - w.player.pos == pytest.approx([0, 60], abs=1)
    assert before - w.player.charge() == pytest.approx(5 * tractor.HOLD_POWER, rel=0.05)
    tractor.hold(w, rock.pos)
    assert w.tractor is None                                # the second click lets go


def test_tractor_beam_needs_charge_and_reach():
    rock = Asteroid((0, 60.0), (0, 0), 3.0)
    w = beaming(rock, charge=6.0)
    run(w, 2, turn=0, aim=(0, 60), fire="6")
    assert w.tractor is None and any("Battery empty" in e for e in w.events)
    far = Asteroid((0, tractor.REACH + 40.0), (0, 0), 3.0)
    w = beaming(far)
    run(w, 1, turn=0, aim=(0, tractor.REACH + 40), fire="6")
    assert w.tractor is None and not far.vel.any()


def test_tractor_beam_works_with_the_mouse_on_a_ship(monkeypatch):
    f, screen = flying("whaler", monkeypatch, (700, 430 - 290))
    w = f.world
    foe = Craft(Design.load("raider", parts.ENEMY_DIR).flight_parts(), w.player.pos + (0, 45.0), 0.0, w.player.vel.copy())
    w.crafts.append(foe)
    w.boss = SimpleNamespace(alive=lambda w: True, core=foe.command, craft=lambda w: foe, update=lambda *a: None)          # it does not steer
    send = lambda kind, **data: f.handle(pygame.event.Event(kind, **data))
    send(pygame.KEYDOWN, key=pygame.K_3)
    send(pygame.MOUSEBUTTONDOWN, button=1, pos=(700, 140))
    for _ in range(60):
        f.update(DT)
        f.draw(screen)
    assert w.tractor and w.tractor.pulling and math.hypot(*(foe.pos - w.player.pos)) < 40
    send(pygame.MOUSEBUTTONUP, button=1, pos=(700, 140))
    place = foe.pos - w.player.pos
    send(pygame.KEYDOWN, key=pygame.K_1)                                                               # the guns are free now
    for _ in range(60):
        f.update(DT)
    f.draw(screen)
    assert w.tractor and not w.tractor.pulling and math.hypot(*(foe.pos - w.player.pos - place)) < 6
    send(pygame.KEYDOWN, key=pygame.K_3)
    send(pygame.MOUSEBUTTONDOWN, button=3, pos=(700, 140))
    assert w.tractor is None


@pytest.mark.parametrize("way", [(1, 0), (0, 1), (0, -1)])
def test_tractor_beam_throws_a_rock_where_the_mouse_is(way):
    """Also past the ship, which the beam then swings the rock around first."""
    rock = Asteroid((0, 20.0), (0, 0), 2.5)
    w = empty_space(Craft(Design.load("whaler").flight_parts(), (0, 0)))
    w.asteroids, rock.pos = [rock], rock.pos + w.player.pos
    tractor.hold(w, rock.pos)
    run(w, 1, turn=0)
    charge, total = w.player.charge(), rock.mass * rock.vel + w.player.mass * w.player.vel
    parts_before, mark = len(w.player.parts), w.player.pos + np.array(way) * 100.0
    nearest = math.inf
    for k in range(int(9 / DT)):
        w.hold(set(), 0, mark, "3" if k < 120 else None)
        w.step()
        nearest = min(nearest, np.hypot(*(rock.pos - mark)))
    assert nearest < 8 and w.tractor is None and charge >= w.player.charge()
    assert rock.mass * rock.vel + w.player.mass * w.player.vel == pytest.approx(total, abs=1e-6)
    assert len(w.player.parts) == parts_before


def test_thrown_rock_leads_a_moving_enemy_and_wrecks_it(monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    rock = Asteroid((0, 20.0), (0, 0), 3.0)
    w = beaming(rock, beams=2)
    foe = Craft(Design.load("raider", parts.ENEMY_DIR).flight_parts(), w.player.pos + (-60.0, 90), 0.0, (12.0, 0))
    w.crafts.append(foe)
    tractor.hold(w, rock.pos)
    run(w, 0.5, turn=0)
    for _ in range(int(6 / DT)):
        w.hold(set(), 0, w.radar.tracks[id(foe.command)].thing.pos if id(foe.command) in w.radar.tracks else foe.pos, "6" if w.tractor else None)
        w.step()
    assert w.kills == 1 or sum(len(c.parts) for c in w.crafts if foe.command in c.parts) < len(foe.parts)


# ---------------------------------------------------------------- flying saucers

def saucer_world(*rocks):
    w = empty_space(Craft(Design.load("corsair").flight_parts(), (0, 0)))
    c = hostiles.spawn(w, "saucer", w.player.pos + (0, 95.0), (0, 0))
    c.command.saucer.wait = 0.0
    w.asteroids = [Asteroid(c.pos + at, (0, 0), 2.0) for at in rocks]
    return w, c, c.command.saucer


def test_saucer_throws_rocks_at_the_player(monkeypatch):
    monkeypatch.setattr(saucers, "ROCK_SHARE", 1.0)
    random.seed(3)
    w, c, pilot = saucer_world((20.0, 10))
    rock, held, best = w.asteroids[0], 0, math.inf
    for _ in range(int(10 / DT)):
        w.step()
        held += pilot.beam is not None
        if pilot.beam is None and held:
            best = min(best, np.hypot(*(rock.pos - w.player.pos)) - w.player.radius - rock.radius)
    assert held * DT > saucers.AIM_TIME and best < 2


def test_saucer_pulls_the_player_in_for_a_while():
    w, c, pilot = saucer_world()
    run(w, 1.2, turn=0)
    assert pilot.beam and pilot.beam.thing is w.player.command
    assert float((w.player.vel - 0) @ (c.pos - w.player.pos)) > 0 and np.hypot(*w.player.vel) > 3
    pulled = 0
    for _ in range(int(4 / DT)):
        w.step()
        pulled += pilot.beam is not None
    assert pulled * DT < saucers.PULL_TIME


def test_a_saucer_stays_whole_until_it_breaks_all_at_once():
    w, c, pilot = saucer_world()
    pilot.wait = 99.0
    size, hits = len(c.parts), 0
    while c in w.crafts:
        assert len(c.parts) == size and c.solid.all()
        w.bullets = [weapons.Bullet(c.pos + (20.0, 0.3), c.vel + (-220.0, 0), False)]
        for _ in range(12):
            w.step()
        hits += 1
        assert hits < 40
    assert hits > 10 and w.kills == 1
    run(w, 0.1)
    assert all(x is w.player for x in w.crafts)                      # no pieces left over


@pytest.mark.parametrize("threat", ["plasma", "blast", "crash"])
def test_one_hit_never_breaks_a_fresh_saucer(threat):
    w, c, pilot = saucer_world()
    pilot.wait = 99.0
    if threat == "plasma":
        w.bullets = [weapons.Plasma(c.pos + (12.0, 0), c.vel + (-110.0, 0), False)]
    elif threat == "blast":
        missiles.blast(w, c.pos + (3.0, 0), c.vel)
    else:
        w.break_up(c, [0, 1, 2, 3, 4], [0])
        w.break_up(c, [0, 1, 2, 3, 4], [0])                          # the same crash, a moment later
    run(w, 0.3)
    assert c in w.crafts and len(c.parts) == 9 and 0.1 < c.owner.hurt < 1


def test_a_saucer_shoots_in_all_directions():
    w, c, _ = saucer_world()
    gun = next(i for i, p in enumerate(c.parts) if p.kind == "gun")
    for way in ((0, 50.0), (0, -50.0), (50.0, 0), (-50.0, 0)):
        c.aim = c.pos + way
        assert weapons.can_fire(c, gun)


def test_saucer_mission_sends_six(monkeypatch):
    monkeypatch.setattr(saucers, "steer", lambda *args: None)
    w = mission("saucers", "corsair")
    w.player.pos = w.player.pos + (0, 400.0)
    w.player.vel = np.zeros(2)
    most = 0
    for _ in range(int(40 / DT)):
        w.step()
        foes = hostiles.enemies(w)
        most = max(most, len(foes))
        assert all(f.command.saucer for f in foes)
        if w.time % 6 < DT:
            for f in foes:
                w.hurt(f, f.parts.index(f.command), 9)
    assert w.mission.done and w.kills == 6 and most == 2


# ---------------------------------------------------------------- wheels, and cows

def buggy():
    w = World(Design.load("buggy").flight_parts())
    w.populate, w.most_hostiles = lambda: None, 0
    return w, Computer()


def lean(w):
    """How far the car leans over, in radians."""
    up = w.player.pos - w.home.pos
    return abs((w.player.angle - math.atan2(-up[0], up[1]) + math.pi) % (2 * math.pi) - math.pi)


@pytest.mark.parametrize("way, sign", (("right", -1), ("left", 1)))
def test_car_drives_both_ways_brakes_and_stays_parked(way, sign):
    w, computer = buggy()
    n = len(w.player.parts)
    pilot(w, 12, way, computer)
    c, up = w.player, w.player.pos - w.home.pos
    assert c.rolling and np.hypot(*c.vel) > 30 and np.sign(cross(up, c.vel)) == sign
    pilot(w, 11, "back", computer)
    pilot(w, 3, "", computer)
    assert np.hypot(*w.player.vel) < 0.3 and lean(w) < 0.1 and len(w.player.parts) == n
    assert sum(p.fuel for p in w.player.parts) == pytest.approx(sum(p.type.fuel for p in w.player.parts))


def test_car_goes_round_the_whole_planet():
    w, computer = buggy()
    n, seen = len(w.player.parts), set()
    for _ in range(115):
        pilot(w, 1, "right", computer)
        up = w.player.pos - w.home.pos
        seen.add(int(math.degrees(math.atan2(up[1], up[0])) // 45))
    assert len(seen) == 8 and len(w.player.parts) == n


def test_car_jumps_and_lands_on_its_wheels():
    w, computer = buggy()
    n = len(w.player.parts)
    pilot(w, 5, "right", computer)
    pilot(w, 1.5, "right,forward", computer)
    assert not w.player.landed
    pilot(w, 8, "", computer)
    assert w.player.rolling and lean(w) < 0.1 and len(w.player.parts) == n


def test_car_rolls_back_onto_its_wheels():
    w, computer = buggy()
    w.player.pos, w.player.angle = w.player.pos + (0, 2.0), 2.0
    pilot(w, 8, "", computer)
    assert w.player.rolling and lean(w) < 0.1


def test_hover_key_brakes_a_car():
    w, computer = buggy()
    pilot(w, 4, "right", computer)
    computer.choose(w, "hover")
    pilot(w, 4, "", computer)
    assert np.hypot(*w.player.vel) < 0.3 and computer.mode is None


def rustled(seconds=20):
    """The farm, with one saucer that has had time to take somebody."""
    random.seed(4)
    np.random.seed(4)
    w = mission("farm", "buggy")
    c = hostiles.spawn(w, "saucer", w.bodies[0].pos + (150.0, 520.0), np.zeros(2))
    for _ in range(int(seconds / DT)):
        w.player.pos, w.player.vel = np.array([0.0, -423.0]), np.zeros(2)        # out of the way
        w.step()
        if w.herd.taken and seconds == 20 or w.herd.gone:
            break
    return w, c


def test_saucer_takes_somebody_who_floats_down_when_it_is_shot():
    w, c = rustled()
    assert w.herd.taken == 1 and len(w.herd.animals) == 24
    w.hurt(c, 0, 9)
    w.mission.wait = 99                          # and no other one comes
    run(w, 15)
    assert w.herd.taken == 0 and all(a.height == 0 and a.saucer is None for a in w.herd.animals)


def test_full_saucer_leaves_with_its_catch():
    w, c = rustled(90)
    assert c not in w.crafts and w.herd.gone == 3 and len(w.herd.animals) == 21


def test_later_every_second_saucer_is_after_the_cows():
    w = mission("saucers", "corsair")
    c = [hostiles.spawn(w, "saucer", np.array([0.0, 1000.0 + 50 * k]), np.zeros(2)) for k in range(4)]
    assert [x.command.saucer.rustler for x in c] == [False, True, False, True]


# ---------------------------------------------------------------- the giants

def giants(ship="corsair"):
    random.seed(2)
    np.random.seed(2)
    w = mission("carrier", ship)
    w.step()
    return w


def test_giants_walk_shoot_and_go_down_one_by_one():
    w = giants()
    g, head = w.boss.crew[1], w.boss.crew[1].body[1]
    assert w.boss.hull(w) == 1 and math.hypot(*(head.pos - w.bodies[0].pos)) > w.bodies[0].radius + 25
    w.player.pos, w.player.vel = g.pos + 200 * g.up, np.zeros(2)
    g.wait = 0.0
    g.update(w, DT)
    assert w.bullets[-1].hostile and w.bullets[-1].touched >= set(g.body)
    w.bullets.clear()
    w.wear_down(head, 10.0, np.array([1.0, 0]))
    w.wear_down(g.body[0], 10.0, np.array([1.0, 0]))
    assert g.health == visitors.HEALTH - 30                              # the head is the weak spot
    w.wear_down(head, visitors.HEALTH, np.array([1.0, 0]))
    assert len(w.boss.standing) == 2 and not set(g.body) & set(w.asteroids) and not w.mission.done
    for g in w.boss.standing:
        w.wear_down(g.body[1], visitors.HEALTH, np.array([1.0, 0]))
    w.step()
    assert "giant saucer" in w.mission.goal.text(w) and not w.mission.done
    w.hurt(w.boss.craft(w), 0, 9 * visitors.HULL)
    w.step()
    assert w.boss.craft(w) is None and w.boss.hull(w) == 0 and w.mission.done


def test_giant_saucer_stays_in_one_piece_until_it_is_beaten():
    w = giants()
    craft = w.boss.craft(w)
    size = len(craft.parts)
    w.break_up(craft, [1, 2], [0])
    w.break_up(craft, [1, 2], [0])                                       # the same impact, a moment later
    assert w.boss.craft(w) is craft and len(craft.parts) == size and w.boss.health == visitors.HULL - 5
    assert craft.radius > 20
    w.player.pos, w.player.vel = craft.pos + 150 * w.boss.crew[1].up, np.zeros(2)
    for _ in range(int(8 / DT)):
        w.step()
        if any(b.hostile for b in w.bullets):
            break
    assert any(b.hostile for b in w.bullets)


def test_giants_kick_ships_that_come_too_close():
    w = giants()
    g = w.boss.crew[0]
    w.player.pos, w.player.vel, w.player.landed = g.body[0].pos + (1.0, 0.0), np.zeros(2), False
    g.update(w, DT)
    assert math.hypot(*w.player.vel) > 20


def test_a_big_ship_with_hardly_anything_left_blows_up():
    w = mission("mothership", "longbow")
    w.player.pos = w.player.pos + (0.0, 3000.0)
    w.step()
    last = 1.0
    for _ in range(80):
        craft = w.boss.craft(w)
        if craft is None:
            break
        far = max((i for i in range(len(craft.parts)) if craft.parts[i] is not w.boss.core), key=lambda i: np.hypot(*craft.r[i]))
        w.hurt(craft, far, 99)                          # from the outside in, and never the command module
        assert w.boss.hull(w) <= last
        last = w.boss.hull(w)
        w.step()
    assert w.boss.craft(w) is None and w.mission.done


def test_wear_shows_on_the_health_of_a_big_ship():
    w = mission("mothership", "longbow")
    w.boss.craft(w).parts[3].damage = 0.5
    assert 0.9 < w.boss.hull(w) < 1


# ---------------------------------------------------------------- scenes before boss fights

@pytest.mark.parametrize("skip", (False, True))
@pytest.mark.parametrize("key", list(intro.SCENES))
def test_a_scene_plays_before_each_boss_fight_and_the_world_waits(key, skip, monkeypatch):
    f, screen = campaign_flight(monkeypatch, key)
    w, scene = f.world, f.intro
    assert f.scene is scene
    plain = mission(key, "corsair")
    spot, age, seconds = w.player.pos.copy(), w.mission.rested, 0.0
    for k in range(int(20 / DT)):
        f.update(DT)
        seconds += DT
        if k % 40 == 0:
            f.draw(screen)
        if skip and k == 30:
            f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(700, 400)))
        if f.intro is None:
            break
        assert w.mission.rested == age and (w.player.pos == spot).all()
    assert f.intro is None and seconds < (2.5 if skip else 15)
    for _ in range(3):
        f.update(DT)
    f.draw(screen)
    assert f.scene is None and w.mission.rested > age
    if key == "carrier":
        assert all(g.tall == visitors.GIANT for g in w.boss.crew) and w.boss.craft(w).scale == visitors.WIDE_SAUCER
    if key == "queen":
        assert w.queen.heave == 0
    if key == "mothership":
        assert np.hypot(*(w.boss.craft(w).pos - plain.boss.craft(plain).pos)) < 10


def test_missions_without_a_boss_start_right_away(monkeypatch):
    for m in missions.MISSIONS:
        if m.key not in intro.SCENES and m.key != "shotgun":
            f, _ = campaign_flight(monkeypatch, m.key)
            assert f.intro is None


def test_a_big_sign_warns_of_the_comet_at_the_start_and_at_the_end(monkeypatch):
    f, screen = campaign_flight(monkeypatch, "comet")
    f.intro, said = None, []
    monkeypatch.setattr(intro, "warning", lambda surf, time, title, line: said.append(line))
    f.update(DT)
    f.draw(screen)
    assert said
    said.clear()
    f.world.peril.threats[0].hits = 100.0
    f.draw(screen)
    assert not said
    f.world.peril.threats[0].hits = 30.0
    f.draw(screen)
    assert "0:30" in said[0]


# ---------------------------------------------------------------- the giant whale

def test_whale_swallows_a_ship_that_stays_put_and_rocks_on_the_way():
    random.seed(2)
    np.random.seed(2)
    w = mission("whale", "scout", "whale")
    w.asteroids = list(w.whale.body)             # and no spiders
    w.swarm.crawlers = []
    run(w, 120)
    assert w.player is None and any("swallowed" in e for e in w.events)
    run(w, 5)                                    # and swims on


def whale_ride(seconds, seed=1):
    """Harpoon the whale as it comes past, wind in, and sit on its back."""
    random.seed(seed)
    np.random.seed(seed)
    w = mission("whale", "whaler", "whale")
    w.asteroids = list(w.whale.body)
    computer, side = Computer(), 0
    for k in range(int(seconds / DT)):
        c, whale, push = w.player, w.whale, (0.0, 0.0)
        if whale.mood != "charge":
            side = 0
        gap = lambda b: np.hypot(*(b.pos - c.pos)) - b.radius
        piece = min(whale.body[1:7], key=gap)
        far, way = gap(piece), (piece.pos - c.pos) / np.hypot(*(piece.pos - c.pos))
        turn = None if whale.saddle else computer.fly(w, set())[1]
        if whale.mood == "charge" and not whale.saddle:              # get out of the way of its mouth
            aside = np.array([-whale.way[1], whale.way[0]])
            side = side or (1 if (c.pos - whale.mouth) @ aside > 0 else -1)
            turn, push = computer.point(c, aside * side, (0, 1)), (0.0, computer.able(w, c)["forward"])
        hooked = w.hooks and w.hooks[0].holding
        fire = "2" if not whale.saddle and (hooked or whale.mood != "charge" and far < 225 and k % 40 < 3) else None
        w.hold(set(), turn, c.pos + way * far + piece.vel * far / 240, fire, push)
        w.step()
        if w.whale.tamed or w.player is None:
            break
    return w


def test_whale_can_be_harpooned_ridden_and_tamed():
    w = whale_ride(90)
    whale = w.whale
    for s in list(w.swarm.crawlers):
        w.swarm.remove(w, s)
    w.step = lambda step=w.step: (setattr(w.swarm, 'most', 0), step())
    assert w.mission.stage == 0 and whale.tamed and len(w.player.parts) == len(Design.load("whaler").parts)
    goal = whale.body[0].pos + (0, 500.0)
    for _ in range(int(25 / DT)):                # it turns and swims to the mouse, with the ship on its back
        w.hold(set(), None, goal, None)
        w.step()
    assert np.hypot(*(whale.body[0].pos - goal)) < 250 and whale.saddle
    assert min(np.hypot(*(w.player.pos - b.pos)) - b.radius for b in whale.body) < w.player.radius + 3
    harpoon.release(w)
    run(w, 6)
    assert whale.saddle is None and w.player and len(w.player.parts) == len(Design.load("whaler").parts)


def test_tame_whale_eats_the_ships_that_come():
    random.seed(1)
    np.random.seed(1)
    w = whale_ride(90)
    w.populate = type(w).populate.__get__(w)     # the spiders need rocks
    for _ in range(int(120 / DT)):
        if w.mission.done or w.player is None:
            break
        for s in w.swarm.spiders if w.time % 5 < DT else ():      # somebody has to shoot them
            if s.parasite or s.part is not None:
                w.wear_down(s, spiders.HEALTH, np.zeros(2))
        prey = missions.loose_spider(w)
        w.hold(set(), None, w.whale.mouth + w.whale.way * 200 if prey is None else prey.copy(), None)
        w.step()
    assert w.mission.done and w.whale.eaten >= missions.PREY


@pytest.mark.parametrize("side", [0, 1])
def test_whale_pushes_rocks_back_with_its_fins_to_speed_up(side):
    w = mission("whale", "scout", "whale")
    w.player.pos = w.player.pos + (0, 5000.0)    # far away, and it is told to swim straight on
    q = w.whale
    q.decide = lambda *_: (q.heading, 30.0)
    q.speed, fin = 30.0, q.fins[side]
    root, _, _ = q.blade(fin)
    rock = Asteroid(root + q.way * 110 + perp(q.way) * fin.side * 90, (0, 0), 4)
    w.asteroids.append(rock)
    top = 0
    for _ in range(int(8 / DT)):
        w.step()
        top = max(top, q.speed)
    assert rock in w.asteroids and rock.vel @ q.way < -30            # it flies off backward
    assert top > 36                              # and the whale is faster for it


def test_whale_leaves_hooked_rocks_alone_and_shoves_others_aside():
    w = mission("whale", "scout", "whale")
    q = w.whale
    root, _, _ = q.blade(q.fins[0])
    hooked = Asteroid(root + perp(q.way) * 60, (0, 0), 3)
    w.asteroids.append(hooked)
    assert len(q.rocks_near(w, q.fins[0])) == 1
    w.hooks = [SimpleNamespace(catch=hooked)]
    assert not q.rocks_near(w, q.fins[0])
    w.hooks = []
    inside = Asteroid(q.body[4].pos + (5, 10), (0, 0), 3)
    w.asteroids.append(inside)
    q.plough(w)
    run(w, 1)
    assert all(np.hypot(*(inside.pos - b.pos)) > b.radius - 1 for b in q.body)


@pytest.mark.parametrize("piece, gap, least, most", [(1, 60, 6, 15), (1, 400, 100, 999), (5, 60, 100, 999)])
def test_only_close_rail_shots_to_the_head_can_kill_the_whale(piece, gap, least, most):
    w = mission("whale", "longbow", "whale")
    q = w.whale
    q.decide, q.eat, q.speed = lambda *_: (q.heading, 0.0), lambda *_: None, 0.0
    b = q.body[piece]
    out = perp(q.way)
    w.player.pos, w.player.vel = b.pos + out * (b.radius + gap), np.zeros(2)
    w.slugs = [rail.Slug(b.pos + out * (b.radius + 30), -out * rail.TOP_SPEED)]
    for _ in range(40):
        w.step()
    assert least < whale.HEALTH / (whale.HEALTH - q.health) < most       # slugs like this that it takes


def test_whale_pieces_stay_together_and_it_dies_as_a_whole():
    w = mission("whale", "corsair", "whale")
    w.player.pos = w.player.pos + (0, 900.0)
    run(w, 3)
    body = w.whale.body
    for a, b in zip(body, body[1:]):
        assert np.hypot(*(a.pos - b.pos)) == pytest.approx(whale.GAP)
    w.shatter(body[3], np.array([1.0, 0]))
    assert body[3] in w.asteroids and 0 < w.whale.health < whale.HEALTH
    w.wear_down(body[2], whale.HEALTH / whale.SOAK, np.array([1.0, 0]))
    run(w, 0.1)
    assert w.whale.dead and w.mission.done and all(b in w.asteroids for b in body)


# ---------------------------------------------------------------- atmosphere, the round world, the comet, the thing in the hole

def falling(height, speed, name="scout"):
    w = World(Design.load(name).flight_parts(), "orbit")
    w.populate, w.hostile_wait, w.asteroids = (lambda: None), math.inf, []
    w.player.pos, w.player.vel = w.home.pos + (0, w.home.radius + height), np.array([0.0, -speed])
    return w


def test_air_slows_a_fall_and_space_does_not():
    w = falling(140, 85)
    while altitude(w) > 15:
        w.step()
    assert np.hypot(*w.player.vel) < 0.93 * math.sqrt(85 ** 2 + 2 * 5 * 125)      # what it would be without air
    w = falling(400, 60)
    before = w.player.vel @ w.player.vel / 2 - w.home.mu / np.hypot(*(w.player.pos - w.home.pos))
    while altitude(w) > air.TOP + 5:
        w.step()
    after = w.player.vel @ w.player.vel / 2 - w.home.mu / np.hypot(*(w.player.pos - w.home.pos))
    assert after == pytest.approx(before, rel=5e-3) and w.player.wind == 0
    assert all(b.air == 0 for b in w.bodies if b.name != "Home")


def test_parts_behind_others_are_sheltered():
    spots = np.array([(0.0, 0), (0, 1), (0, 2), (1, 2)])
    up = air.exposure(spots, np.array([0.0, 1]))
    np.testing.assert_allclose(up, [air.SHELTERED, air.SHELTERED, 1, 1])


def test_path_ahead_takes_the_air_into_account():
    w = falling(120, 0)
    w.player.vel = np.array([60.0, -5])
    w.step()
    points, body = w.predict(w.player)
    w.home.air = 0.0
    airless, _ = w.predict(w.player)
    w.home.air = 1.0
    assert body is w.home
    while altitude(w) > 8:
        w.hold(set(), 0)
        w.step()
    with_air = min(np.hypot(*(w.player.pos - p)) for p in points)
    assert with_air < 70 and with_air < 0.6 * min(np.hypot(*(w.player.pos - p)) for p in airless)


def test_small_rocks_burn_up_and_slow_ones_do_not():
    w = falling(1000, 0)
    fast = Asteroid(w.home.pos + (0, w.home.radius + 160), (30, -90), 3)
    slow = Asteroid(w.home.pos + (200, w.home.radius + 60), (0, -10), 3)
    w.asteroids = [fast, slow]
    run(w, 4)
    assert fast not in w.asteroids and slow in w.asteroids and w.broken == 0


def test_comet_hits_home_unless_something_is_done():
    w = mission("comet", "corsair")
    p, w.asteroids = w.peril, [w.peril.comet]
    far = p.comet.pos - w.home.pos
    assert p.threats[0].hits == pytest.approx(comet.COMING, abs=3)
    assert np.hypot(*far) < 4200 and np.hypot(*p.comet.vel) < 20         # near enough to meet, and slow at first
    p.comet.pos, p.comet.vel = w.home.pos + far / np.hypot(*far) * 1400, -far / np.hypot(*far) * 60
    run(w, 14)
    assert p.struck and not w.mission.done and "again" in w.mission.goal.text(w)


def test_forecast_of_the_comet_comes_true():
    w = mission("comet", "corsair")
    p, w.asteroids, w.player = w.peril, [w.peril.comet], None
    run(w, comet.COMING - 4)
    assert not p.struck
    run(w, 8)
    assert p.struck


def test_pushing_the_comet_aside_wins():
    w = mission("comet", "corsair")
    p, w.asteroids = w.peril, [w.peril.comet]
    run(w, 1)
    assert not w.mission.done
    p.comet.vel = p.comet.vel + perp(p.comet.pos - w.home.pos) / np.hypot(*(p.comet.pos - w.home.pos)) * 27
    run(w, comet.SAFE + 1)
    assert w.mission.done and not p.threats


def test_comet_breaks_into_comets_and_then_into_harmless_rocks():
    w = mission("comet", "corsair")
    w.asteroids = [w.peril.comet]
    way = np.array([1.0, 0])
    w.shatter(w.peril.comet, way)
    assert len(w.peril.pieces) == 2
    while w.peril.pieces:
        w.shatter(w.peril.pieces[0], way)
    assert w.asteroids and all(a.size < comet.DANGEROUS for a in w.asteroids)
    run(w, comet.SAFE + 1)
    assert w.mission.done


def falling_comet(name="corsair", at=1000):
    """The comet mission just before the comet comes down."""
    w = mission("comet", name)
    c = w.peril.comet
    far = c.pos - w.home.pos
    c.pos, c.vel, w.asteroids = w.home.pos + far / np.hypot(*far) * at, -far / np.hypot(*far) * 60, [c]
    return w


def test_a_comet_that_hits_burns_the_planet_and_the_mission_is_lost(monkeypatch):
    f, screen = flying("corsair", monkeypatch, (900, 300))
    f.world = w = falling_comet()
    while not w.doom:
        f.update(DT)
    assert f.scene is w.doom and not w.doom.reached(w.base.pos) and w.player
    lost_at = None
    for n in range(60 * 16):
        f.update(DT)
        if n % 60 == 0:
            f.draw(screen)
        if w.player is None and lost_at is None:
            lost_at = n / 60
            assert w.doom.reached(w.base.pos)                       # the ship stood at the hangar when the wave came
    assert 2 < lost_at < doom.MEETS and w.doom.front == pytest.approx(math.pi)
    assert w.doom.over and f.scene is None and not w.mission.done and not f.recorded
    f.draw(screen)


def test_nothing_wins_the_comet_mission_after_a_hit():
    w = falling_comet()
    w.player.pos, w.player.vel = w.home.pos + (0.0, 2500.0), np.zeros(2)           # high enough to be spared
    w.peril.calm = comet.SAFE - 1                                                  # it looked as if it would miss
    run(w, 20)
    assert w.peril.struck and w.player is not None
    w.base.place(w.player)
    w.step()
    assert not w.at_base() and not w.mission.done


def test_comet_on_another_planet_does_no_harm_and_small_pieces_burn_up():
    w = falling_comet(at=1000)
    p = w.peril
    pebble = next(b for b in w.bodies if b.name == "Pebble")
    w.peril.comet.pos, w.peril.comet.vel = pebble.pos + (0.0, 260.0), np.array([0.0, -30.0])
    run(w, 5)
    assert not p.pieces and not w.doom and not p.struck
    w = falling_comet(at=900)
    crumb = w.peril.comet.piece(w.peril.comet.pos, w.peril.comet.vel, 9.0)
    w.asteroids = [crumb]
    lowest = math.inf
    while crumb in w.asteroids:
        w.step()
        lowest = min(lowest, w.altitude(crumb.pos, w.home))
    assert lowest > 30 and not w.doom


def lair(name="corsair", pos=(0.0, 400.0)):
    w = mission("kraken", name)
    w.arrival, w.asteroids = None, []                  # see test_a_black_ship_wakes_the_hole
    w.wake()
    w.kraken.regrows = False
    w.player.pos = np.array(pos)
    w.player.vel = np.array([w.bodies[0].orbit_speed(np.hypot(*pos)), 0.0])
    return w


def cut(w, arm):
    w.kraken.weak, w.kraken.spare, arm.health = 5.0, 9.0, 1.0
    w.wear_down(arm.joints[3], 2.0, np.zeros(2))


def test_arms_grab_the_ship_and_drag_it_in():
    random.seed(1)
    w = lair()
    held = False
    for _ in range(60 * 60):
        w.step()
        held |= w.kraken.holding(w.player)
        if w.player is None:
            break
    assert held and w.player is None


def test_arms_feed_the_hole_with_asteroids():
    random.seed(1)
    w = lair(pos=(0.0, 3000.0))
    rock = Asteroid((0.0, 350.0), (w.bodies[0].orbit_speed(350), 0.0), 4)      # it would stay in orbit
    w.asteroids.append(rock)
    before = w.bodies[0].radius
    run(w, 40)
    assert rock not in w.asteroids and w.bodies[0].radius > before


def grabbed():
    w = lair()
    arm = w.kraken.arms[1]
    arm.mood, arm.target, arm.tip = "hold", (w.player, w.player.parts[0]), w.player.pos.copy()
    w.step()
    assert w.kraken.holding(w.player)
    return w, arm


def test_a_hurt_arm_lets_go():
    w, arm = grabbed()
    w.kraken.weak = 5.0
    w.kraken.arms[1].hurt = kraken.FLINCH
    w.wear_down(arm.joints[5], 1.0, np.zeros(2))
    assert arm.alive and not w.kraken.holding(w.player)


def test_arms_can_only_be_hurt_after_the_open_eye_was_hit():
    w = lair(pos=(0.0, 900.0))
    k, arm = w.kraken, w.kraken.arms[0]
    run(w, 2)
    assert k.pupil not in w.asteroids                        # too far away, it does not even look
    w.wear_down(arm.joints[3], 5000.0, np.zeros(2))
    assert arm.alive and arm.health == kraken.HEALTH
    for _ in range(120):
        w.player.pos, w.player.vel = np.array([0.0, kraken.EYE_OPENS - 20]), np.zeros(2)
        w.step()
    assert k.pupil in w.asteroids and not k.weak and not any(j in w.asteroids for j in arm.joints)
    w.player.aim = k.hole.pos.copy()
    i = next(i for i, p in enumerate(w.player.parts) if p.kind == "laser")
    for a in k.arms:                                         # out of the way
        for j in a.joints:
            j.pos = np.array([0.0, -300.0])
    for _ in range(60 * 5):
        weapons.shine(w, w.player, i, DT)
    assert k.weak and k.pupil not in w.asteroids and arm.joints[3] in w.asteroids
    w.wear_down(arm.joints[3], 100.0, np.zeros(2))
    assert arm.health == kraken.HEALTH - 100
    w.player.pos = np.array([0.0, 1500.0])
    run(w, kraken.WEAK + 1)
    assert not any(j in w.asteroids for a in k.arms for j in a.joints)
    w.wear_down(arm.joints[3], 100.0, np.zeros(2))
    assert arm.health == kraken.HEALTH - 100


def test_flying_out_of_reach_breaks_free():
    w, arm = grabbed()
    w.player.pos = np.array([0.0, 1000.0])
    w.step()
    assert not w.kraken.holding(w.player) and arm.alive


def test_arms_grow_back_only_in_free_flight():
    w = lair(pos=(0.0, 1500.0))
    for arm in w.kraken.arms:
        assert not w.mission.done
        cut(w, arm)
    run(w, 1)
    assert w.kraken.phase == "swell" and w.mission.stage == 1 and not any(a.limb for a in w.asteroids)
    w = levels.make_world(Design.load("corsair").flight_parts(), "kraken")
    w.populate, w.hostile_wait = (lambda: None), math.inf
    cut(w, w.kraken.arms[0])
    assert not w.kraken.arms[0].alive
    run(w, kraken.REGROW + 1)
    assert w.kraken.arms[0].alive


def armless(gap):
    w = lair(pos=(0.0, gap))
    w.player.vel = np.zeros(2)
    for arm in w.kraken.arms:
        cut(w, arm)
    return w


def test_hole_swells_and_swallows_whoever_stays():
    near, far = armless(500.0), armless(1500.0)
    for w in (near, far):
        for _ in range(int((kraken.WARNING + kraken.SWELL_TIME) * 60)):
            if w.player:
                w.player.vel = np.zeros(2)                 # it does not even try to get away
            w.step()
    assert near.player is None and far.player is not None
    assert far.kraken.hole.radius == pytest.approx(kraken.SWOLLEN)


def test_hole_throws_small_ones_until_it_is_small_again():
    random.seed(2)
    w = armless(1500.0)
    k, sizes, most = w.kraken, [], 0
    for _ in range(60 * 90):
        w.player.pos, w.player.vel = np.array([0.0, 1500.0]), np.zeros(2)
        for entry in list(k.small):
            if entry[0].pos[1] > 1350:                     # not today
                entry[2] = kraken.SPAWN_TIME + 1
        w.step()
        most = max(most, len(k.small))
        if k.phase == "throw" and k.left not in [n for n, _ in sizes]:
            sizes.append((k.left, k.hole.radius))
        if k.phase == "beams":
            break
    assert k.hole.radius == pytest.approx(k.start) and not w.mission.done                      # as small as before it grew
    assert most > 0 and len(sizes) == kraken.THROWS + 1
    assert all(a[1] > b[1] for a, b in zip(sizes[1:], sizes[2:]))


def radiant(pos=(0.0, 330.0)):
    """The last boss when it has nothing left to throw."""
    w = lair(pos=pos)
    k = w.kraken
    for arm in k.arms:
        arm.gone = math.inf
    w.asteroids = [a for a in w.asteroids if getattr(a, "arm", None) is None]
    w.gravity = lambda points: np.zeros((len(points), 2))
    w.player.vel, k.phase, k.left = np.zeros(2), "beams", 0
    return w, k


def test_beams_only_trickle_at_first_and_then_burn():
    w, k = radiant()
    k.beams = [kraken.Beam(math.pi / 2)]
    run(w, kraken.TRICKLE - 0.1)
    assert all(p.damage == 0 for p in w.player.parts) and not k.beams[0].hot
    run(w, 0.4)
    assert k.beams[0].hot and max(p.damage for p in w.player.parts) > 0.1
    w, k = radiant()
    k.beams = [kraken.Beam(math.pi / 2)]
    w.player.pos = w.player.pos + (kraken.BEAM + w.player.radius + 2, 0.0)
    run(w, 3.5)
    assert all(p.damage == 0 for p in w.player.parts) and not k.beams


def test_its_eye_can_only_be_hurt_while_it_peeks_out_and_it_shrinks():
    w, k = radiant()
    w.wear_down(k.pupil, 50.0, np.zeros(2)) if k.pupil in w.asteroids else None
    assert k.will == kraken.WILL and k.pupil not in w.asteroids
    w.player.pos = np.array([0.0, 1000.0])
    k.to_come = 1
    run(w, 5)
    assert k.looking <= 0 and k.will == pytest.approx(kraken.WILL * (1 - 3 * kraken.SHED), rel=0.1)     # nobody is close
    sizes = [k.hole.radius]
    for _ in range(20):
        for _ in range(60 * 12):
            w.player.pos, w.player.vel = np.array([0.0, 330.0]), np.zeros(2)
            for p in w.player.parts:
                p.damage = 0
            w.step()
            if k.pupil in w.asteroids or k.phase != "beams":
                break
        if k.phase != "beams":
            break
        before = k.will
        w.wear_down(k.pupil, 5000.0, np.zeros(2))                    # even a slug only makes it shut its eye
        assert before - k.will == pytest.approx(kraken.PEEK_MOST) and k.pupil not in w.asteroids
        run(w, 0.5)
        sizes.append(k.hole.radius)
        if k.will <= 0:
            break
    assert 4 <= len(sizes) - 1 <= 6 and sizes == sorted(sizes, reverse=True) and k.phase == "judged"


def beaten():
    """The last boss, just after the pilot got the better of it."""
    random.seed(2)
    w, k = radiant((0.0, 200.0))
    k.will = 0.0
    run(w, 0.1)
    return w


def test_archangel_destroys_the_curse_and_the_hole_and_then_speaks():
    w = beaten()
    k, scene, parts = w.kraken, w.ending, len(w.player.parts)
    assert scene and w.mission.done and not scene.words and ending.SPEECH[0].startswith("Be not afraid")
    assert k.phase == "judged" and k.hole in w.bodies and not k.beams           # beaten, but still there
    run(w, ending.CURSE - 0.5)
    assert scene.chest_out and not scene.struck
    run(w, 1)
    assert scene.struck == 1 and not scene.chest_out and k.phase == "judged"
    run(w, ending.SMITE - ending.CURSE)
    assert scene.struck == 2 and k.phase == "fade"
    run(w, kraken.FADE)
    assert k.phase == "dead" and k.hole not in w.bodies and not scene.words
    said = []
    for _ in range(60 * 90):
        w.step()
        if scene.words and scene.words not in said:
            said.append(scene.words)
        if scene.over:
            break
    assert said == list(ending.SPEECH) and any("could not be saved" in line for line in said)
    assert scene.over and len(w.player.parts) == parts


def test_clicks_turn_the_pages_of_the_speech_and_the_view_comes_back(monkeypatch):
    f, screen = flying("corsair", monkeypatch, (900, 300))
    f.world = w = beaten()
    f.zoom = before = 3.0
    click = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(900, 300))
    clicks = 0
    for n in range(60 * 60):
        f.update(DT)
        if n % 60 == 0:
            f.draw(screen)
        if w.ending.words and w.ending.shown > 1:
            f.handle(click)
            clicks += 1
        if w.ending.over:
            break
    f.update(DT)
    assert n < 60 * 32 and clicks == len(ending.SPEECH)
    assert f.zoom == before and not f.pan.any() and not f.trigger and f.scene is None
    f.draw(screen)


def test_lightning_smites_ships_rocks_and_big_beasts(monkeypatch):
    f, screen = flying("archangel", monkeypatch, (900, 300))
    w = f.world
    w.hostile_wait, w.populate, w.asteroids = math.inf, lambda: None, []
    foe = hostiles.spawn(w, "gunboat", w.player.pos + (200.0, 80.0), np.zeros(2))
    rock = Asteroid(foe.pos + (0, 40.0), (0, 0), 6.0)           # it leaps on to this
    far = Asteroid(w.player.pos - (300.0, 0), (0, 0), 6.0)
    w.asteroids = [rock, far]
    monkeypatch.setattr(f, "pointer", lambda: foe.pos.copy())
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(900, 300)))
    f.update(DT)
    f.draw(screen)
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(900, 300)))
    assert w.course is None and w.kills == 1 and rock not in w.asteroids and far in w.asteroids and len(w.bolts) >= 2
    for _ in range(60):
        f.update(DT)
    assert not w.bolts
    lair = levels.make_world(Design("Archangel").flight_parts(), "kraken")
    arm, lair.kraken.weak = lair.kraken.arms[0], 5.0
    lair.kraken.harden(lair, False)
    before = arm.health
    lair.player.pos = arm.joints[-1].pos + (0, 100.0)
    lightning.smite(lair, lair.player, arm.joints[-1].pos)
    assert arm.health == before - kraken.HIT_MOST


def test_the_archangels_eyes_follow_the_mouse_and_not_what_is_near(monkeypatch):
    f, screen = flying("archangel", monkeypatch, (900, 300))
    f.world.asteroids = [Asteroid(f.world.player.pos + (90.0, 0), (0, 0), 6.0)]
    looks = []
    monkeypatch.setattr(archangel, "draw", lambda *a: looks.append(a[6]))
    for spot in ((900, 300), (100, 500)):
        monkeypatch.setattr(pygame.mouse, "get_pos", lambda spot=spot: spot)
        f.draw(screen)
    assert looks == [(900, 300), (100, 500)]


def test_lightning_stops_at_the_ground():
    w = levels.make_world(Design("Archangel").flight_parts(), "orbit")
    w.asteroids = []
    lightning.smite(w, w.player, w.home.pos)
    end = w.bolts[0].lines[0][-1]
    assert math.hypot(*(end - w.home.pos)) == pytest.approx(w.home.radius, abs=1)


def test_a_small_hole_kills_a_ship_that_does_not_dodge():
    random.seed(1)
    w = armless(1200.0)
    w.kraken.enter("throw")
    w.kraken.resize(kraken.SWOLLEN, 1.0)
    for _ in range(60 * 30):
        w.step()
        if w.player is None:
            break
    assert w.player is None


# ---------------------------------------------------------------- the ant lion

def dunes(gap, name="corsair"):
    """Over the ant lions of Sahra, on the side where the queen is not."""
    w = mission("spiders", name)
    w.swarm.most, w.over = 0, w.bodies[1].pos + (bug.RADIUS + gap) * w.bugs[0].up(w.bugs[0].holes[1])
    w.player.pos, w.player.vel = w.over.copy(), np.zeros(2)
    return w


def test_ant_lion_comes_up_near_the_ship_and_flings_boulders():
    random.seed(4)
    w = dunes(450.0)
    for _ in range(60 * 12):
        w.player.pos, w.player.vel = w.over.copy(), np.zeros(2)
        w.step()
        if any(not a.whale for a in w.asteroids):
            break
    assert any(b.out for b in w.bugs)
    rock = next(a for a in w.asteroids if not a.whale)
    assert rock.vel @ (w.player.pos - rock.pos) > 0


def test_ant_lion_bites_ships_that_come_close():
    for gap, bitten in ((60.0, True), (400.0, False)):
        random.seed(5)
        w = dunes(gap)
        for b in w.bugs:
            b.fling = lambda *a: None
        parts = len(w.player.parts)
        for _ in range(60 * 15):
            if w.player is None:
                break
            w.player.pos, w.player.vel = w.over.copy(), np.zeros(2)
            w.step()
        left = len(w.player.parts) if w.player else 0
        assert (left < parts / 2) if bitten else left == parts


def test_ant_lion_head_is_weakest_and_killing_it_wins():
    w = dunes(500.0)
    b = w.bugs[0]
    for _ in range(60 * 20):
        w.player.pos, w.player.vel = w.over.copy(), np.zeros(2)
        w.step()
        if b.out:
            break
    before = b.health
    w.wear_down(b.body[3], 100, np.zeros(2))
    w.wear_down(b.body[0], 100, np.zeros(2))
    assert before - b.health == pytest.approx(100 * bug.SHELL + 100)
    w.wear_down(b.body[0], bug.HEALTH, np.zeros(2))
    assert b.dead and not w.bugs[1].dead


# ---------------------------------------------------------------- spiders, and their queen

def infested(ship="corsair"):
    """A still ship in the hive with nothing around it, one spider on a rock next to it, and a way to make that leap."""
    random.seed(3)
    np.random.seed(3)
    w = mission("spiders", ship)
    w.swarm.most, w.bugs, w.asteroids = 0, [], []
    w.player.pos, w.player.vel = np.array([-600.0, 300.0]), np.zeros(2)
    rock = Asteroid(w.player.pos + (0, 90.0), (0, 0), 3.0)
    w.gravity = lambda points: np.zeros((len(points), 2))
    w.coast = lambda thing, dt: setattr(thing, "pos", thing.pos + thing.vel * dt) or dt
    w.asteroids.append(rock)
    return w, w.swarm.infest(w, rock, -math.pi / 2)


def test_spider_leaps_at_the_ship_and_takes_it_apart():
    w, s = infested()
    n, s.wait = len(w.player.parts), 0.0
    run(w, 3)
    assert s.part in w.player.parts
    run(w, 14)
    assert w.player is None or len(w.player.parts) < n


def test_spider_comes_off_a_spinning_ship_a_shield_and_when_shot():
    for how in ("spin", "field", "shot"):
        w, s = infested()
        s.wait = 0.0
        run(w, 3)
        assert s.part is not None
        if how == "spin":
            w.player.spin = 4.0
        elif how == "field":
            for p in w.player.parts:
                p.on = p.kind == "field"
        else:
            w.wear_down(s, spiders.HEALTH, np.zeros(2))
        w.step()
        w.step()
        assert s.part is None if how != "shot" else s not in w.asteroids and w.kills == 1


def test_eggs_stick_to_ships_and_rocks_and_hatch_there():
    w, s = infested()
    w.swarm.remove(w, s)
    rock = w.asteroids[0]
    for goal in (rock.pos, w.player.pos):
        middle = w.player.pos + (0, 45.0)
        way = (goal - middle) / np.hypot(*(goal - middle))
        w.swarm.add(w, spiders.Egg(w.swarm, middle, 40 * way))
    run(w, 2)
    a, b = w.swarm.crawlers
    assert a.host is rock and b.part in w.player.parts and not w.swarm.spiders
    run(w, 3.5)
    assert len(w.swarm.spiders) == 2


def court(gap=60.0, high=40.0, bitten=True):
    """Next to the queen, after the whale has cracked her shell: so far along the ground from her, and this high."""
    random.seed(5)
    np.random.seed(5)
    w = mission("queen", "corsair")
    w.player.pos, w.player.vel = w.queen.at(gap, high), np.zeros(2)
    w.queen.bitten = bitten
    return w


def riding_to_the_queen():
    """On the back of the tame whale, which the mouse steers at her."""
    w = court(60.0, 400.0, bitten=False)
    w.refit(Design.load("whaler").flight_parts())
    whale, q = w.whale, w.queen
    for k, b in enumerate(whale.body):
        b.pos = b.pos0 = q.at(420 + 42 * k, 330)
    whale.heading = math.atan2(*(whale.body[0].pos - whale.body[1].pos)[::-1])
    part = next(p for p in w.player.parts if p.kind == "harpoon")
    w.player.pos, w.player.vel, w.player.landed = whale.body[3].pos + q.up * 80, np.zeros(2), False
    hook = harpoon.Hook(part, whale.body[3].pos + q.up * 60, np.zeros(2))
    hook.catch = whale.body[3]
    w.hooks.append(hook)
    whale.saddle = (hook, whale.body[3], math.pi / 2)
    return w


def test_whale_cracks_the_queens_shell_and_dies_of_her_sting():
    for skip in (False, True):
        w = riding_to_the_queen()
        q, whale, parts = w.queen, w.whale, len(w.player.parts)
        w.player.aim = q.body[2].pos
        w.wear_down(q.body[2], 100.0, np.zeros(2))
        assert q.guarded(w) and q.health == queen.HEALTH and w.mission.stage == 0          # nothing gets through yet
        for k in range(int(40 / DT)):
            w.hold(set(), None, q.body[2].pos, None)
            w.step()
            if skip and w.sting and w.sting.time > 1:
                w.sting.skip(w)
            if w.sting and w.sting.over:
                break
        assert w.sting.over and whale.dead and whale.saddle is None and not w.hooks
        assert q.bitten and q.health == pytest.approx(queen.HEALTH * 0.75) and not q.guarded(w)
        assert len(w.player.parts) == parts
        w.step()
        assert w.mission.stage == 1                                      # and now she can be shot


def test_queen_shoots_webs_that_pull_the_ship_in_until_it_gets_free():
    w = court(250.0, 120.0)
    q, c = w.queen, w.player
    q.web_wait, q.egg_wait, q.rock_wait = 0.0, math.inf, math.inf
    web = None
    for _ in range(int(5 / DT)):
        if web is None or web.part is None:
            c.pos, c.vel, c.spin = q.at(250.0, 120.0), np.zeros(2), 0.0
        w.step()
        web = next((x for x in w.swarm.crawlers if isinstance(x, spiders.Web)), None)
        if web and web.part:
            break
    assert web.part in c.parts and any("web" in e for e in w.events)
    gap = lambda: np.hypot(*(c.pos - q.mouth))
    before = gap()
    run(w, 1.5)
    assert gap() < before - 8
    c.spin = spiders.SHAKEN + 1
    w.step()
    assert web not in w.swarm.crawlers and web not in w.asteroids


def test_queen_hatches_a_crowd_of_spiders_that_do_not_stay_on_her():
    random.seed(1)
    np.random.seed(1)
    w = court(200.0, 110.0)
    w.queen.rock_wait = w.queen.web_wait = math.inf
    aboard = most = 0
    for _ in range(int(40 / DT)):
        w.player.pos, w.player.vel, w.player.spin = w.queen.at(200.0, 110.0), np.zeros(2), 0.0
        for p in w.player.parts:
            p.damage = 0
        w.step()
        most = max(most, len(w.swarm.spiders))
        aboard = max(aboard, sum(s.part is not None for s in w.swarm.spiders))
        assert not any(s.host in w.queen.body for s in w.swarm.spiders) and len(w.swarm.crawlers) <= queen.CROWDED + 1
    assert most >= 3 and aboard


def test_compass_points_to_a_hangar_in_space(monkeypatch):
    f, screen = campaign_flight(monkeypatch, "needle")
    f.update(DT)
    f.world.player.pos = f.world.player.pos + (700.0, 0.0)
    f.update(DT)
    shown = []
    real = flight.text
    monkeypatch.setattr(flight, "text", lambda surf, line, *a, **k: (shown.append(line), real(surf, line, *a, **k))[1])
    f.draw(screen)
    assert any(line.startswith("Hangar ") for line in shown)


def test_going_into_the_hangar_right_after_touching_down_wins_and_the_next_mission_follows(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import main
    game = main.Game()
    press = lambda key: game.frame([pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="")], DT)
    game.editor.career.win(missions.MISSIONS[0])
    game.editor.enter_career()
    build_first(game.editor)
    press(pygame.K_RETURN)
    f = game.screen
    w = f.world
    w.mission.stage, w.mission.rested = 1, 0.0
    w.player.landed = True
    press(pygame.K_SPACE)                                         # long before the landing counts by itself
    assert game.screen is game.editor and "lap" in game.editor.career.done
    press(pygame.K_RETURN)
    for _ in range(300):
        game.frame([], DT)
    run_ = game.screen.world.mission
    assert run_.mission.key == "trip" and not run_.done and not run_.landing


def test_weaver_ropes_a_ship_and_climbs_over_even_if_it_flies_away():
    for how in ("climb", "spin", "shot"):
        w, s = infested()
        w.swarm.remove(w, s)
        rock = w.asteroids[0]
        s = w.swarm.infest(w, rock, -math.pi / 2, spiders.Weaver)
        rock.pos = w.player.pos + (0, 200.0)
        s.wait = 0.0
        for _ in range(int(3 / DT)):
            w.step()
            if s.line and s.line.part is not None:
                break
        line = s.line
        assert line.part in w.player.parts and s.part is None
        w.player.vel = np.array([60.0, 0.0])
        if how == "spin":
            w.player.spin = 4.0
            run(w, 0.1)
            assert line not in w.asteroids and s in w.asteroids and s.part is None
        elif how == "shot":
            w.wear_down(s, spiders.HEALTH, np.zeros(2))
            run(w, 0.1)
            assert not w.swarm.crawlers and line not in w.asteroids
        else:
            run(w, 9)
            assert s.part is not None and line not in w.asteroids


def test_tame_whale_helps_against_the_queen():
    w = court(300.0, 400.0)
    assert w.whale.tamed and not w.whale.dead and w.queen
    w.queen.rock_wait = w.queen.web_wait = math.inf
    s = w.swarm.add(w, spiders.Spider(w.swarm, w.whale.mouth.copy()))
    w.whale.jaw = 1.0
    w.whale.eat(w)
    assert s not in w.asteroids and w.whale.eaten == 1
    old = w.whale
    w.bring_queen()
    assert w.whale is old                                           # the one from the mission before stays


def test_queen_is_only_hurt_from_the_side():
    for gap, high, share in ((0.0, 300.0, queen.SHELL), (150.0, 30.0, 1.0)):
        w = court(gap, high)
        w.wear_down(w.queen.body[2], 100, np.zeros(2))
        assert queen.HEALTH - w.queen.health == pytest.approx(100 * share)


def test_queen_lays_eggs_throws_rocks_and_dies():
    w = court(300.0, 200.0)
    spot, eggs, rocks = w.player.pos.copy(), 0, 0
    for _ in range(int(15 / DT)):
        w.player.pos, w.player.vel, w.player.spin = spot.copy(), np.zeros(2), 0.0
        w.step()
        if w.player is None:
            break
        eggs += any(isinstance(c, spiders.Egg) for c in w.swarm.crawlers)
        rocks += any(not a.whale for a in w.asteroids)
    assert eggs and rocks
    w = court(150.0, 30.0)
    w.wear_down(w.queen.body[2], queen.HEALTH, np.zeros(2))
    w.step()
    w.step()                                     # one goal after the other
    assert w.mission.done and not w.swarm.crawlers


# ---------------------------------------------------------------- the career

def career_editor():
    return Editor(lambda *a: None, SimpleNamespace(play=lambda *a: None, update=lambda *a: None), career=career.Career())


def test_career_unlocks_every_part_exactly_once():
    assert list(career.STEPS) == [m.key for m in missions.MISSIONS]
    gained = [k for gains, _ in career.STEPS.values() for k in gains]
    assert sorted([*gained, *career.START]) == sorted(parts.PART_TYPES)


@pytest.mark.parametrize("key, ship, spare", [
    ("rocks", "sparrow", ()), ("lap", "sparrow", ()), ("trip", "sparrow", ()), ("comet", "sparrow", ()), ("crossing", "two-stage", ("hover",)), ("rust", "scout", ("hover",)),
    ("siege", "longbow", ("hover",)), ("mothership", "corsair", ("ion", "plasma", "hover", "field")), ("saucers", "corsair", ("plasma",)), ("carrier", "corsair", ("plasma",)),
    ("gold", "whaler", ()), ("spiders", "corsair", ("plasma",)), ("whale", "whaler", ()), ("queen", "corsair", ("plasma",)), ("needle", "scout", ()), ("feed", "whaler", ()),
    ("flyby", "scout", ()), ("kraken", "corsair", ())])
def test_a_ship_that_can_win_is_unlocked_in_time(key, ship, spare):
    """`spare` are parts of that ship that the mission does not need."""
    c = career.Career()
    for m in missions.MISSIONS:
        if m.key == key:
            break
        assert c.win(m) == career.STEPS[m.key][0]
    assert c.next().key == key and set(c.missing(Design.load(ship))) == set(spare)


def test_old_careers_start_the_new_campaign_and_keep_their_ship():
    parts.SAVE_DIR.mkdir(exist_ok=True)
    old = {"on": True, "done": ["arena", "pebble", "comet"], "ship": ["mine", Design.load("scout").rows()]}
    (parts.SAVE_DIR / career.FILE).write_text(json.dumps(old))
    c = career.Career()
    assert not c.done and c.ship is None and "mine" in Design.saved() and c.next() is missions.MISSIONS[0]
    c.win(missions.MISSIONS[0])
    assert career.Career().done == {"rocks"}
    old["done"] = [str(n) for n in range(career.OLD_MISSIONS)]
    (parts.SAVE_DIR / career.FILE).write_text(json.dumps(old))
    c = career.Career()
    assert c.finished and c.current().name == "mine" and "mine 2" not in Design.saved()


def test_career_starts_small_and_remembers_progress_and_the_ship():
    e = career_editor()
    assert e.start is missions.MISSIONS[0] and e.names == [] and [p.kind for p in e.design.parts.values()] == ["command"] and e.locked("laser") and not e.locked("gun")
    e.pick("laser")
    assert e.tool is None and "not unlocked" in e.note
    e.pick("gun")
    e.paint(1, 0)
    assert e.career.win(missions.MISSIONS[2]) == () and e.career.win(missions.MISSIONS[0]) == ()
    assert e.career.win(missions.MISSIONS[0]) == ()          # only once
    e.put_away()
    again = career_editor()
    assert again.start is missions.MISSIONS[1] and len(again.design.parts) == len(e.design.parts) and again.locked("side")
    assert "career" not in Design.names() and not Design.saved()


def build_first(e):
    """What the hint in the empty hangar says, by clicking."""
    for kind, x, y in (("tank", 0, -1), ("thruster", 0, -2), ("gun", 0, 1)):
        e.pick(kind)
        e.paint(x, y)
    e.tool = None


def test_career_begins_with_an_empty_hangar_and_the_ship_has_to_be_built():
    flown = []
    e = career_editor()
    e.launch = lambda *a: flown.append(a)
    screen = pygame.Surface((1400, 860))
    e.draw(screen)
    e.go()
    assert not flown and "engine" in e.note
    build_first(e)
    e.draw(screen)
    e.go()
    assert len(flown) == 1
    w = levels.make_world(*flown[0])
    run(w, 1)
    pilot(w, 4, "forward")
    assert w.player and w.altitude(w.player.pos, w.home) > 30            # it flies
    parts.SAVE_DIR.mkdir(exist_ok=True)                                  # a career that had not begun yet, from before
    (parts.SAVE_DIR / career.FILE).write_text(json.dumps({"version": career.VERSION, "on": True, "done": [], "ship": ["sparrow", Design.load("sparrow").rows()]}))
    assert len(career.Career().current().parts) == 1


def test_locked_parts_cannot_be_flown_in_the_career_or_the_sandbox():
    flown = []
    e = career_editor()
    e.launch = lambda *a: flown.append(a)
    first = len(e.design.parts)
    for on in (True, False):
        e.switch(on)
        e.design.place("laser", 1, 0)
        e.go()
        assert not flown and "not unlocked" in e.note
        assert e.locked("laser") and "corsair" not in e.names and ("sparrow" in e.names) == (not on)
        e.design.name = "droplet"
        e.named()
        assert not e.design.droplet
    assert e.start == "pad"
    e.career.done = set(career.STEPS)
    e.open("corsair")
    e.go()
    assert len(flown) == 1 and not e.locked("laser") and "droplet" not in e.design.name
    e.restart_career()
    e.switch(True)
    e.switch(False)                                             # what was parked may be locked now
    assert e.design.name == "ship-1"
    e.switch(True)
    assert len(e.design.parts) == first and e.start is missions.MISSIONS[0]


def test_sandbox_levels_open_with_the_missions_there():
    c = career.Career()
    free = {level.key for level in levels.LEVELS if level.free and level.key != levels.TEST}
    assert free == set(career.FREE) and {level for level in free if c.reached(level)} == {"pad", "orbit"}
    c.done = {m.key for m in missions.MISSIONS[:8]}
    assert c.reached("roswell") and c.reached(find_mission("shotgun")) and not c.reached("hive") and not c.reached(find_mission("farm"))
    c.done = set(career.STEPS)
    assert all(c.reached(x) for x in [*free, *missions.MISSIONS])


def test_a_secret_name_opens_everything_and_leaves_the_career_alone(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import main
    game = main.Game()
    e = game.editor

    def say():
        e.rename()
        e.design.name = career.CHEAT.title()
        e.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode=""))
        game.frame([], DT)

    build_first(e)
    e.career.win(missions.MISSIONS[0])
    name, rows = e.design.name, e.design.rows()
    say()
    assert not e.in_career and "corsair" in e.names and not any(e.locked(kind) for kind in parts.PART_TYPES)
    game.choose_level()
    game.frame([], DT)
    game.screen = e
    for m in missions.MISSIONS:                                 # all of them can be started right away
        e.open("corsair")
        e.choose(m)
        e.go()
        game.frame([], DT)
        assert game.screen is not e and game.screen.world.mission.mission is m and game.screen.won is None
        game.screen = e
    e.open("droplet")
    assert e.design.droplet
    again = career.Career()
    assert again.testing and again.done == {"rocks"} and again.ship == [name, rows]
    e.switch(True)
    assert e.locked("laser") and e.start.key == "lap" and e.design.name == name and e.design.rows() == rows
    say()                                                       # the same name turns it off
    assert e.locked("laser") and not e.in_career and e.start == "pad"


def test_sandbox_does_not_run_on_into_a_locked_mission(monkeypatch):
    f, screen = campaign_flight(monkeypatch, "rocks")
    f.reached = lambda m: m.key == "rocks"
    win(f)
    f.draw(screen)
    assert f.recorded and f.start.key == "rocks" and not f.next_wait


def test_the_career_hides_what_is_still_locked(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import editor
    import main
    import menu
    game, words = main.Game(), []
    for module in (editor, menu, ui):
        monkeypatch.setattr(module, "text", lambda surf, s, *a, real=ui.text, **k: (words.append(str(s)), real(surf, s, *a, **k))[1])
    game.editor.career.win(missions.MISSIONS[0])
    game.editor.enter_career()
    game.frame([], DT)
    game.choose_level()
    game.frame([], DT)
    seen = " ".join(words)
    assert "Main thruster" in seen and "Once around" in seen and "Clear the sky" in seen
    for hidden in ("Side thruster", "flight computer", "Auto-balance", "Laser", "Plasma", "Warp", "There and back", "Deep impact", "Level 2", "black hole", "Flying saucers"):
        assert hidden not in seen


def test_help_only_explains_what_is_on_the_ship(monkeypatch):
    f, screen = flying("sparrow", monkeypatch, (900, 300))
    few = [k for k, _ in f.help_lines()]
    assert "Weapon keys" in few and not {"Missiles", "Harpoon", "Archangel", "T"} & set(few)
    f, screen = flying("whaler", monkeypatch, (900, 300))
    assert "Harpoon" in [k for k, _ in f.help_lines()]


def test_missions_come_one_by_one_until_all_are_won_then_any_can_be_flown_with_the_droplet():
    e = career_editor()
    c, last = e.career, missions.MISSIONS[-1]
    for m in missions.MISSIONS:
        assert [n for n in missions.MISSIONS if c.open(n)] == [m] and "droplet" not in c.ships()
        gains = c.win(m)
    assert gains == ("droplet",) and c.finished and all(map(c.open, missions.MISSIONS)) and c.win(last) == ()
    e.list_ships()
    assert "droplet" in e.names
    e.open("droplet")
    e.go()
    assert e.craft.droplet and not c.missing(e.design) and career.Career().current().droplet


def test_flights_to_try_a_ship_are_in_empty_space_and_change_nothing():
    flown = []
    e = career_editor()
    e.launch = lambda *a: flown.append(a)
    build_first(e)
    e.key_down(SimpleNamespace(key=pygame.K_t, mod=0, unicode="t"))
    ship, start = flown[0]
    assert start == levels.TEST and e.start is missions.MISSIONS[0] and not e.career.done
    w = levels.make_world(ship, start)
    pilot(w, 5)
    assert np.hypot(*w.player.vel) < 0.1 and w.mission is None and len(w.asteroids) == 6 and not hostiles.enemies(w)
    w.asteroids = []
    run(w, 0.1)
    assert len(w.asteroids) == 6                 # new targets


def test_winning_a_career_mission_unlocks_parts_and_the_next_mission(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import main
    game = main.Game()
    press = lambda key: game.frame([pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="")], DT)
    press(pygame.K_TAB)
    game.frame([], DT)
    for rect, _ in game.menu.buttons.items[:-3]:             # locked missions cannot be chosen
        game.frame([pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center)], DT)
        assert game.editor.start is missions.MISSIONS[0]
    press(pygame.K_ESCAPE)
    build_first(game.editor)
    press(pygame.K_RETURN)
    w = game.screen.world
    w.mission.stage = 1
    w.break_up(w.player, range(len(w.player.parts)), ())         # all that is left is a wreck at Home
    for _ in range(4):
        game.frame([], DT)
    press(pygame.K_SPACE)
    assert game.editor.career.fresh == ()
    game.frame([], DT)
    assert game.screen is game.editor and game.editor.start is missions.MISSIONS[1] and game.editor.locked("side")
    press(pygame.K_RETURN)
    game.frame([], DT)
    assert game.screen.world.score == w.score and game.screen.world.mission.mission is missions.MISSIONS[1] and game.screen.world.player


def test_pointer_is_a_crosshair_only_while_flying(monkeypatch):
    import main
    shown = []
    monkeypatch.setattr(pygame.mouse, "set_cursor", shown.append)
    game = main.Game((800, 600), 0)
    game.frame([], DT)
    assert not shown
    game.launch(Design.load("scout").flight_parts(), "pad")
    game.frame([], DT)
    game.frame([], DT)
    game.land()
    game.frame([], DT)
    assert shown == [game.pointers["gun"], game.pointers["menu"]] and shown[0].type == "color"


# ------------------------------------------------------------ the compass and the turning view

def test_view_button_keeps_the_ship_pointing_up(monkeypatch):
    spot = (300, 200)
    f, surf = flying("scout", monkeypatch, spot)
    f.world.player.angle = 2.0
    f.turn_view(DT)
    f.draw(surf)
    assert f.turn == 0
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=f.view_button().center))
    assert f.controls.ship_up and Controls().ship_up and not f.trigger       # remembered, and nothing was fired
    f.turn_view(1.0)
    f.draw(surf)
    nose = f.px(f.cam + 10 * np.array([-math.sin(2.0), math.cos(2.0)]))
    assert nose == pytest.approx((f.mid[0], f.mid[1] - 10 * f.shown_zoom))
    assert f.px(f.pointer()) == pytest.approx(spot)                                    # the mouse still aims where it points
    f.map = True
    f.turn_view(1.0)
    assert f.turn == 0                                                                 # the map keeps north up
    f.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=f.view_button().center))
    assert not f.controls.ship_up


def test_whole_picture_turns_together(monkeypatch):
    """Everything drawn with north up, turned as a picture, is what the turned view shows."""
    f, _ = flying("corsair", monkeypatch, (0, 0))
    f.controls.ship_up = True
    f.turn_view(1.0)
    f.world.player.angle = math.pi
    f.turn_view(DT)
    f.size, f.mid, f.eye = (800, 600), (400, 300), f.cam
    for way in ((1.0, 0.0), (0.0, 1.0), (0.6, -0.8)):
        x, y = f.px(f.cam + np.array(way))
        assert (x - 400, 300 - y) == pytest.approx(tuple(f.turned(way) * f.shown_zoom))
        assert f.unturned(f.turned(way)) == pytest.approx(way)


def test_compass_points_to_planets(monkeypatch):
    f, surf = flying("scout", monkeypatch, (0, 0))
    names = [b.name for b, _ in f.landmarks()]
    assert names[0] == "Home" and set(names) == {b.name for b in f.world.bodies}
    f.draw(surf)
    home, button = f.landmarks()[0][0], f.view_button()
    way = (home.pos - f.cam) / np.hypot(*(home.pos - f.cam)) * (1, -1)
    spot = np.array([button.centerx, button.top - 73]) + way * 52            # in the arrow, near the rim
    assert surf.get_at([int(v) for v in spot])[:3] == home.color
    f.world = levels.make_world(Design.load("scout").flight_parts(), "whale")
    assert f.landmarks() == []                                               # there is nothing but a stand-in there
    f.draw(surf)


# ---------------------------------------------------------------- on foot, and gold

def test_farmer_walks_jumps_and_reloads():
    w = mission("shotgun", "scout")
    f = w.player
    assert f.walker and not w.asteroids
    before = f.place
    run(w, 1.0, push=(1, 0))
    assert f.place < before and f.height == 0
    run(w, 0.3, push=(0, 1))
    assert f.height > 1
    f.push, f.trigger, f.aim = (0, 0), True, f.pos + 20 * f.up
    shells = set()
    for _ in range(60 * 8):
        w.step()
        shells.add(f.shells)
    assert shells == set(range(onfoot.SHELLS))         # the last shot is followed by a full gun and the next shot


def test_grays_come_in_groups_and_the_shotgun_wins():
    w = mission("shotgun", "scout")
    seen = 0
    for _ in range(60 * 60):
        f = w.player
        f.parts[0].damage = 0.0
        down = [g for g in w.raid.crew if g.height <= 0]
        seen = max(seen, len(w.raid.crew))
        f.trigger = bool(down)
        if down:
            g = min(down, key=lambda g: math.hypot(*(g.pos - f.pos)))
            f.aim = g.pos.copy()
            f.push = (0 if math.hypot(*(g.pos - f.pos)) < 12 else -1 if (g.pos - f.pos) @ perp(f.up) > 0 else 1, 0)
        w.step()
        if w.mission.stage:
            break
    assert w.mission.stage == 1 and w.raid.shot == 5 and seen == 3


def test_phasers_can_kill_the_farmer():
    w = mission("shotgun", "scout")
    for _ in range(60 * 60):
        w.step()
        if w.player is None:
            break
    assert w.player is None and not w.mission.done


def test_next_mission_after_the_farmer_uses_the_ship(monkeypatch):
    f, screen = flying("scout", monkeypatch, (700, 300))
    f.start = next(m for m in missions.MISSIONS if m.key == "shotgun")
    f.restart()
    f.draw(screen)
    assert f.world.player.walker
    f.start = missions.after(f.start)
    f.go_on()
    assert not f.world.player.walker and len(f.world.player.parts) > 1


def test_gold_in_the_bins_wins(monkeypatch):
    w = mission("gold", "whaler")
    rocks = w.mine.rocks(w)
    assert len(rocks) == mining.ROCKS and w.swarm.most == 0
    assert rocks[0].mass > Asteroid(rocks[0].pos, rocks[0].vel, 3).mass and all(p.gold for p in [rocks[0].piece(rocks[0].pos, rocks[0].vel, 1)])
    for k, a in enumerate(rocks[:3]):
        floor, up = w.mine.place(k % 2)
        a.pos, a.vel = floor + 6 * up, np.zeros(2)
        run(w, 1.0)
    assert w.mine.tons == pytest.approx(300) and w.mission.done


def test_lost_gold_is_replaced():
    w = mission("gold", "whaler")
    w.asteroids = [a for a in w.asteroids if not a.gold]
    run(w, 0.2)
    assert sum(a.tons for a in w.mine.rocks(w)) >= missions.NEED


def test_rocks_stay_in_belts_and_the_way_to_pebble_is_clear():
    w = World(Design.load("scout").flight_parts(), "pad")
    w.hostile_wait = math.inf
    home, pebble = w.home, next(b for b in w.bodies if b.name == "Pebble")
    way = pebble.pos - home.pos
    inside, outside = 0, 0
    for far in (0.3, 0.48, 0.6, 0.75, 0.9):
        w.player.pos, w.player.vel, w.time = home.pos + far * way, np.zeros(2), 0.0
        for _ in range(90):
            w.populate()
        spots = np.array([a.pos for a in w.asteroids]).reshape(-1, 2)
        belt = w.in_belt(spots)
        inside, outside = max(inside, belt.sum()), outside + (~belt).sum()
    assert inside > 10 and outside == 0


def test_clearing_the_sky_leaves_it_clear():
    w = mission("rocks", "scout")
    run(w, 5)
    assert len(w.asteroids) >= missions.ROCKS
    w.mission = missions.Run(next(m for m in missions.MISSIONS if m.key == "lap"), w)
    low = [a for a in w.asteroids if math.hypot(*(a.pos - w.home.pos)) < w.home.radius + 600]
    assert all(w.away(a.pos) < 250 for a in low)


def test_every_level_has_four_missions():
    assert [len(c.missions) for c in missions.CHAPTERS] == [4] * 5


def test_crossing_starts_on_home_and_ends_on_rust():
    w = mission("crossing", "two-stage")
    run(w, 3)
    assert w.at_base() and w.nearest_body(w.player.pos).name == "Home" and w.mission.stage == 0
    w.pads[1].place(w.player)
    run(w, 4)
    assert w.mission.done and w.at_base() and w.nearest_body(w.player.pos).name == "Rust"


def test_farmer_goes_through_the_hangar_to_the_ship_builder(monkeypatch):
    f, screen = campaign_flight(monkeypatch, "shotgun")
    left = []
    f.leave = lambda: left.append(True)
    w = f.world
    assert w.nearest_body(w.player.pos).name == "Roswell"
    w.raid.shot, w.raid.wave = w.raid.total, 9
    f.update(DT)
    assert w.mission.stage == 1 and not left
    f.held = {f.controls.keys["right"]}
    for _ in range(60 * 20):
        f.update(DT)
        if left:
            break
    assert left and w.mission.done


def test_feeding_the_two_holes_makes_them_one():
    w = mission("feed", "whaler")
    before, mass = w.apart, w.player.mass
    a = Asteroid(w.bodies[0].pos, (0, 0), 6)
    w.asteroids = [a]
    run(w, 3)
    assert w.fed == pytest.approx(a.mass) and w.apart < before
    w.bodies[1].feed(w.MEAL)
    run(w, 12)
    assert w.merged and len(w.bodies) == 1 and w.mission.done
    hole = w.bodies[0]
    assert hole.radius == pytest.approx(kraken.HORIZON)               # it has settled
    w.predict(w.player)


def test_the_hole_sleeps_during_the_close_pass():
    w = mission("flyby")
    run(w, 2)
    assert w.kraken is None and not any(a.whale for a in w.asteroids)


def test_levels_one_and_two_share_a_solar_system_and_the_others_have_a_star():
    near = [levels.make_world(Design.load("scout").flight_parts(), key).bodies for key in ("pad", "fort")]
    assert [(b.name, *b.pos) for b in near[0]] == [(b.name, *b.pos) for b in near[1]]
    assert {b.name for b in near[0]} == {"Sun", "Home", "Pebble", "Rust", "Anvil"}
    for key in ("roswell", "homestead", "hive"):
        w = levels.make_world(Design.load("scout").flight_parts(), key)
        star = w.bodies[-1]
        assert star.deadly and w.away(star.pos) > 5 * star.radius
        assert w.nearest_body(w.player.pos) is w.bodies[0] and w.nearest_body(star.pos + (star.radius + 500, 0)) is star


# ---------------------------------------------------------------- music

def test_each_boss_has_its_theme_only_while_the_fight_lasts():
    for key, name, calm in (("mothership", "mothership", "rust"), ("carrier", "saucers", "roswell"), ("queen", "queen", "hive"), ("kraken", "dark", "holes"),
                            ("rust", "rust", "rust"), ("flyby", "holes", "holes"), ("comet", "comet", "home")):
        w = lair() if key == "kraken" else mission(key, "corsair")
        assert music.theme(w) == name
        if key == "comet":
            w.peril.struck = True
            assert music.theme(w) == calm
            w.peril.struck, w.mission.stage = False, 1             # turned away
            assert music.theme(w) == calm
        if key == "kraken":
            w.kraken.phase = "judged"
            assert music.theme(w) is None                          # the end is quiet
        if key == "queen":
            w.queen.health = 0
            w.wear_down(w.queen.body[2], queen.HEALTH, np.zeros(2))
            assert music.theme(w) == calm
    assert music.theme(siege()) == "rust"                          # the base on Anvil has no theme of its own


def test_every_level_of_the_campaign_has_its_own_track():
    tracks = [{music.LEVELS[m.start] for m in c.missions} for c in missions.CHAPTERS]
    assert all(len(t) == 1 for t in tracks) and len(set.union(*tracks)) == 5
    assert set(music.LEVELS) == {level.key for level in levels.LEVELS} - {levels.TEST}


def test_every_theme_plays_fades_and_stops(monkeypatch):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    pygame.mixer.quit()
    pygame.mixer.init(sound.RATE, -16, 2)
    m = music.Music()
    for name, file in music.THEMES.items():
        assert (music.FOLDER / f"{file}.ogg").exists()
        for _ in range(int(4 / DT)):
            m.update(DT, name, 0.8)
        assert m.playing == name and m.level == 1 and not m.broken
        assert pygame.mixer.music.get_busy() and pygame.mixer.music.get_volume() == pytest.approx(0.8 * music.LOUD, abs=0.02)
    for _ in range(int(3 / DT)):
        m.update(DT, None, 0.8)
    assert m.playing is None and not pygame.mixer.music.get_busy()


def test_a_missing_theme_is_downloaded_once(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(music, "FOLDER", tmp_path)
    monkeypatch.setattr(music.Music, "fetch", staticmethod(asked.append))
    m = music.Music()
    if not pygame.mixer.get_init():
        pygame.mixer.init(sound.RATE, -16, 2)
    for _ in range(5):
        m.update(DT, "dark", 1.0)
    assert asked == ["8-boss-black-hole-monster.ogg"] and m.playing is None


def test_the_level_track_goes_on_until_the_boss_theme_is_there(monkeypatch, tmp_path):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    pygame.mixer.quit()
    pygame.mixer.init(sound.RATE, -16, 2)
    calm, boss = (f"{music.THEMES[name]}.ogg" for name in ("holes", "dark"))
    (tmp_path / calm).write_bytes((music.FOLDER / calm).read_bytes())
    theirs = (music.FOLDER / boss).read_bytes()
    monkeypatch.setattr(music, "FOLDER", tmp_path)
    m = music.Music()
    for want in ("holes", "dark"):
        for _ in range(int(3 / DT)):
            m.update(DT, want, 1.0)
        assert m.playing == "holes" and m.level == 1
    (tmp_path / boss).write_bytes(theirs)
    for _ in range(int(4 / DT)):
        m.update(DT, "dark", 1.0)
    assert m.playing == "dark" and m.level == 1


def test_sound_options_pause_the_flight_and_set_the_music(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import main
    game = main.Game()
    game.launch(Design.load("scout").flight_parts(), "orbit")
    flight = game.screen
    key = lambda k: pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode="")
    click = lambda kind, pos: pygame.event.Event(kind, button=1, pos=pos, rel=(0, 0), buttons=(1, 0, 0))
    game.frame([key(pygame.K_w)], DT)
    assert "w" in flight.held
    game.frame([key(pygame.K_F2)], DT)
    time = flight.world.time
    game.frame([], DT)
    assert game.speaker.options and flight.world.time == time and not flight.held
    bar = game.sounds.bars["music"]
    game.frame([click(pygame.MOUSEBUTTONDOWN, bar.center), click(pygame.MOUSEBUTTONUP, bar.center)], DT)
    assert game.speaker.mix["music"] == pytest.approx(0.5, abs=0.01)
    for _ in range(150):
        game.frame([], DT)
    assert game.speaker.music.playing == "dark"                    # something to listen to
    bar = game.sounds.bars["levels"]
    game.frame([click(pygame.MOUSEBUTTONDOWN, bar.center), click(pygame.MOUSEBUTTONUP, bar.center)], DT)
    for _ in range(300):
        game.frame([], DT)
    assert game.speaker.music.playing == "home" and pygame.mixer.music.get_volume() == pytest.approx(0.5 * music.LOUD * game.speaker.volume, abs=0.02)
    game.frame([key(pygame.K_ESCAPE)], DT)
    for _ in range(150):
        game.frame([], DT)
    assert game.screen is flight and flight.world.time > time and game.speaker.music.playing == "home"


# ------------------------------------------------------------ smart targeting and flying to things

@pytest.mark.parametrize("kind, key", [("gun", "4"), ("plasma", "4"), ("rail", "4")])
def test_shot_at_the_red_mark_hits_what_it_belongs_to(kind, key):
    store = {"gun": "ammo", "rail": "slugs", "plasma": "battery"}[kind]
    w = armed(Part(kind, 1, 0, keys=[key]), Part(store, -1, 0))
    w.player.vel = np.array([12.0, -5.0])
    rock = Asteroid(w.player.pos + (110, 60), (-9, 16), 3.0)
    w.asteroids = [rock]
    w.step()
    sight, gun = sights.Sight(), next(p for p in w.player.parts if p.kind == kind)
    sight.update(w, kind, key, rock.pos, 10, DT)
    if kind == "rail":
        assert sight.mark is None                      # not armed yet
        gun.armed = 1.0
        sight.update(w, kind, key, rock.pos, 10, DT)
    assert math.hypot(*(sight.mark - rock.pos)) > 2
    sight.update(w, kind, key, sight.mark, 10, DT)     # the mouse goes to the mark, and the target stays
    assert sight.thing is rock
    aim, start = sight.mark, rock.vel.copy()
    if kind == "rail":
        w.hold(set(), 0, aim, None)
        w.step()
    else:
        run(w, DT, turn=0, aim=aim - w.player.pos, fire=key)
    w.hold(set(), 0, None, None)
    for _ in range(int(4 / DT)):
        w.step()
        if rock not in w.asteroids or rock.damage or (rock.vel != start).any():
            break
    else:
        assert False, "missed"


def test_tractor_beam_leaves_giant_things_alone():
    w = armed(Part("tractor", 1, 0, keys=["6"]), Part("battery", -1, 0))
    whale_piece = Asteroid(w.player.pos + (0, 60), (0, 0), 30.0)
    w.asteroids = [whale_piece]
    w.step()
    run(w, 0.5, turn=0, aim=(0, 60), fire="6")
    assert w.tractor is None and tractor.HUGE in w.events
    gold = mining.Gold(w.player.pos + (0, 40), (0, 0), mining.WHOLE)
    w.asteroids = [gold]
    run(w, 0.1, turn=0)
    run(w, 0.5, turn=0, aim=(0, 40), fire="6")
    assert w.tractor.thing is gold


@pytest.mark.parametrize("name", ["whaler", "scout", "corsair", "heavy-lifter"])
def test_flies_to_a_moving_rock_and_stays_with_it(name):
    w = in_space(name, vel=(-5, 3))
    w.player = with_computer(w.player)
    w.crafts = [w.player]
    n, rock, c = len(w.player.parts), Asteroid(w.player.pos + (250, 400), (9, -4), 4.0), Computer()
    w.asteroids = [rock]
    w.step()
    c.choose(w, "follow", rock)
    pilot(w, 90, computer=c)
    near = math.hypot(*(rock.pos - w.player.pos)) - rock.radius - w.player.radius
    assert c.there and 3 < near < 25 and math.hypot(*(rock.vel - w.player.vel)) < 2 and len(w.player.parts) == n
    pilot(w, 0.1, "left", c)
    assert c.mode is None


def with_computer(craft):
    """The same ship, with a trajectory flight computer in place of its balance one."""
    next((p for p in craft.parts if p.kind == "balance")).kind = "trajectory"
    return Craft(craft.parts, craft.pos, craft.angle, craft.vel, craft.spin)


def test_flies_around_a_planet_to_a_rock_in_orbit_and_to_the_planet_itself():
    w = World(Design.load("scout").flight_parts())
    w.populate, w.hostile_wait = (lambda: None), math.inf
    w.player = with_computer(w.player)
    w.crafts = [w.player]
    home = w.home
    r, up = home.radius + 200, np.array([0.0, 1.0])
    w.player.pos, w.player.vel = home.pos + up * r, np.array([home.orbit_speed(r), 0.0])
    way = np.array([math.sin(1.25), math.cos(1.25)])
    rock = Asteroid(home.pos + way * r, np.array([way[1], -way[0]]) * home.orbit_speed(r), 3.0)
    w.asteroids = [rock]
    w.step()
    n, c, low = len(w.player.parts), Computer(), math.inf
    c.choose(w, "follow", rock)
    for _ in range(120):
        pilot(w, 1, computer=c)
        low = min(low, altitude(w))
    assert c.there and math.hypot(*(rock.pos - w.player.pos)) < 40 and low > 20 and len(w.player.parts) == n
    c.choose(w, "follow")                              # off again
    assert c.mode is None
    c.choose(w, "follow", home)
    pilot(w, 60, computer=c)
    assert c.mode == "hover" and 50 < altitude(w) < 110 and math.hypot(*w.player.vel) < 2


def test_fly_to_key_takes_what_the_mouse_is_on(monkeypatch):
    f, surf = flying("whaler", monkeypatch, (900, 430))
    w = f.world
    f.update(DT)
    f.fly_key("follow")
    assert f.computer.mode is None and "Put the mouse on something to fly to" in w.events
    rock = Asteroid(f.pointer(), w.player.vel, 2.0)
    w.asteroids = [rock]
    f.update(DT)
    f.fly_key("follow")
    assert f.computer.goal is rock and f.weapon == "gun"
    f.update(DT)
    f.draw(surf)
    assert f.sight.thing is rock


# ------------------------------------------------------------ flight computers as parts

def test_maneuvers_need_their_flight_computer_on_the_ship():
    w = empty_space(Craft([Part("command", 0, 0), Part("tank", 0, -1), Part("thruster", 0, -2), Part("hover", 1, 0)], (0, 0), vel=(6, 0), spin=1.0))
    c = Computer()
    for name, part in (("steady", "balance"), ("follow", "trajectory")):
        c.choose(w, name, w.home)
        assert c.mode is None and c.controls.steady and parts.PART_TYPES[part].name.lower() in w.events[-1]
    pilot(w, 2, computer=c)
    assert w.player.spin == pytest.approx(1.0, abs=0.01)            # nothing stops it
    pilot(w, 1, "turn right", c)
    assert abs(w.player.spin) < 0.03                                 # the key against it does, and no more than that
    pilot(w, 0.1, computer=c)
    pilot(w, 0.5, "turn right", c)
    assert w.player.spin < -0.5
    pilot(w, 1, "turn left", c)
    assert abs(w.player.spin) < 0.03
    c.choose(w, "hover")
    pilot(w, 0.1, computer=c)
    assert c.mode == "hover"
    w.player.parts[3].kind = "strut"                                 # as if it had been shot off
    pilot(w, 0.1, computer=c)
    assert c.mode is None


def test_first_level_can_be_flown_with_the_keys_alone():
    """Take off, fly around Home and land on the pad, in a ship of first parts and with nothing but key presses."""
    d = Design("first")
    for kind, x, y in (("tank", 0, -1), ("thruster", 0, -2), ("gun", 1, 0), ("gun", -1, 0), ("tank", 1, -1), ("tank", -1, -1)):
        d.place(kind, x, y)
    assert {p.kind for p in d.parts.values()} <= career.START
    w, c, home = mission("lap"), Computer(), None
    w.player = Craft(d.flight_parts(), (0, 0))
    w.crafts, w.populate, w.asteroids, home = [w.player], lambda: None, [], w.home
    w.base.place(w.player)
    run(w, 1)
    phase = "climb"
    for _ in range(3000):                          # ten decisions a second
        p = w.player
        r = np.hypot(*(p.pos - home.pos))
        up = (p.pos - home.pos) / r
        right = np.array([up[1], -up[0]])
        rise, side, high = p.vel @ up, p.vel @ right, r - home.radius - 3
        if phase == "climb" and rise > 48:
            phase = "orbit"
        if phase == "orbit" and w.mission.stage == 1 and up[1] > 0.3 and p.pos[0] - w.base.pos[0] > -120:
            phase = "land"
        if phase == "climb":
            nose, burn = up, True
        elif phase == "orbit":
            lean = np.clip(-0.03 * rise, -0.5, 0.5) if high > 150 or rise < 0 else 0
            nose, burn = right + up * lean, side < home.orbit_speed(r)
        elif abs(side) > 6:
            nose, burn = -right * np.sign(side) + up * (0.45 if rise < -5 else 0), True
        else:
            nose, burn = up - right * np.clip(side * 0.06, -0.3, 0.3), rise < -math.sqrt(5 * max(0, high - 10)) - 3
        off = (math.atan2(-nose[0], nose[1]) - p.angle + math.pi) % (2 * math.pi) - math.pi
        keys = []
        if abs(p.spin) > 0.06 and (abs(off) < 0.12 or off * p.spin < 0 or abs(off) < p.spin ** 2 / 8):
            keys = ["turn right" if p.spin > 0 else "turn left"]
        elif abs(off) > 0.12:
            keys = ["turn left" if off > 0 else "turn right"]
        pilot(w, 0.1, ",".join(keys + ["forward"] * bool(burn and abs(off) < 0.5)), c)
        if w.mission.done or w.player is None:
            break
    assert w.mission.done and w.player


def test_parts_unlock_by_level_and_running_careers_keep_theirs():
    gains = {key: set(step[0]) for key, step in career.STEPS.items()}
    last = [level.missions[-1].key for level in missions.CHAPTERS]
    assert "balance" in gains[last[0]] and "hover" in gains[last[1]] and {"tractor", "trajectory"} <= gains[last[2]]
    assert {key for key, new in gains.items() if new} - set(last) == {"trip", "rust"}        # only what the next boss needs
    parts.SAVE_DIR.mkdir(exist_ok=True)
    (parts.SAVE_DIR / career.FILE).write_text(json.dumps({"version": 2, "on": True, "done": ["rocks", "lap"], "ship": None}))
    c = career.Career()
    assert {"side", "gyro"} <= c.unlocked() and "laser" not in c.unlocked()
    c.win(missions.MISSIONS[2])
    c = career.Career()
    assert {"side", "gyro", "ram"} <= c.unlocked()
    assert "side" not in c.win(missions.MISSIONS[3]) and "balance" in c.fresh
    c.restart()
    assert c.unlocked() == career.START


# ---------------------------------------------------------------- the ship in its own line of fire

@pytest.mark.parametrize("kind", ["gun", "laser", "plasma", "rail"])
@pytest.mark.parametrize("between, fires", [("tank", False), ("strut", True)])
def test_a_weapon_does_not_fire_through_its_own_ship(kind, between, fires):
    w = armed(Part(kind, 2, 0, keys=["f"]), Part(between, 1, 0), Part("strut", 1, -1), Part("battery", 2, -1))
    w.player.parts[2].armed = 1.0 if kind == "rail" else 0.0
    def shots(way):
        w.bullets, w.slugs = [], []
        for p in w.player.parts:
            p.cooldown = 0.0
        w.hold(set(), 0, w.player.world_parts()[2] + way, None if kind == "rail" else "f")
        w.step()
        return len(w.bullets) + len(w.slugs) + len(w.beams)
    w.player.parts[0].kind = "strut" if fires else "command"       # only what lies in between matters
    w.player.rebuild()
    ammo, charge = w.player.parts[2].ammo, w.player.charge()
    assert bool(shots(np.array([-80.0, 0.0]))) == fires
    if not fires:
        assert w.player.charge() == charge and w.player.parts[2].ammo == ammo
        w.player.parts[2].armed = 1.0 if kind == "rail" else 0.0
        assert shots(np.array([80.0, 0.0])) == 1                     # and it still works the other way


def test_each_weapon_is_checked_by_itself():
    w = armed(Part("gun", 1, 0, keys=["f"]), Part("gun", -1, 0, keys=["f"]))
    w.hold(set(), 0, w.player.pos + (100.0, 0), "f")
    assert not weapons.obstructed(w.player, "f")
    w.step()
    assert len(w.bullets) == 1 and w.bullets[0].pos[0] > w.player.pos[0]


def test_a_launcher_facing_its_own_ship_keeps_its_missile():
    for rot, fired in ((3, 0), (1, 1)):
        w = armed(Part("missile", 1, 0, rot, keys=["f"]))
        targeting = missiles.Targeting("f")
        targeting.track, targeting.time = SimpleNamespace(thing=Asteroid(w.player.pos + (90, 0), (0, 0), 3.0)), 1.0
        before = w.player.missile_count()
        missiles.release(w, targeting)
        assert len(w.missiles) == fired and w.player.missile_count() == before - fired


def test_shots_and_asteroids_pass_over_struts():
    for kind, safe in (("strut", True), ("tank", False)):
        for threat in ("bullet", "laser", "slug", "rock", "blast"):
            w = armed(*[Part(kind, 0, y) for y in range(1, 7)])
            there = w.player.world_parts()[-1]
            if threat == "bullet":
                w.bullets = [weapons.Bullet(there + (30.0, 0), w.player.vel + (-220.0, 0), True)]
            elif threat == "laser":
                foe = Craft([Part("command", 0, 0), Part("battery", 0, -1), Part("laser", 0, 1)], there + (-30.0, -1))
                foe.aim, foe.vel = there, w.player.vel.copy()
                foe.parts[2].on = True
                w.crafts.append(foe)
            elif threat == "slug":
                w.slugs = [rail.Slug(there + (60.0, 0), w.player.vel + (-600.0, 0))]
            elif threat == "rock":
                w.asteroids = [Asteroid(there + (12.0, 0), w.player.vel + (-60.0, 0), 3.0)]
            else:
                missiles.blast(w, there + (6.0, 3.5), w.player.vel)        # out of reach of the command module
            mine, vel = list(w.player.parts), w.player.vel.copy()
            if threat == "laser":
                weapons.fire(w, DT)
            else:
                for _ in range(40):
                    w.step()
            harmed = sum(p.damage for p in mine) > 0 or len(w.player.parts) < len(mine) or np.hypot(*(w.player.vel - vel)) > 0.5
            assert harmed != safe, (kind, threat)


def test_struts_still_meet_the_ground():
    legs = [Part("command", 0, 0), Part("strut", 0, -1)]
    w = World(legs, "pad")
    run(w, 1)
    assert w.player.landed and len(w.player.parts) == 2


@pytest.mark.parametrize("name", [f.stem for f in sorted(parts.DESIGN_DIR.glob("*.json"))])
def test_starter_ships_can_fire_ahead(name):
    craft = Craft(Design.load(name).flight_parts(), (0, 0))
    craft.aim = np.array([0.0, 500.0])
    for i, p in enumerate(craft.parts):
        if p.kind in weapons.BLOCKABLE:
            assert weapons.can_fire(craft, i), (p.kind, p.x, p.y)
