# Space Force

A 2D space game with roughly real physics. Build a rocket out of parts, let the flight
computer fly it or take over any engine yourself, then launch it into a small solar system full of asteroids.

```
pip install -r requirements.txt
python main.py
```

Or play it in the browser at https://connornm777.github.io/space-force/

## Career and sandbox

In the **career** you start in the hangar with just a command module. Build your first ship from guns, thrusters, tanks and struts, and fly the first mission. Each win opens the next
mission, and beating a level unlocks a set of new parts (two bosses give you what you need just before them), so rebuild your ship in between. Parts and missions you have not unlocked yet stay hidden. The hangar shows advice for the
next mission, and **Launch** always flies that one. Win them all to get the droplet and to fly any mission again. Progress and your ship are kept in `saves/career.txt`; **Start over** in the level menu erases them.

The **sandbox** has the parts and missions you have reached in the career, in any order, with the ready-made ships you can build and free flights
where you have been. Wins there do not count for the career. The two buttons at the top left
of the hangar switch between them, and each keeps its own ship.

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
- The `x` next to a ship you saved deletes it. Starter ships cannot be deleted; if you saved a changed one, `x` brings the original back.
- **Test flight** (`T`) tries the ship in empty space. Nothing is won or lost there.
- **Levels** (`Tab`) opens the level menu, with every free flight and mission.

| Part | What it does |
| --- | --- |
| Command module | Required. Turns the ship, runs the flight computer and warns of collisions. Lose it and the flight is over. |
| Fuel tank | Feeds thrusters it is welded to, but not across a separator. |
| Main thruster | Strong, for lifting off, landing and big burns. One tank lasts it about 50 seconds at full thrust. Blocked while a part is right behind the nozzle. |
| Side thruster | For turning, sliding and braking. Burns a quarter of the fuel for the same push. |
| Ion thruster | Gentle, burns no fuel. One solar panel makes enough power to run one without stopping. |
| Wheel | Drives and brakes on the ground, with springs for bumps and landings. Needs no fuel or battery. |
| Balance flight computer | Stops any spin when you are not turning. Unlocks after level 1. |
| Hover flight computer | Stops the ship and holds it in the air. Unlocks after level 2. |
| Trajectory flight computer | Flies to what the mouse is on and stays with it. Unlocks after level 3. |
| Gyroscope | Takes up the ship's spin, so it turns harder and stays steady without burning fuel. |
| Stage separator | Cuts the weld on its yellow side and pushes the halves apart. |
| Strut | Bracing. Shots and asteroids pass over it without harm, your own shots too. It still meets planets and other ships. |
| Armor | Protection from shots and knocks. |
| Shock absorber | Soaks up hard landings and crashes, so the welds are spared. Layers add up. Good as landing gear, as on `voyager`. |
| Battering ram | For flying into other ships. Soaks up the knock. |
| Gun | Follows the mouse, fires fast, kicks back a little. Uses ammo. |
| Missile launcher | Launches homing missiles, one at a time. Holds 2. |
| Missile store | Holds 10 more missiles, shared by every launcher on the ship. |
| Rail gun | Fires a heavy slug at up to 600, with a huge kick. Slow to arm. Holds 2 slugs. |
| Slug store | Holds 10 more slugs, shared by every rail gun on the ship. |
| Harpoon | Hooks asteroids, ships and planets on a chain, to pull, fling and swing. |
| Tractor beam | Pulls asteroids, ships and wrecks in, holds them and throws them. Uses the battery. |
| Ammo store | 1000 rounds, shared by every gun on the ship. |
| Laser | Follows the mouse, never misses, wears things down steadily. Big asteroids take much longer. |
| Plasma cannon | Slow, wide bolts that go right through ships and burn every part on the way. Uses the battery. |
| Force field | Switch on and off. Turns away most shots and nudges rocks. Shots aimed at the ship's middle get through but are slowed, so they hurt less. Softens explosions. Lasers pass. Drains the battery. |
| Battery | Powers lasers, ion thrusters and force fields. Does not charge by itself. |
| Warp drive | A short, very fast and very risky jump. Takes most of a full battery. |
| Solar panel | Slowly charges the batteries. Breaks easily. |

