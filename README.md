# Space Force

A 2D space game with roughly real physics. Build a rocket out of parts, let the flight
computer fly it or take over any engine yourself, then launch it into a small solar system full of asteroids.

```
pip install -r requirements.txt
python main.py
```

## Hangar

- Pick a part on the left and click the grid. Touching parts are welded together.
- Right click removes. `R` rotates, `Q` mirrors, `X` deletes the selection, `Ctrl+Z` undoes, the wheel zooms.
- Under **Flying** are the keys that push and turn. Point at one to see which engines it
  fires on this ship. Red means nothing can do it. **Flight keys** explains and changes them all.
- With no part picked, click or drag a box to select parts, then press `E` and
  the key you want. Many parts can share a key and a part can have several keys.
  Pressing a key the selection already has takes it away.
- The coloured bars are weld loads at full thrust, green to red. Past 100% a weld snaps.
- Save writes to `saves/`. Click the ship's name to rename it.
- **Choose level** (`Tab`) opens the level menu, with every free flight and mission.

| Part | What it does |
| --- | --- |
| Command module | Required. Turns the ship, runs the flight computer and carries the radar. Lose it and the flight is over. |
| Fuel tank | Feeds thrusters it is welded to, but not across a separator. |
| Main thruster | Strong, for lifting off, landing and big burns. One tank lasts it about 25 seconds at full thrust. Blocked while a part is right behind the nozzle. |
| Side thruster | For turning, sliding and braking. Burns a quarter of the fuel for the same push. |
| Ion thruster | Gentle, burns no fuel. The command module makes enough power to run one without stopping. |
| Solid booster | Strongest. Own fuel for 10 seconds, cannot be shut off. |
| Stage separator | Cuts the weld on its yellow side and pushes the halves apart. |
| Strut, armor | Bracing, and protection from knocks. |
| Gun | Follows the mouse, fires fast, kicks back a little. Uses ammo. |
| Missile launcher | Launches homing missiles, one at a time. Holds 1. |
| Missile store | Holds 4 more missiles, shared by every launcher on the ship. |
| Rail gun | Fires a heavy slug at up to 600, with a huge kick. Slow to arm. Needs an ammo store. |
| Ammo store | 500 rounds for guns and 5 slugs for rail guns, shared by the whole ship. |
| Laser | Follows the mouse, never misses, wears things down steadily. Big asteroids take much longer. |
| Force field | Switch on and off. Turns away most shots and nudges rocks, but shots aimed at the ship's middle get through, and so do lasers. Drains the battery. |
| Battery | Powers lasers, ion thrusters, force fields, wormholes and the warp drive. The command module slowly recharges it. |
| Wormhole generator | Shoots out the two ends of a wormhole. Takes half a full battery. |
| Warp drive (beta) | Very fast travel in a straight line, and very risky. Runs on the battery. |

## Flight

**Flight computer.** Say where to go and it works out which engines to fire, and how hard,
so the ship goes straight even if it is lopsided. The same keys fly every ship:

| Key | Does |
| --- | --- |
| `W` `S` `A` `D` | Push forward, back, left, right |
| `Q` `E` | Turn |
| `Z` Auto-balance | On from the start. Thrusters stop any spin and hold the heading whenever you are not turning. Press to switch it off or on; also in the hangar |
| `X` Stop | Turns and burns until the ship stands still |
| `C` Along path | Points the nose along your path |
| `F` Hover | Holds still over the ground. Then `W` climbs, `S` lands softly, `A`/`D` drift |
| `V` Against path | Points the nose backward along your path |

The arrow keys also push and turn. All of these can be changed in the hangar.

**Manual engines.** An engine without a key is automatic. Give it a key (`E` in the hangar) and
only that key fires it; the computer leaves it alone. *Automatic* hands it back. Automatic ion
thrusters stop at a quarter of the battery if lasers or a force field need the rest.

**Usual part keys.** `1` guns, `2` lasers, `3` missiles, `4` rail guns, `G` force field, `T` wormhole, `5` warp drive,
`B` separators, `Space` boosters. All sit under the left hand, and all can be changed.

