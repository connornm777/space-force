// Loads Python, unpacks the game and calls it once per frame. The game's side of this is play.py.
const $ = id => document.getElementById(id);
const canvas = $("canvas"), SAVES = "space-force-saves";
let python, game, last = 0;

function step(message) {
  $("status").textContent = message;
  $("progress").value += 1;
}

function fail(error) {
  console.error(error);
  $("cover").hidden = false;
  $("play").hidden = $("progress").hidden = true;
  $("status").textContent = "Something went wrong. Reload the page to try again.";
  $("cover").append(Object.assign(document.createElement("pre"), { textContent: String(error) }));
}

// What play.py needs from the page.
const page = {
  size: () => [window.innerWidth, window.innerHeight],
  load() { try { return localStorage.getItem(SAVES) || "{}"; } catch { return "{}"; } },
  async music(name) {                                       // put a theme where the game looks for it
    try {
      const answer = await fetch(`music/${name}`);
      if (!answer.ok) return;
      python.FS.mkdirTree("/game/music");
      python.FS.writeFile(`/game/music/${name}.part`, new Uint8Array(await answer.arrayBuffer()));
      python.FS.rename(`/game/music/${name}.part`, `/game/music/${name}`);
    } catch { /* the fight goes on without music */ }
  },
  store(text) { try { localStorage.setItem(SAVES, text); return true; } catch { return false; } },
};

async function load() {
  step("Loading Python");
  python = await loadPyodide({ indexURL: "runtime/" });
  python.canvas.setCanvas2D(canvas);
  step("Loading pygame");
  await python.loadPackage(["numpy", "pygame-ce"], { messageCallback() {} });
  step("Loading the game");
  const answer = await fetch("game.zip", { cache: "no-cache" });
  if (!answer.ok) throw new Error(`game.zip: ${answer.status}`);
  python.unpackArchive(await answer.arrayBuffer(), "zip", { extractDir: "/game" });
  python.registerJsModule("page", page);
  step("Preparing sounds");
  await new Promise(done => setTimeout(done, 30));          // lets the message show first
  python.runPython("import sys; sys.path.insert(0, '/game')");
  game = python.pyimport("play");
  game.begin();
  step("Ready");
  $("play").disabled = false;
  $("play").focus();
}

function frame(now) {
  if (now - last > 12) {                                    // about 60 times a second, also on faster screens
    try { game.tick(Math.min(now - last, 100) / 1000); } catch (error) { fail(error); return; }
    last = now;
  }
  requestAnimationFrame(frame);
}

$("play").onclick = async () => {
  python._module.SDL2?.audioContext?.resume();              // browsers allow sound only after a click
  if ($("full").checked) {
    try {
      await document.documentElement.requestFullscreen();
      await navigator.keyboard?.lock?.(["Escape"]);         // so Esc goes to the hangar and does not leave full screen
    } catch { /* it simply stays in the window */ }
  }
  $("cover").hidden = true;
  canvas.focus();
  last = performance.now();
  requestAnimationFrame(frame);
};

window.addEventListener("resize", () => game?.resize());
window.addEventListener("pagehide", () => game?.store());
document.addEventListener("contextmenu", e => e.preventDefault());
load().catch(fail);
