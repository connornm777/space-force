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
| Bomb bay | Holds 8 bombs. Press to light one, let go to drop it. See Bombs below. |
| Ammo store | 500 rounds, shared by every gun on the ship. |
| Laser | Follows the mouse, never misses, wears things down slowly. Big asteroids take longer. |
| Ion thruster | Weak, burns no fuel, runs on battery power. |
| Force field | Switch on and off. Turns away most shots and nudges rocks, but shots aimed at the ship's middle get through, and so do lasers. Drains the battery. |
| Battery | Powers the three parts above. The command module slowly recharges it. |

## Flight

The left mouse button fires one kind of weapon at the mouse: guns, lasers or bombs.
Scroll the wheel to choose which. Each weapon also has its own key. Zoom with `-` and
`=`, or hold the right mouse button and scroll. On the map the wheel zooms.

`Left`/`Right` turn, `Down` stops the spin, `Tab` map, `Page Up`/`Page Down` time speed,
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

**Bombs.** Pressing the key lights a bomb in its bay, and letting go drops it the way the
bay points, straight through your own ship. It goes off 5 seconds after lighting, so
the longer you hold it the sooner it bursts, and it will go off in the bay if you
never let go. It flashes and ticks faster as the time runs out. The particles hit
everything, you included. They wreck ordinary parts, but armor takes many bombs and
gets a hard shove, which is the idea behind the `orion` starter ship.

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
| `radar.py` | What the pilot can see, radar pulses, tracks and last known orbits |
| `weapons.py` | Guns, lasers and force fields |
| `bombs.py` | Bombs and the particles they burst into |
| `sound.py` | All sound effects and the background ambience, made in code |
| `hostiles.py` | Hostile ships and how they fly |
| `editor.py`, `flight.py`, `ui.py` | The two screens and shared drawing helpers |
| `test_game.py` | Physics tests: `pip install pytest`, then `python -m pytest` |
