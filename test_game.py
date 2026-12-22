"""Physics checks. Run with: python -m pytest"""
import json
import math
import random
from types import SimpleNamespace

import numpy as np
import pygame
import pytest

from craft import MAX_COMPRESSION, Craft, full_thrust_stress
from flight import Flight
from parts import Design, Part
import hostiles
import bombs
import radar
import sound
import weapons
from world import DT, HOLE_GROWTH, Asteroid, World


def run(world, seconds, keys=(), turn=None, aim=None):
    """Fly for a while. `aim` is where the mouse points, measured from the ship."""
    for _ in range(int(seconds / DT)):
        world.hold(set(keys), turn, None if aim is None or world.player is None else world.player.pos + aim)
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
    w.hold(set(), 0, w.player.pos + (50, 0), trigger=["laser"])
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
    run(w, 0.1, {"f"}, aim=(50, 0))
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
    run(w, 4, {"f"}, aim=(0, 40))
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


# ---------------------------------------------------------------- guns, bombs, sight

def test_gun_recoil_and_range():
    w = armed(Part("gun", 0, 1, keys=["f"]))
    run(w, 0.1, {"f"}, aim=(0, 50))
    assert w.player.vel[1] < -0.2
    shot = w.bullets[0]
    start = shot.pos.copy()
    run(w, 11)
    assert shot in w.bullets and np.hypot(*(shot.pos - start)) > 2000


def test_guns_share_ammo_stores_and_stop_when_empty():
    w = armed(Part("gun", 0, 1, keys=["f"]))
    run(w, 12, {"f"}, aim=(0, 50))
    assert w.player.ammo() == 0
    fired = len(w.bullets)
    run(w, 1, {"f"}, aim=(0, 50))
    assert len(w.bullets) <= fired
    assert armed(Part("gun", 0, 1), Part("ammo", 1, 0)).player.ammo() == 560


def test_click_fires_only_the_chosen_kind_of_weapon():
    for kinds, shots, beams in ((["gun"], 1, 0), (["laser"], 0, 1), (["gun", "laser"], 1, 1)):
        w = armed(Part("gun", 1, 0), Part("laser", -1, 0))
        w.hold(set(), None, w.player.pos + (100.0, 50), trigger=kinds)
        w.step()
        assert (len(w.bullets), len(w.beams)) == (shots, beams)
        for b in w.bullets:
            v = b.vel - w.player.vel
            assert math.atan2(v[1], v[0]) == pytest.approx(math.atan2(50, 99), abs=0.03)


def test_old_designs_open_without_removed_parts(tmp_path, monkeypatch):
    monkeypatch.setattr("parts.SAVE_DIR", tmp_path)
    rows = [{"kind": k, "x": x, "y": 0, "rot": 0, "keys": keys, "toggle": False}
            for x, (k, keys) in enumerate([("command", ["r"]), ("turret", ["t"]), ("missile", ["m"]), ("rack", []), ("gun", ["f"])])]
    (tmp_path / "old.json").write_text(json.dumps(rows))
    d = Design.load("old")
    assert [(p.kind, p.keys) for p in d.parts.values()] == \
           [("command", ["r"]), ("gun", ["t"]), ("strut", []), ("strut", []), ("gun", ["f"])]
    assert len(d.connected()) == 5


def bomb_away(w, held=0.0):
    """Light a bomb, hold it for a while, let go."""
    w.press("b")
    run(w, held, turn=0)
    bombs.release(w, "b")


def test_bomb_is_lit_on_press_and_let_go_on_release():
    w = armed(Part("bomb", 1, 0, 2, keys=["b"]), Part("bomb", -1, 0, 2, keys=["b"]))
    w.press("b")
    run(w, 2)
    bomb, = w.bombs
    assert w.player.bomb_count() == 15 and np.hypot(*(bomb.pos - w.player.pos)) < 1.5       # still in its bay
    bombs.release(w, "x")
    assert bomb.bay
    bombs.release(w, "b")
    run(w, bombs.FUSE - 2.1)
    assert w.bombs == [bomb] and 12 < np.hypot(*(bomb.pos - w.player.pos)) < 25 and not w.bullets
    run(w, 0.2)
    assert not w.bombs and len(w.bullets) > 100


def test_bomb_held_too_long_goes_off_in_the_ship():
    w = armed(Part("bomb", 1, 0, 2, keys=["b"]), Part("tank", -1, 0))
    w.press("b")
    run(w, bombs.FUSE + 0.5)
    assert not w.bombs and (w.player is None or len(w.player.parts) < 4)


def test_bomb_floats_free_if_its_bay_is_destroyed():
    w = armed(Part("bomb", 1, 0, 2, keys=["b"]))
    w.press("b")
    run(w, 0.5)
    w.hurt(w.player, 2, 5)
    run(w, 0.1)
    assert len(w.bombs) == 1 and w.bombs[0].bay is None
    bombs.release(w, "b")
    run(w, bombs.FUSE)
    assert not w.bombs