## Flight

**Flight computer.** Say where to go and it works out which engines to fire, and how hard,
so the ship goes straight even if it is lopsided. The same keys fly every ship:

| Key | Does |
| --- | --- |
| `W` `S` `A` `D` | Push forward, back, left, right |
| `Q` `E` | Turn |
| `Z` Balance | Needs a balance flight computer. Stops any spin and holds the heading whenever you are not turning. On from the start; press to switch it off or on, also in the hangar |
| `X` Hover | Needs a hover flight computer. Stops and holds still, also over the ground. Then `W` climbs, `S` lands softly, `A`/`D` drift |
| `F` Fly to | Needs a trajectory flight computer. Flies to the ship, rock or planet the mouse is on, then stays beside it at its speed. Goes around planets, but not around rocks. Pushing or turning ends it |
| `A` `D` `S` with wheels on the ground | Drive left, drive right, brake |

Without a balance computer a turning ship keeps turning: hold the other turn key and it stops. The arrow keys also push and turn. All of these can be changed in the hangar.

**Manual engines.** An engine without a key is automatic. Give it a key (`E` in the hangar) and
only that key fires it; the computer leaves it alone. *Automatic* hands it back. Automatic ion
thrusters stop at a quarter of the battery if lasers or a force field need the rest.

**Usual part keys.** Weapons are numbered from `1` in the order of the parts list, without gaps: a ship with
only lasers and a harpoon has them on `1` and `2`. `G` force field, `T` warp drive,
`Space` separators. All sit under the left hand, and all can be changed. Give a weapon your own key and it keeps
that; *Automatic* gives it a number again.

**Always by hand.** Separators, force fields and warp drives always use their own keys.

**Weapons.** Guns, lasers, missiles, rail guns, harpoons, tractor beams and plasma cannons are all fired with the left mouse button. Their
keys only choose which ones: parts that share a key form a group, pressing the key
selects it, and the mouse then fires that group. The groups are listed at top left.

**Aiming.** Each kind of weapon has its own mouse pointer. Near a target, guns and plasma cannons show a red mark joined to it
by a line: a shot at the mark hits if neither of you changes course. Rail guns show theirs once they are fully armed.

The mouse wheel zooms, out to about 1,000 from your ship.  
The compass at the bottom right shows which way each push key moves the ship. The arrows on its rim point to the planets and black holes; put the mouse on it for their names and distances. The button under it turns the view with the ship, so that forward is always up; the compass then shows a big arrow towards the original up. The map never turns.  
`Tab` map (drag to look around, wheel to zoom),
`F5` restart, `Esc` pause menu, `Space` into the hangar once you have landed there or won the mission, `F1` help, `F2` sound options, `F3`/`F4` volume.

**Sound.** `F2` opens the sound options, with a slider each for everything, level music, boss music, effects and ambience. A flight waits while they are open.
Each level of the campaign has a calm track of its own.
A short scene opens each boss fight. Nothing else moves while it plays, and a click skips it.

The comet, the mothership, the giants, the queen and the last boss have their own music, which repeats until the fight is over.
Only the hangar refuels, recharges, restocks and repairs a ship. Anywhere else a landing is just a rest.

**Turning.** Spin is conserved: without a balance flight computer, let go and the ship keeps turning. The command
module turns the ship with a small reaction wheel that spins up the opposite way, and gyroscopes add
much stronger ones. When they are full (see the Wheel bar) only thrusters can turn you further.

**Guns.** Bullets are real things that fall under gravity, and they hurt by how fast they hit. Flying away from
a shot softens it, and flying into one makes it worse.

**Plasma.** Hold the click to fire a bolt every 1.2 seconds, for 15 battery charge each. Bolts fly half as fast as bullets, so lead your target. Nothing but the ground
stops one: it burns every part, asteroid and missile it touches once, and cools a little with each part.

