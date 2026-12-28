"""Prepare a private OpenIDEA launcher for one trusted module. Never edit IDE or shell settings."""
from hashlib import sha256
import json
import os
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
        # Windows curl must be able to open the file exclusively.
        with tempfile.TemporaryDirectory(dir=folder) as staging:
            tmp = Path(staging) / target.name
            subprocess.run(["curl", "-q", "--proto", "=https", "--fail", "--silent", "--show-error",
                            "--retry", "3", "--max-time", "180", "--output", str(tmp),
                            "https://repo.maven.apache.org/maven2/" + remote], check=True)
            if sha256(tmp.read_bytes()).hexdigest() != digest:
                raise SystemExit(f"Download digest mismatch: {target.name}")
            tmp.replace(target)
    elif sha256(target.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"Unexpected dependency: {target}")
    return target


def save_private(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Publish one complete configuration without following an existing destination link."""
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding=encoding, delete=False) as stream:
        stream.write(text)
    Path(stream.name).replace(path)


def setup(root: Path, module: Path) -> None:
    if not module.is_dir() or root.is_relative_to(module) or module.is_relative_to(root):
        raise SystemExit("Choose a trusted module separate from the extracted package.")
    if any(c in str(root) for c in (os.pathsep, ",", "\r", "\n")):
        raise SystemExit("Avoid commas, classpath separators and line breaks in the package path.")
    java_home = Path(os.environ.get("JAVA_HOME", ""))
    if not java_home.is_absolute() or not (java_home / "bin" / ("java.exe" if os.name == "nt" else "java")).is_file():
        raise SystemExit("Set JAVA_HOME to the absolute path of JDK 21 before setup.")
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
        "KRONOS_COMPILER_CP": os.pathsep.join(paths["compiler"]),
        "KRONOS_PLUGIN_JAR": plugin,
        "KRONOS_PROJECT_CP": os.pathsep.join(paths["project"]),
        "KRONOS_OBSERVER_JAR": str(root / "observer.jar"),
    }
    # GUI launches do not inherit the setup terminal. Store only the authorized module's inputs.
    save_private(root / "launcher.json", json.dumps(dict(env, JAVA_HOME=str(java_home)), indent=2))
    save_private(root / "python.path", sys.executable + "\n")
    if os.name == "nt":
        env["KRONOS_PYTHON"] = sys.executable
        # Windows PowerShell 5 reads UTF-8 reliably only when the file has a BOM.
        def literal(value: str) -> str:
            return "'" + value.replace("'", "''") + "'"
        lines = [f"$env:{key} = {literal(value)}" for key, value in env.items()]
        lines.append(f"$env:Path = {literal(str(root / 'bin'))} + ';' + $env:Path")
        name, encoding = "env.ps1", "utf-8-sig"
    else:
        (root / "bin/kronos-openidea").chmod(0o700)
        lines = [f"export {key}={quote(value)}" for key, value in env.items()]
        lines.append(f'export PATH={quote(str(root / "bin"))}:"$PATH"')
        name, encoding = "env.sh", "utf-8"
    save_private(root / name, "\n".join(lines) + "\n", encoding)
    launcher = "kronos-openidea.exe" if os.name == "nt" else "kronos-openidea"
    print(f"Select this launcher in OpenIDEA plugin permissions: {root / 'bin' / launcher}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 -I setup.py /path/to/trusted-module")
    setup(Path(__file__).resolve().parent, Path(sys.argv[1]).resolve(strict=True))
