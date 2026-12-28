"""Prepare a private OpenIDEA launcher for one trusted module. Never edit IDE or shell settings."""
from hashlib import sha256
from pathlib import Path
from shlex import quote
import subprocess
import sys
import tempfile


def dependency(folder: Path, remote: str, digest: str) -> Path:
    """Use only the Maven Central artifact pinned by the release, even on a warm cache."""
    target = folder / Path(remote).name
    if target.is_symlink():
        raise SystemExit(f"Unexpected symlink: {target}")
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=folder) as tmp:
            subprocess.run(["curl", "-q", "--proto", "=https", "--fail", "--silent", "--show-error",
                            "--retry", "3", "--max-time", "180", "--output", tmp.name,
                            "https://repo.maven.apache.org/maven2/" + remote], check=True)
            if sha256(Path(tmp.name).read_bytes()).hexdigest() != digest:
                raise SystemExit(f"Download digest mismatch: {target.name}")
            target.hardlink_to(tmp.name)
    elif sha256(target.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"Unexpected dependency: {target}")
    return target


def setup(root: Path, module: Path) -> None:
    if not module.is_dir() or root.is_relative_to(module) or module.is_relative_to(root):
        raise SystemExit("Choose a trusted module separate from the extracted package.")
    if any(c in str(root) for c in ":\r\n"):
        raise SystemExit("The package path cannot contain colons or line breaks.")
    folder = root / "lib"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink():
        raise SystemExit("The dependency directory must not be a link.")
    paths = {"compiler": [], "project": [], "plugin": []}
    for line in (root / "runtime.lock").read_text().splitlines():
        role, digest, remote = line.split()
        path = str(dependency(folder, remote, digest))
        for key in (("compiler", "project") if role == "both" else (role,)):
            paths[key].append(path)
    plugin, = paths["plugin"]
    env = {
        "KRONOS_PROJECT_ROOT": str(module),
        "KRONOS_COMPILER_CP": ":".join(paths["compiler"]),
        "KRONOS_PLUGIN_JAR": plugin,
        "KRONOS_PROJECT_CP": ":".join(paths["project"]),
        "KRONOS_OBSERVER_JAR": str(root / "observer.jar"),
    }
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as stream:
        for key, value in env.items():
            stream.write(f"export {key}={quote(value)}\n")
        stream.write(f'export PATH={quote(str(root / "bin"))}:"$PATH"\n')
    Path(stream.name).replace(root / "env.sh")
    print("Ready. In this terminal run: source ./env.sh")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 -I setup.py /path/to/trusted-module")
    setup(Path(__file__).resolve().parent, Path(sys.argv[1]).resolve(strict=True))