**Line of fire.** Guns, lasers, plasma cannons, rail guns and missile launchers do not fire through your own ship; only struts do not
count. Each weapon is checked by itself. The hangar shows in green where the selected weapon can fire, and in flight a bar
through the mouse pointer means that nothing in the chosen group has a clear line. Missiles leave the way their launcher points.

**Aiming.** Everything goes exactly where you point. Bullets, plasma bolts and slugs take time to arrive, so aim ahead of what moves.

**Warnings.** Whatever will hit you if you both keep going as you are is marked with the seconds left and a line that shows how it comes
in: rocks, wreckage, slugs and enemy missiles. If it is still off the screen, an arrow at the edge points to it. Yellow turns red below
four seconds. The dashed blue line is your own path.

**Missiles.** With missiles selected, hold the mouse button on a target. When the brackets turn red it is locked: let go to launch. Letting go
without a lock launches nothing. If the target gets more than about 1,000 away, the missile heads for
where the target should be and has to spot it from close by. Missiles start slowly and
turn wide, so a ship that keeps swerving can dodge them, and one gun shot or a moment of laser blows them up. Hostile ships shoot at
missiles that get close, so distract them or send several. The blast also hurts your own ship.

**Rail gun.** With it selected, hold the mouse button to arm it and let go to fire. Arming fully takes four seconds, and the
longer you hold, the faster the slug. A pale line shows the path it would take. The damage is not a number: the slug has mass
and speed, and whatever it meets has to take up its momentum. At full speed it smashes through several parts in a row, and
the shock snaps welds all over a ship. Your own ship gets the same push backwards, so mount the gun near the middle line.
Slugs never expire. They follow gravity like you do, so a fast one leaves the planet for good, and a slow one can stay in orbit until it
hits something, which may be you. You are warned of any that will.

**Warp drive.** `T` starts it. It warms up for 1.2 seconds while you still fly as usual, then wraps the ship in a bubble for 40 seconds.
Click a place, also while it warms up, and the ship races there at up to 2,100. Close places are approached
more slowly. For far ones, open the map with `Tab` and click there: away from planets and stars the bubble gets up to 30 times faster.
Clicking a planet on the map takes you to a place beside it, but nothing steers you around what lies between. Hold the click to follow the mouse. Flying straight is free, but turning drags on the welds: the faster you go and the further the
place is off your path, the more. The yellow lines show the widest turn the ship survives at its speed, so stay between them, or click
close by to slow down first. Compact, well braced ships with the drive in the middle turn hardest, and the hangar shows the limit.
Whatever the bubble touches destroys the ship: planets, asteroids, other ships. Engines and weapons rest in the bubble. `T` again calls it off, which is wise once you have arrived.
Afterwards you have the speed you had before. It costs 150 battery charge once the bubble forms, and a full battery holds 200. Solar panels do not work in there. The starter ship `voyager` has one.

**Harpoon.** Select it, then click to shoot the hook at an asteroid, a ship, wreckage or a planet up to 250 away. Hold the click to wind the chain in and
click the right button to let go. A chain only pulls, and it pulls you as hard as the catch, so a big rock moves you more than you move it.
To fling something, get it circling you, wind it in to make it faster, and let go: the yellow dots show where it would fly.
Hooked to a planet, you swing around that spot, and winding in lets you down to the ground.
Other weapons can be used while the chain holds. The starter ship `whaler` has a harpoon, tractor beams and a gyroscope.

**Tractor beam.** Select it, then hold the click on an asteroid, ship or wreck up to 200 away to pull it in. It stops just
short of the ship. Let go and the beam keeps holding it beside you, also after you select another weapon. Click somewhere
else to throw it there. If the ship is in the way it swings around first, and a throw at an enemy ship leads it. Right click
lets go gently, or holds a thing where it is when the beam is empty.
It pushes the ship as hard as the catch, so a big rock moves you more. Each beam uses 12 charge a second to pull and 6 to
hold, and several on one ship add up. It cannot grip planets, anything bolted to one, or huge things like the whale, the comet and the mothership.

