"""One compiler process per language server with fresh FIR sessions for every edit."""
import atexit
import os
from pathlib import Path
import select
import struct
import subprocess
import tempfile
import threading
import time


class CompilerWorker:
    """Serialize snapshots. A timeout or broken pipe discards the entire worker."""

    def __init__(self):
        self.lock = threading.Lock()
        self.process = None
        self.home = None
        self.signature = None

    def close(self):
        process, self.process = self.process, None
        if process is not None:
            process.stdin.close()
            try:
                process.wait(timeout=0.35)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdout.close()
        if self.home is not None:
            self.home.cleanup()
            self.home = None

    def start(self, java, compiler_cp):
        """Never import environment overrides or execute build scripts from the module."""
        signature = (java, compiler_cp)
        if self.process and self.process.poll() is None and signature == self.signature:
            return
        self.close()
        self.home = tempfile.TemporaryDirectory(prefix="kronos-worker-")
        home = str(Path(self.home.name).resolve())
        args = [str(java), "-Xmx1024m", "-XX:TieredStopAtLevel=1", "-Dfile.encoding=UTF-8",
                "-Djava.awt.headless=true", f"-Djava.io.tmpdir={home}", f"-Duser.home={home}",
                "-Dkotlin.colors.enabled=false", "-classpath", compiler_cp,
                "com.kotlinorm.openidea.observer.SnapshotCompiler", "--worker"]
        env = dict(HOME=home, TMPDIR=home, LANG="C.UTF-8", PATH="/usr/bin:/bin")
        self.process = subprocess.Popen(args, cwd=home, env=env, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self.signature = signature

    def compile(self, java, compiler_cp, work, options, check_cancel, timeout, limit):
        """Keep a cancelled snapshot alive only until its worker has stopped writing."""
        with self.lock:
            check_cancel()
            self.start(java, compiler_cp)
            child = self.process
            payload = "\0".join([str(work), *options]).encode()
            if len(payload) > 8388608:
                raise ValueError("Compiler arguments too large")
            deadline = time.monotonic() + timeout
            try:
                frame = memoryview(struct.pack(">I", len(payload)) + payload)
                while frame:
                    count = child.stdin.write(frame)
                    if not count:
                        raise RuntimeError("Compiler pipe closed")
                    frame = frame[count:]
                while True:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Compiler timed out")
                    for file in ("compiler.log", "observations.tsv", "ranges.tsv", "diagnostics.tsv", "scopes.tsv"):
                        path = work / file
                        if path.exists() and path.stat().st_size > limit:
                            raise RuntimeError("Kotlin compiler output exceeds size limit")
                    if select.select([child.stdout], [], [], 0.05)[0]:
                        result = child.stdout.read(1)
                        if not result:
                            raise RuntimeError("Compiler worker exited unexpectedly")
                        if result[0] > 1:
                            self.close()
                        return result[0]
                    check_cancel()
            except BaseException:
                self.close()
                raise


worker = CompilerWorker()
atexit.register(worker.close)
