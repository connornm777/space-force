"""Packs the web version into one folder of plain files: python web/build.py [folder]

Everything the page needs is in that folder, Python itself included, so it can be put on any web server.
Try it with: python -m http.server -d site
"""
import hashlib
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
CACHE = ROOT / ".web-runtime"
PYODIDE = "0.29.5"                   # Python, numpy and pygame for browsers
URL = f"https://github.com/pyodide/pyodide/releases/download/{PYODIDE}/pyodide-{PYODIDE}.tar.bz2"
SHA256 = "7ae170fe06a68d11f15cbf77fc78488b4712cfbfade81c87e9b4010973cd67c8"
CORE = ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")
PACKAGES = ("numpy-", "pygame_ce-")


def fetch_runtime():
    """Download Pyodide once (400 MB) and keep only the 16 MB of it that the game uses."""
    folder = CACHE / PYODIDE
    if folder.exists():
        return folder
    CACHE.mkdir(exist_ok=True)
    archive, partial = CACHE / "pyodide.tar.bz2", CACHE / "partial"
    print("Downloading", URL)
    urllib.request.urlretrieve(URL, archive)
    with open(archive, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256:
            raise SystemExit("The download does not have the expected checksum")
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir()
    with tarfile.open(archive) as tar:
        for entry in tar:
            name = Path(entry.name).name
            if name in CORE or name.startswith(PACKAGES) and name.endswith(".whl"):
                (partial / name).write_bytes(tar.extractfile(entry).read())
    archive.unlink()
    partial.rename(folder)
    return folder


def build(site):
    shutil.rmtree(site, ignore_errors=True)
    shutil.copytree(fetch_runtime(), site / "runtime")
    for name in ("index.html", "page.js"):
        shutil.copy(WEB / name, site)
    with zipfile.ZipFile(site / "game.zip", "w", zipfile.ZIP_DEFLATED) as pack:
        for path in sorted(ROOT.glob("*.py")):
            if not path.name.startswith("test_"):
                pack.write(path, path.name)
        for path in sorted((ROOT / "designs").rglob("*.json")):
            pack.write(path, path.relative_to(ROOT))
        pack.write(WEB / "play.py", "play.py")
    shutil.copytree(ROOT / "music", site / "music")          # these are downloaded one by one, when they are needed
    print("Built", site)


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "site").resolve())