**Battering ram.** Put it at the very front and fly into things. It takes hard knocks and passes on only a tenth of them, so the ship you hit
breaks and yours holds. Asteroids crack or split. Hitting at 30 or so works well; much faster gets risky, because the wreckage can hit
the rest of your ship. The starter ship `rhino` has three.

**Hostile ships.** Raiders (gun) and gunboats (lasers) turn up once you are away
from a planet, two at most. Hits wear parts down until
they break off, and a hostile is beaten when its command module goes.

**Asteroids.** They keep to belts around some planets and the sun, drawn as two thin rings when you zoom out. The space in between is clear. Small ones break at one shot. Bigger ones take several, and crack more and more
before they split. They bounce off planets and moons, but stars and black holes swallow them.

**Campaign.** Twenty missions in five levels of four: Home, Rust and Anvil, the flying saucers, the hive, and the black holes. The missions of a level follow
each other in the same world. Once everything is done the mission is complete and saved. Press `Space` to go to the hangar from wherever you are; a whole ship waits there. Only the second mission makes you land on the pad.
Landings that are a goal score 100 points, up to 500 more for an intact ship and 400 more for the landing pad. Among the black holes a green arrow on the compass points to it. The goal is at top right, and an arrow points to it. The sandbox has
those you have reached, in any order. Finished missions are kept in `saves/`.

**The hangar.** Every level of the campaign has one: a pad on a planet, or a station in orbit among the black holes. Land on the pad, or float
slowly into the ring, and the ship is refuelled, restocked and repaired. Press `Space` there to go in and change the ship; **Launch** brings it
back out and the flight goes on where it was.

**Saving.** Every landing at the hangar saves the flight, except while the comet is still coming. `Esc` pauses with a menu. Giving up from there, or losing the ship,
puts everything back to how it was at the last landing. A win is saved right away. `F5` starts the current mission again.

**Atmosphere.** Home and, more thinly, Roswell have air up to 150 above the ground, thickest at the bottom. It slows ships, shots, rocks
and wreckage. Parts behind other parts are sheltered, so a narrow ship flies better. Nothing falls faster than about 45 near the ground for long.
Small rocks that come in fast burn up. The dashed path takes the air into account.

**Deep impact.** The boss of the first level. A comet hits Home in under two and a half minutes, so fly out to meet it. The orange line shows where it is heading, and turns green once
it is going to miss. Push it with the ship, or hit it with anything heavy. It can also be broken up: small pieces burn up in the
air, but each big piece is a new danger. If one hits, a tidal wave of rock and wreckage runs around Home, the planet burns, and the mission is lost.

**The hungry dark.** After the close pass a pirate comes for the gold that circles the hole. He loses his cursed treasure in it and jumps in after it, and his greedy soul wakes the hole up. From then on it keeps eating the gold around it, and its arms grab that first. Its six arms go up to 520
from the hole for rocks and ships, hold on and pull them in, and now and then one lunges further. They are only darkness, and shots go right
through them. Come within 540 and the eye opens: hit it until it shuts, and every arm lets go and can be hurt for 16 seconds. Then they are
darkness again, so go back for the eye. An arm that is hurt comes after you. You can also pull away with strong engines. In free flight they grow back.
Once all six are off, the hole swells to 16 times its size within 13 seconds, so get away at once. Then it throws eleven small black
holes at you, one after the other, and shrinks with each. They cannot be shot, only dodged. It waits if you go too far away. After
that it is as small as at the start, keeps its eye shut in fear and shoots beams of radiation in all directions. A beam is a harmless thread for
1.5 seconds, so get out of its way before it swells. Between the beams the eye peeks out for a moment if you are within 650. Shoot it then. It shrinks
with every beam and every hit, but only hits can beat it. Somebody else strikes the final blow.

**Driving.** The starter car `buggy` has wheels. On the ground `A` and `D` drive it and `S` or `X` brakes. `W` fires its thruster
to jump. While auto-balance is on it keeps its wheels down in the air, and rolls back onto them if it tips over.

**The long way to Rust.** Levels 1 and 2 take place in the same solar system: the Sun, Home with its moon Pebble, Rust and Anvil. This first mission starts on Home, and Rust is about 5,500 away. Both have a hangar.