**Always by hand.** Boosters, separators and force fields always use their own keys.

**Weapons.** Guns, lasers, missiles, rail guns and wormholes are all fired with the left mouse button. Their
keys only choose which ones: parts that share a key form a group, pressing the key
selects it, and the mouse then fires that group. The groups are listed at top left.

`Tab` map (drag to look around, wheel to zoom),
`F5` restart, `Esc` hangar, `F1` help, `F2` mute, `F3`/`F4` volume.
Land gently on a planet or moon to refuel, recharge, restock and repair.

**Turning.** Spin is conserved: with Auto-balance off, let go and the ship keeps turning. The command
module turns the ship with a reaction wheel that spins up the opposite way. When
the wheel is full (see the Wheel bar) only thrusters can turn you further.

**Radar.** The dial at bottom right is always on and sees far more than the main view, which has a fixed zoom. It draws
rocks, planets, black holes and wreckage as white outlines and enemy ships as red flying saucers. Rocks that will hit you if you
both keep going as you are turn yellow, and in the main view they show the seconds left. The dashed blue line is your own path.
Click on the radar to fire the chosen weapons at that spot, also at things you cannot see in the main view.
Point near something, there or in the main view, and guns aim where the shot will meet it. A yellow cross shows that place.

**Missiles.** With missiles selected, hold the mouse button on a target, in the main view or on the radar. When the brackets turn red it is locked: let go to launch. Letting go
without a lock launches nothing. If the target leaves radar range, the missile heads for
where the target should be and has to spot it from close by. Missiles start slowly and
turn wide, so a ship that keeps swerving can dodge them, and one gun shot or a moment of laser blows them up. Hostile ships shoot at
missiles that get close, so distract them or send several. The blast also hurts your own ship.

**Rail gun.** With it selected, hold the mouse button to arm it and let go to fire. Arming fully takes four seconds, and the
longer you hold, the faster the slug. A pale line shows the path it would take. The damage is not a number: the slug has mass
and speed, and whatever it meets has to take up its momentum. At full speed it smashes through several parts in a row, and
the shock snaps welds all over a ship. Your own ship gets the same push backwards, so mount the gun near the middle line.
Slugs never expire. They follow gravity like you do, so a fast one leaves the planet for good, and a slow one can stay in orbit until it
hits something, which may be you. The radar shows them as pale blue dots.

**Radar range.** `R` switches the radar between near and far. Near is for dodging and shooting. Far sees ten times further, for
finding your way and aiming wormholes: small asteroids are left out, and clicking there fires no other weapon.

**Warp drive (beta).** Point the nose at open space and press `5`. After 3 seconds of charging the ship shoots off in a bubble, faster and
faster, up to about 18 times orbit speed. The turn and slide keys only bend the course a little, and with a delay. `5` again shuts it down, which
takes 2.5 seconds, and then you have the speed from before the warp. If the bubble touches anything, your ship is destroyed and the other thing
is not. A red warning counts down to whatever is in the way. Engines, weapons and force fields do nothing in warp. It takes 30
battery charge to start and 8 per second, and shuts down when the battery is empty. It does not work in hyperbolic space.

**Wormhole.** It works like a gun. Press `T` to select it, then hold the click: both ends of a wormhole shoot out
towards the mouse. One is slow and stays close, the other gets faster and faster. Let go, and they stop there and open for
15 seconds. The longer you hold, the further it reaches: about 1,000 after 2 seconds, 11,000 after 6. After 9 seconds, or
when the fast end reaches a planet, they open by themselves. The map (`Tab`) and the radar show both ends.
The near end sucks in ships, asteroids and shots around it, and the far end spits them out, so you can use it to get rid of enemies or to
shoot rocks at them. Your own ship only feels it close by. Anything fast enough can also go in at the far end, and hostile ships will follow you. Time running out does you no harm,
unless part of your ship is inside either end when it closes: those parts are cut away. The same goes for everyone else.
Both ends drift along the orbit you were on, or stay put if you were hovering or on the ground. Firing takes 50 battery
charge. It does not work in hyperbolic space. The starter ship `voyager` has both this and the warp drive.

