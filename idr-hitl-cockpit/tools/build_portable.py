"""Builds the portable Windows package: the cockpit plus its own Python, so nothing is installed.

    python tools/build_portable.py [--out IDR-Cockpit-Portable.zip]

What goes in:
- runtime/: the official CPython for Windows (x64) from the NuGet package "python", published and
  signed by the Python Software Foundation (the same files as the python.org installer), plus the
  Windows wheels of the cockpit's packages from PyPI (Playwright, Pydantic). Not pytest.
- the cockpit files from the git HEAD (no tests, no tools, no browser download).
Runs on any OS; it only downloads and unpacks. Nothing in it is PHI.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PYTHON_VERSION = "3.12.10"
NUGET = f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON_VERSION}/python.{PYTHON_VERSION}.nupkg"
PACKAGES = ["playwright>=1.51", "pydantic>=2.6"]
ROOT = Path(__file__).resolve().parents[1]
SKIP = ("tests/", "tools/", "demo/prep_studio_demo.json", ".gitattributes", ".gitignore", "CLAUDE.md", "pytest.ini")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "IDR-Cockpit-Portable.zip"))
    ap.add_argument("--nupkg", help="a local copy of the python nupkg (else downloaded from NuGet)")
    args = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="idr-portable-"))
    app = work / "idr-hitl-cockpit"
    runtime = app / "runtime"

    # 1. The cockpit files, exactly as committed.
    archive = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=zip", "HEAD", "."], capture_output=True, check=True).stdout
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for name in z.namelist():
            if name.endswith("/") or name.startswith(SKIP):
                continue
            target = app / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
            if name.endswith(".bat"):  # git archive keeps CRLF from .gitattributes; make sure
                text = target.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                target.write_bytes(text)

    # 2. Python for Windows (signed by the Python Software Foundation).
    data = Path(args.nupkg).read_bytes() if args.nupkg else urllib.request.urlopen(NUGET, timeout=120).read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        nuspec = z.read("python.nuspec").decode()
        assert "<authors>Python Software Foundation</authors>" in nuspec and f"<version>{PYTHON_VERSION}</version>" in nuspec
        for name in z.namelist():
            if name.startswith("tools/") and not name.endswith("/"):
                target = runtime / name[len("tools/"):]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(name))
    assert (runtime / "python.exe").exists() and (runtime / "python312.dll").exists()

    # 3. The packages, as Windows wheels, unpacked into the runtime's site-packages.
    wheels = work / "wheels"
    subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--only-binary=:all:", "--platform", "win_amd64",
                    "--python-version", "3.12", "--implementation", "cp", "-d", str(wheels), *PACKAGES], check=True)
    site = runtime / "Lib" / "site-packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-index", "--no-deps", "--no-compile",
                    "--platform", "win_amd64", "--only-binary=:all:", "--python-version", "3.12", "--implementation", "cp",
                    "--target", str(site), *map(str, sorted(wheels.glob("*.whl")))], check=True)
    assert (site / "playwright" / "driver" / "node.exe").exists(), "Playwright's Windows driver is missing"
    (app / "runtime" / "PORTABLE.txt").write_text(
        f"Python {PYTHON_VERSION} for Windows (NuGet package 'python', Python Software Foundation) with: "
        + ", ".join(sorted(w.name for w in wheels.glob("*.whl"))) + "\n", encoding="utf-8")

    # 4. Zip it.
    out = Path(args.out)
    if out.exists():
        out.unlink()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(app.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(work).as_posix())
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"{out} ({out.stat().st_size / 1048576:.1f} MB) sha256 {digest}")
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