**Get off my lawn.** The only mission on foot: a farmer on Roswell with a shotgun against five grays, two and then three. `A` and `D` walk, `W`
jumps, and the mouse aims and shoots. Their phaser bolts are slow enough to jump over. The gun holds six shells and reloads by itself.
The farmer can take about five hits and recovers after a few seconds without one.
Afterwards, walk into the hangar to get to the ship builder.

**Cattle rustlers.** Saucers fly low over the farms on Roswell and lift cows and people on board, three at a time, then leave with them.
Shoot a saucer down and everybody on it floats back to the ground. Lose all 24 and you have to start again.

**They came from space.** Six flying saucers come, one or two at a time. They ignore inertia, fire short bursts, and use tractor
beams to throw rocks at you or drag you in. Nothing can be shot off a saucer: its hull cracks more and more, and then the whole thing bursts. Every second one goes for the farms instead.

**Ayyy lmao.** Three grays zap themselves and one of their saucers with a ray gun until they are giants. The giant grays walk around
Roswell, shoot big slow bolts of plasma, and kick ships that get too close. Their guns glow just before they fire. Hits on the head count
double. The giant saucer fights like the small ones and takes far more damage. Destroy all four.

**Whale rider.** Something enormous circles, then charges and swallows what it catches. Its fins push asteroids backward, and
each one drives it forward, so it is slower where there are no rocks. Get out of the way of its mouth, harpoon it, wind yourself
in and stay on its back for 20 seconds. After that it swims to the mouse. Killing it wins too, but its blubber soaks up nearly
everything. Once it is tame, steer it at spiders: it sucks in and swallows whatever is ahead of its mouth, and
four of them win the mission. Some settle on its skin, and with three or more there it is in too much pain to eat, so shoot them off. Only shots at the head from less than about 80 away do all their damage, and it takes about ten slugs from fully
armed rail guns. Its eyes go out one by one as it weakens. It can also be flown freely.

**Black holes.** Fly between the two holes, then feed them asteroids: each one that falls in brings them closer, until they merge into one.
Next comes a close pass around that hole, and then somebody moves in. All four missions are one flight, without going back to the base.

**Gold rush.** Golden asteroids circle Sahra, the insects' planet, and they are what the war is about. Catch them with a harpoon or
tractor beam and drop them in either of the two bins on Oasis, next to the hangar. A whole one holds 100 tons and 300 are needed. They are heavy and hard
to break, and pieces count for what they hold. The ant lions throw boulders at anyone who comes near.

**Eight legs.** Spiders hop between the rocks around Sahra and leap at ships within 240. One that lands on yours cuts through a part in
about five seconds, then moves on. Weavers, the pale green ones, shoot a thread at ships within 320 and climb along it, however fast you fly. Shoot them on the way over, or tear the thread. Shoot it, turn on a force field, or spin fast to shake it off. Two giant ant lions live in the ground
of Sahra and hurl boulders at ships within 900. Closer than about 130 to the ground near one of their pits, they bite.

**The queen.** She sits on Sahra, on the side without ant lions. Her eggs stick to ships, rocks and the ground, and hatch a spider after
3.5 seconds unless they are shot. She also throws asteroids. From above, her shell lets through only a sixteenth of the damage, so
come in low or land beside her, but not within reach of her claws.
At first her shell is closed and nothing gets through it. Only the tame whale can crack it: harpoon it, ride it, and steer it at her with the mouse.
On the way it eats her spiders and keeps rocks and ant lions off its rider, and eggs burst on its hide. Once it is close it bites her, which costs her a quarter of
her health, but she drives her stinger into it and the poison kills it. From then on you fight her alone.
She lays three eggs at a time, and up to 18 spiders hatch. She also spits webs: one that hits slows your ship and drags it towards her for 7 seconds. Shoot it, spin fast, or switch on a force field to get free.

