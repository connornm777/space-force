# Space Force

A 2D space game with roughly real physics. Build a rocket out of parts, give the
parts your own keys, then launch it into a small solar system full of asteroids.

```
pip install -r requirements.txt
python main.py
```

## Hangar

- Pick a part on the left and click the grid. Touching parts are welded together.
- Right click removes. `R` rotates, `M` mirrors, `Ctrl+Z` undoes, the wheel zooms.
- With no part picked, click or drag a box to select parts, then press `K` and
  the key you want. Many parts can share a key and a part can have several keys.
  Pressing a key the selection already has takes it away.
- The coloured bars are weld loads at full thrust, green to red. Past 100% a weld snaps.
- Save writes to `saves/`. Click the ship's name to rename it.

| Part | What it does |
| --- | --- |
| Command module | Required. Turns the ship and sends radar pulses (`R` by default). Lose it and the flight is over. |
| Fuel tank | Feeds thrusters it is welded to, but not across a separator. |
| Thruster / small thruster | Burn tank fuel. Blocked while a part is right behind the nozzle. |
| Side thruster | For turning. Joins in with `Left`/`Right`/`Down` by itself and burns a quarter of the fuel. |
| Solid booster | Own fuel, cannot be shut off. |
| Stage separator | Cuts the weld on its yellow side and pushes the halves apart. |
| Strut, armor | Bracing, and protection from knocks. |
| Gun | Follows the mouse, fires fast, kicks back a little. Uses ammo. |
| Missile launcher | Launches homing missiles, one at a time. Holds 1. |
| Missile store | Holds 4 more missiles, shared by every launcher on the ship. |
| Ammo store | 500 rounds, shared by every gun on the ship. |
| Laser | Follows the mouse, never misses, wears things down slowly. Big asteroids take longer. |
| Ion thruster | Weak, burns no fuel, runs on battery power. |
| Force field | Switch on and off. Turns away most shots and nudges rocks, but shots aimed at the ship's middle get through, and so do lasers. Drains the battery. |
| Battery | Powers the three parts above. The command module slowly recharges it. |

## Flight

**Weapons.** Guns, lasers and missiles are all fired with the left mouse button. Their
keys only choose which ones: parts that share a key form a group, pressing the key
selects it, and the mouse then fires that group. The groups are listed at top left.

`Left`/`Right` turn, `Down` stops the spin, `Tab` map, wheel zoom, `Page Up`/`Page Down` time speed,
`Backspace` restart, `Esc` hangar, `F1` help, `F2` mute, `F3`/`F4` volume. Everything else is whatever you set.
Land gently on a planet or moon to refuel, recharge, restock and repair.

**Turning.** Spin is conserved: let go and the ship keeps turning. The command
module turns the ship with a reaction wheel that spins up the opposite way. When
the wheel is full (see the Wheel bar) only thrusters can turn you further.

**Sight and radar.** You see what is inside a circle as wide as the starting view.
Planets always show. For anything else further out, send a radar pulse. When an echo
gets back its source is tracked for 15 seconds: you see where it is and its
trajectory, and a yellow cross shows where to aim to hit it. Guns aim at the cross
by themselves while the mouse is on the target. After that an outline
follows the orbit it was last seen on, so a ship that has changed course will not be
there. Planets block the view behind them. Black holes send nothing back. The
dial at bottom right shows recent echoes.

**Missiles.** With missiles selected, hold the mouse button on a target that radar is
tracking. When the brackets turn red it is locked: let go to launch. Letting go
without a lock launches nothing. If the track runs out in flight, the missile heads for
where the target should be and has to spot it from close by. Missiles are slow, and
one gun shot or a moment of laser blows them up. Hostile ships shoot at
missiles that get close, so distract them or send several. The blast also hurts your own ship.

**Hostile ships.** Raiders (gun) and gunboats (lasers) turn up once you are away
from a planet, two at most. Radar marks them in red. Hits wear parts down until
they break off, and a hostile is beaten when its command module goes.

**Missions.** Open the list above the launch button. There are six, from landing on
Pebble to destroying the mothership, in any order. The goal is at top right, and an
arrow points to it. Finished missions are kept in `saves/`.

**The mothership.** It fires guns and lasers, launches homing missiles you can shoot
down, and sends out raiders. Its force field turns away shots that are not aimed at its
middle, but not lasers or missiles, and goes down once both generators at its edges are gone. Everything it
fires can be shot off. It dies with the command module at its centre.

**Black hole level.** Choose it above the launch button. Falling asteroids make
the hole heavier and its horizon wider, so shooting them down slows its growth.
Close in there are no stable orbits, long ships are pulled apart, starlight
and lasers bend, and your clock slows, so distant things appear to speed up.

## Code

| File | Contents |
| --- | --- |
| `parts.py` | Part stats, ship designs, part drawing |
| `craft.py` | Rigid body flight and the weld stress check |
| `world.py` | Levels, planets, black holes, gravity, asteroids, collisions, staging |
| `radar.py` | What the pilot can see, radar pulses, tracks and last known orbits |
| `weapons.py` | Guns, lasers and force fields |
| `missiles.py` | Missile lock, homing and explosions |
| `sound.py` | All sound effects and the background ambience, made in code |
| `hostiles.py` | Hostile ships and how they fly |
| `missions.py` | The missions and their goals |
| `mothership.py` | The mothership boss |
| `editor.py`, `flight.py`, `ui.py` | The two screens and shared drawing helpers |
| `test_game.py` | Physics tests: `pip install pytest`, then `python -m pytest` |