def test_bomb_flashes_faster_and_faster():
    w = armed(Part("bomb", 1, 0, 2, keys=["b"]))
    w.press("b")
    bomb, count = w.bombs[0], []
    for bomb.age in range(6):
        count.append(bomb.flashes)
    steps = np.diff(count)
    assert (np.diff(steps) > 0).all() and steps[-1] > 4 * steps[0]


def test_bomb_goes_off_when_it_meets_a_rock():
    w = armed(Part("bomb", 1, 0, 1, keys=["b"]))
    rock = Asteroid(w.player.pos + (6, 0), (0, 0), 3)
    w.asteroids = [rock]
    bomb_away(w)
    run(w, 0.8)
    assert not w.bombs and rock not in w.asteroids


def test_bombs_push_an_armored_ship_but_wreck_a_bare_one():
    random.seed(1)
    w = empty_space(Craft(Design.load("orion").flight_parts(), (0, 0)))
    parts = len(w.player.parts)
    for _ in range(8):
        bomb_away(w, bombs.FUSE - 1.5)
        run(w, 2, turn=0)
    assert w.player.vel[1] > 30 and len(w.player.parts) == parts
    w = armed(Part("bomb", 1, 0, 2, keys=["b"]), Part("tank", -1, 0))
    for _ in range(8):
        if w.player:
            bomb_away(w, bombs.FUSE - 1.5)
            run(w, 2, turn=0)
    assert w.player is None or len(w.player.parts) < 4


def test_wheel_picks_one_weapon_and_the_mouse_can_hold_a_bomb(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((800, 600))
    silent = SimpleNamespace(play=lambda *a: None, play_from=lambda *a: None, update=lambda *a: None)
    f = Flight(lambda: Design.load("orion").flight_parts(), "orbit", None, silent)
    send = lambda kind, **data: f.handle(pygame.event.Event(kind, **data))
    zoom, seen = f.zoom, []
    for _ in range(4):
        seen.append(f.chosen_weapon())
        send(pygame.MOUSEWHEEL, x=0, y=-1)
    assert seen == ["gun", "laser", "bomb", "gun"] and f.zoom == zoom
    send(pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0))      # lasers now
    f.update(DT)
    assert f.world.beams and not f.world.bullets
    send(pygame.MOUSEBUTTONUP, button=1, pos=(0, 0))
    send(pygame.MOUSEWHEEL, x=0, y=-1)
    send(pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0))
    f.update(DT)
    assert len(f.world.bombs) == 1 and f.world.bombs[0].bay and not f.world.beams
    send(pygame.MOUSEBUTTONUP, button=1, pos=(0, 0))
    assert f.world.bombs[0].bay is None


def test_sight_is_a_circle_and_radar_reaches_past_it():
    w = armed()
    reach = w.radar.sight
    near, far = (Asteroid(w.player.pos + np.array([math.cos(a), math.sin(a)]) * (reach + d), (0, 0), 2)
                 for a, d in ((0.8, 0), (0, 10)))
    w.asteroids = [near, far]
    run(w, 0.1)
    assert w.radar.seen(w, near) and not w.radar.seen(w, far) and id(far) not in w.radar.contacts
    w.press("r")
    run(w, 1)
    assert w.radar.seen(w, far)
    run(w, radar.TRACK_TIME)
    assert not w.radar.seen(w, far)
    np.testing.assert_allclose(w.radar.contacts[id(far)].pos, far.pos)       # still drawn, as a guess


def test_old_contact_misleads_when_a_ship_changes_orbit_until_the_next_pulse(monkeypatch):
    monkeypatch.setattr(hostiles, "steer", lambda *args: None)
    w = armed()
    foe = Craft([Part("command", 0, 0)], w.player.pos + (0, 200.0))
    w.crafts.append(foe)
    key = id(foe.parts[0])
    w.press("r")
    run(w, radar.TRACK_TIME + 2)
    foe.vel = np.array([20.0, 0])
    run(w, 5)
    assert np.hypot(*(w.radar.contacts[key].pos - foe.pos)) > 90
    w.press("r")
    run(w, 1.5)
    assert np.hypot(*(w.radar.contacts[key].pos - foe.pos)) < 0.5


def test_contact_is_dropped_when_a_pulse_finds_nothing_there():
    w = armed()
    w.asteroids = [Asteroid(w.player.pos + (0, 200.0), (0, 0), 4)]
    w.press("r")
    run(w, radar.TRACK_TIME + 2)
    assert w.radar.contacts and not w.radar.tracks
    w.asteroids = []
    w.press("r")
    run(w, 2)
    assert not w.radar.contacts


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


def tracked_shot(pulse):
    """Fire at a rock crossing in orbit, with the mouse on it. Did it hit?"""
    w = World([Part("command", 0, 0, keys=["r"]), Part("gun", 0, 1, keys=["f"])], "orbit")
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


def test_gun_leads_only_tracked_targets():
    assert tracked_shot(pulse=True)
    assert not tracked_shot(pulse=False)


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
    for file in ("world", "weapons", "bombs", "hostiles", "radar"):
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