**Siege of Anvil.** Four rail guns on the ground guard a base of three buildings. Win by
destroying the buildings; the guns are optional. The guns shoot from up to 2,400 away at where you will be
if you keep going as you are. A red line shows where each one aims. It turns bright when the aim is
fixed, about a second before the shot, and that is the time to change course. The planet blocks
their view, so coming in low from behind it means facing one gun at a time.

**The mothership.** It belongs to the machine people: humans who left Earth long ago, turned themselves into machines, and now want Rust. It fires guns and lasers, launches homing missiles you can shoot
down, and sends out raiders. Its force field turns away shots that are not aimed at its
middle, but not lasers or missiles, and goes down once both generators at its edges are gone. Everything it
fires can be shot off. It dies with the command module at its centre.

**Black hole level.** Falling asteroids make
the hole heavier and its horizon wider, so shooting them down slows its growth.
Close in there are no stable orbits, long ships are pulled apart, and starlight
and lasers bend. Whatever crosses the horizon is gone.

**Twin black holes.** Two holes circle each other and both pull on you and bend light. Brown circles show where they will be when you get closest to the middle, so steer the
dashed line between those and not between where the holes are now.

## In the browser

It is the same game with the same levels, run by [Pyodide](https://pyodide.org), which is Python for browsers. It takes a few
seconds to load, and runs at less than half the speed it has on a computer. Ships, keys and progress are kept in the browser.
Every change on `main` is published by `.github/workflows/website.yml`. To try it on your own computer:

```
python web/build.py
python -m http.server -d site
```

Then open http://localhost:8000. The first build downloads 400 MB and keeps 16 MB of it.

## Code

| File | Contents |
| --- | --- |
| `parts.py` | Part stats, ship designs, part drawing |
| `craft.py` | Rigid body flight and the weld stress check |
| `computer.py`, `controls.py` | The flight computer's maneuvers, and the flight keys |
| `world.py` | The solar system, planets, black holes, gravity, asteroids, collisions, staging |
| `levels.py`, `menu.py` | The list of levels, some of the levels themselves, and the level menu |
| `warp.py` | The warp drive |
| `air.py` | Atmospheres: drag and shooting stars |
| `base.py`, `comet.py`, `doom.py` | The hangar out in the world, the comet, and what it does to Home |
| `arrival.py` | The scene in which the pirate loses his treasure and the black hole wakes up |
| `kraken.py` | What lives in the black hole |
| `bug.py`, `spiders.py`, `queen.py` | Ant lions, spiders and their eggs, and the insect queen |
| `onfoot.py`, `mining.py` | The mission on foot, and the gold |
| `twins.py` | The level with two black holes |
| `radar.py` | What the ship keeps track of, and collision forecasts |
| `weapons.py` | Guns, lasers and force fields |
| `missiles.py` | Missile lock, homing and explosions |
| `droplet.py`, `archangel.py`, `lightning.py` | Two secrets |
| `ending.py` | What happens once the last boss is beaten |
| `harpoon.py`, `tractor.py` | The harpoon and its chain, and the tractor beam |
| `rail.py` | The rail gun and what its slugs do |
| `music.py`, `music/`, `soundmenu.py` | The music, its files, and the sound options |
| `tools/compose.py` | Makes most of the music. Only needed to change it |
| `sound.py` | All sound effects and the background ambience, made in code |
| `hostiles.py` | Hostile ships and how they fly |
| `missions.py` | The missions and their goals |
| `career.py` | What each mission unlocks, and the pilot's progress |
| `saucers.py`, `visitors.py` | The flying saucers, the grays and the giants |
| `intro.py` | The scenes before the boss fights |
| `whale.py`, `sting.py` | The space whale, and its end in the fight against the queen |
| `herd.py`, `cattle.py` | The cows and people that saucers take, and how they are drawn |
| `mothership.py` | The mothership boss |
| `fort.py` | The base on Anvil and its rail guns |
| `editor.py`, `flight.py`, `ui.py` | The hangar, the flight screen and shared drawing helpers |
| `web/` | The page that runs the game in a browser, and `build.py`, which packs it all into one folder |
| `test_game.py` | Physics tests: `pip install pytest`, then `python -m pytest` |
