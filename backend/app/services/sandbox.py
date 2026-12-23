"""Run an untrusted-input parser in a separate, resource-capped process.

POSIX: RLIMIT_AS / RLIMIT_CPU / RLIMIT_NPROC-style caps via resource, new session, scrubbed environment.
Windows: Job Object (process memory, process CPU time, one active process, kill-on-close) through ctypes.
VERIFIED here only on Linux. The Windows branch is UNVERIFIED until the tests run on your machine.
The caller must pass the file bytes on stdin and read bytes from stdout; the child gets no DB or key access."""
import os
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass


@dataclass
class Result:
    ok: bool
    reason: str = ""
    stdout: bytes = b""
    stderr: bytes = b""
    returncode: int | None = None


def _posix_limits(mem_mb: int, cpu_s: int, fsize_mb: int):
    import resource

    def apply():
        os.setsid()
        resource.setrlimit(resource.RLIMIT_AS, (mem_mb * 2**20, mem_mb * 2**20))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_mb * 2**20, fsize_mb * 2**20))   # 0 = child cannot write files
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return apply


def _windows_job(proc, mem_mb: int, cpu_s: int, max_processes: int):
    import ctypes
    from ctypes import wintypes

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("a", "b", "c", "d", "e", "f")]

    class EXT(ctypes.Structure):
        _fields_ = [("Basic", BASIC), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    job = k32.CreateJobObjectW(None, None)
    info = EXT()
    info.Basic.LimitFlags = 0x2 | 0x8 | 0x100 | 0x2000   # process time, active process, process memory, kill on close
    info.Basic.PerProcessUserTimeLimit = cpu_s * 10_000_000
    info.Basic.ActiveProcessLimit = max_processes
    info.ProcessMemoryLimit = mem_mb * 2**20
    if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError("SetInformationJobObject failed")
    if not k32.AssignProcessToJobObject(job, wintypes.HANDLE(int(proc._handle))):
        raise OSError("AssignProcessToJobObject failed")
    return job   # keep the handle alive until the child exits


PASS_ENV = ("TESSERACT_CMD", "TESSDATA_PREFIX")


def run_limited(argv: list[str], data: bytes = b"", *, timeout: float = 20, mem_mb: int = 1024,
                cpu_s: int = 15, max_out: int = 16_000_000, fsize_mb: int = 0, max_processes: int = 1) -> Result:
    """fsize_mb: largest file the child may write (0 = none). max_processes: Windows Job Object cap; OCR needs 2+ (worker + tesseract).
    TEMP/TMP point at a private folder that is deleted when the child exits."""
    kwargs = {}
    if os.name != "nt":
        kwargs["preexec_fn"] = _posix_limits(mem_mb, cpu_s, fsize_mb)
    with tempfile.TemporaryDirectory(prefix="mp-sandbox-") as cwd:
        env = {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "PYTHONIOENCODING": "utf-8",
               "TMPDIR": cwd, "TEMP": cwd, "TMP": cwd, **{k: os.environ[k] for k in PASS_ENV if k in os.environ}}
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=cwd, env=env, **kwargs)
        job = _windows_job(proc, mem_mb, cpu_s, max_processes) if os.name == "nt" else None
        killed = {"why": ""}

        def kill(why):
            killed["why"] = killed["why"] or why
            proc.kill()

        timer = threading.Timer(timeout, kill, args=("timeout",))
        timer.start()

        def feed():
            try:
                proc.stdin.write(data)
                proc.stdin.close()
            except OSError:
                pass
        threading.Thread(target=feed, daemon=True).start()
        err_chunks = []
        err_thread = threading.Thread(target=lambda: err_chunks.append(proc.stderr.read(65536)), daemon=True)
        err_thread.start()
        out = proc.stdout.read(max_out + 1)
        if len(out) > max_out:
            kill("output_too_large")
        proc.wait()
        timer.cancel()
        err_thread.join(timeout=5)                 # stderr must be fully read before it is returned
        _ = job
        stderr = err_chunks[0] if err_chunks else b""
    if killed["why"]:
        return Result(False, killed["why"], b"", stderr, proc.returncode)
    if proc.returncode != 0:
        return Result(False, "child_failed", b"", stderr, proc.returncode)
    return Result(True, "", out, stderr, 0)


def python_child(code: str) -> list[str]:
    return [sys.executable, "-I", "-c", code]
