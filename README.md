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
| Gun | Breaks up asteroids and ships. Kicks back. Uses ammo. |
| Turret gun | Slower gun that follows the mouse. Left button or its key. |
| Missile launcher | Fires homing missiles, one at a time. Holds 1. |
| Missile store | Holds 4 more missiles, shared by every launcher on the ship. |
| Ammo store | 300 rounds, shared by every gun on the ship. |
| Laser | Follows the mouse. Hold the left button or its key. Big asteroids take longer. |
| Ion thruster | Weak, burns no fuel, runs on battery power. |
| Force field | Switch on and off. Turns away most shots and nudges rocks, but shots aimed at the ship's middle get through, and so do lasers. Drains the battery. |
| Battery | Powers the three parts above. The command module slowly recharges it. |

## Flight

`Left`/`Right` turn, `Down` stops the spin, `Tab` map, wheel zoom, `Page Up`/`Page Down` time speed,
`Backspace` restart, `Esc` hangar, `F1` help, `F2` mute, `F3`/`F4` volume. Everything else is whatever you set.
Land gently on a planet or moon to refuel, recharge, restock and repair.

**Turning.** Spin is conserved: let go and the ship keeps turning. The command
module turns the ship with a reaction wheel that spins up the opposite way. When
the wheel is full (see the Wheel bar) only thrusters can turn you further.

**Radar.** You can see everything around you, but only radar shows how it is
moving. A pulse travels out, and when an echo gets back its source is tracked for
15 seconds: its trajectory is drawn, missiles can lock on to it, and a yellow
cross shows where to aim a gun to hit it. Turrets aim at the cross by themselves
while the mouse is on the target. Planets block the view behind them. Black holes
send nothing back. The dial at bottom right shows recent echoes.

**Missiles.** Hold the launcher's key and hover over a tracked target. When the brackets
turn red it is locked: let go to fire one missile. Letting go without a lock
fires nothing. If the track runs out in flight, the missile heads for where the
target should be and has to spot it from close by. The blast also hurts
your own ship if it is near.

**Hostile ships.** Raiders (gun) and gunboats (lasers) turn up once you are away
from a planet, two at most. Radar marks them in red. Hits wear parts down until
they break off, and a hostile is beaten when its command module goes.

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
| `radar.py` | Radar pulses, echoes and tracks |
| `weapons.py` | Guns, lasers and force fields |
| `missiles.py` | Missile lock, homing and explosions |
| `sound.py` | All sound effects and the background ambience, made in code |
| `hostiles.py` | Hostile ships and how they fly |
| `editor.py`, `flight.py`, `ui.py` | The two screens and shared drawing helpers |
| `test_game.py` | Physics tests: `pip install pytest`, then `python -m pytest` |