**Hostile ships.** Raiders (gun) and gunboats (lasers) turn up once you are away
from a planet, two at most. Radar shows them in red. Hits wear parts down until
they break off, and a hostile is beaten when its command module goes.

**Asteroids.** Small ones break at one shot. Bigger ones take several, and crack more and more
before they split. They bounce off planets and moons, but stars and black holes swallow them.

**Missions.** They are in the level menu. There are nine, from landing on
Pebble to destroying the mothership, in any order. The goal is at top right, and an
arrow points to it. Finished missions are kept in `saves/`.

**Siege of Anvil.** Four rail guns on the ground guard a base of three buildings. Win by
destroying the buildings; the guns are optional. The guns shoot from up to 2,400 away at where you will be
if you keep going as you are. A red line shows where each one aims. It turns bright when the aim is
fixed, about a second before the shot, and that is the time to change course. The planet blocks
their view, so coming in low from behind it means facing one gun at a time.

**The mothership.** It fires guns and lasers, launches homing missiles you can shoot
down, and sends out raiders. Its force field turns away shots that are not aimed at its
middle, but not lasers or missiles, and goes down once both generators at its edges are gone. Everything it
fires can be shot off. It dies with the command module at its centre.

**Black hole level.** Falling asteroids make
the hole heavier and its horizon wider, so shooting them down slows its growth.
Close in there are no stable orbits, long ships are pulled apart, starlight
and lasers bend, and your clock slows, so distant things appear to speed up.

**Twin black holes.** Two holes circle each other and both pull on you, bend light and slow
your clock. Brown circles show where they will be when you get closest to the middle, so steer the
dashed line between those and not between where the holes are now.

**The ring and the pocket planets.** One starts inside a planet's ring of rocks. The other has
eight tiny planets close enough to hop between.

**Fluid space.** The whole level is filled with a thick fluid that turns slowly around a planet. It slows
everything down, and everything stirs it: engines blow jets, ships and rocks leave wakes, and explosions send
out waves that push whatever they reach. Light patches are squeezed fluid, green ones move fast.

**Hyperbolic level.** Here space itself is curved: straight lines that start out side by side
drift apart, and there is far more room further out than there should be. The floor is made of
pentagons with five right angles, which only fit together in this kind of space. You always see all
of it at once, inside a circle centred on your ship. Things shrink towards the rim, but only in
the picture. Ships, shots, missiles and lasers go straight, which looks curved unless the line
passes through you. Gravity fades much faster than usual, planets lost from sight are nearly
impossible to find again, and flying round a loop leaves you facing another way.

## Code

| File | Contents |
| --- | --- |
| `parts.py` | Part stats, ship designs, part drawing |
| `craft.py` | Rigid body flight and the weld stress check |
| `computer.py`, `controls.py` | The flight computer's maneuvers, and the flight keys |
| `world.py` | The solar system, planets, black holes, gravity, asteroids, collisions, staging |
| `levels.py`, `menu.py` | The list of levels, the ring and pocket levels, and the level menu |
| `twins.py` | The level with two black holes |
| `fluid.py` | The level filled with fluid |
| `hyperbolic.py` | The level in hyperbolic space |
| `radar.py` | What radar follows, and collision forecasts |
| `weapons.py` | Guns, lasers and force fields |
| `missiles.py` | Missile lock, homing and explosions |
| `warp.py` | The warp drive |
| `wormhole.py` | Wormholes |
| `rail.py` | The rail gun and what its slugs do |
| `sound.py` | All sound effects and the background ambience, made in code |
| `hostiles.py` | Hostile ships and how they fly |
| `missions.py` | The missions and their goals |
| `mothership.py` | The mothership boss |
| `fort.py` | The base on Anvil and its rail guns |
| `editor.py`, `flight.py`, `ui.py` | The hangar, the flight screen and shared drawing helpers |
| `test_game.py` | Physics tests: `pip install pytest`, then `python -m pytest` |
