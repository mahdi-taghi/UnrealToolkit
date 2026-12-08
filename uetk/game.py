"""`ue.py package --run`: start a packaged game, wait for it, look at it, close it, and say what went wrong.

A packaged game has no Python, so the bridge can't reach it. This module runs it as a black box:

1. finds the game binary in the archive (<archive>/Windows/<Project>/Binaries/Win64/<Project>[-Win64-<Config>].exe,
   not the launcher stub beside it, so the process we wait on is the game);
2. starts it windowed with `-abslog` (its own log), `-unattended` (no dialogs) and the `--exec` commands
   (`-ExecCmds`, run once the engine is up);
3. waits until the log shows the map in play ("Bringing World ... up for play"), or the `--until` regex;
4. lets it run `--seconds`, captures its window to a PNG, and closes it the way a player would (WM_CLOSE), killing it
   only if it doesn't exit;
5. reads the log: errors and warnings, a crash ("Fatal error", "=== Critical error: ==="), or an early exit.

A Shipping build writes no log, so only its exit, window and crash folder can be checked.
"""
import re
import subprocess
import time
from pathlib import Path

from . import logs, procs, winshot
from .project import ToolkitError

READY_RE = r"Bringing World \S+ up for play"
CRASH_RE = re.compile(r"=== Critical error: ===|\bFatal error\b|LogWindows: Error: appError called|Assertion failed:")


def find_exe(project, archive):
    """The game binary in a packaged build's archive folder."""
    archive = Path(archive)
    name = project.uproject.stem
    candidates = sorted((archive / "Windows" / name / "Binaries" / "Win64").glob(f"{name}*.exe"))
    candidates = [c for c in candidates if "CrashReportClient" not in c.name]
    if not candidates:
        raise ToolkitError(f"no packaged {name} game under {archive} (looked in Windows/{name}/Binaries/Win64): "
                           "package it first (`ue.py package`)")
    return max(candidates, key=lambda c: c.stat().st_mtime)


def is_shipping(exe):
    return Path(exe).stem.endswith("-Shipping")


def cmdline(exe, map_path=None, res="1280x720", execs=(), log_path=None, extra_args=()):
    match = re.fullmatch(r"(\d+)x(\d+)", res or "")
    if not match:
        raise ToolkitError(f"--res {res!r}: expected WIDTHxHEIGHT, e.g. 1280x720")
    for command in execs:
        if "," in command:
            raise ToolkitError(f"--exec {command!r}: the commands go through -ExecCmds, which splits at commas")
    args = [str(exe)]
    if map_path:
        args.append(map_path)
    args += ["-windowed", f"-ResX={match.group(1)}", f"-ResY={match.group(2)}", "-unattended", "-nosplash"]
    if log_path:
        args.append(f"-abslog={log_path}")
    if execs:
        args.append("-ExecCmds=" + ",".join(execs))
    return args + list(extra_args)


def analyze(text):
    """{"errors": [unique error lines], "warnings": count, "crash": the first crash line or None, "callstack": [the
    crash's first frames]} of a game log. A crash's call stack is logged as error lines; it goes to "callstack"."""
    errors, seen, warnings, crash, callstack = [], set(), 0, None, []
    for line in text.splitlines():
        level = logs.verbosity(line)
        if level in ("Error", "Fatal"):
            message = re.sub(r"^\[[^\]]*\]\[[^\]]*\]", "", line).strip()
            if "[Callstack]" in message:
                if len(callstack) < 12:
                    callstack.append(message.split("[Callstack]", 1)[1].strip())
            elif message not in seen:
                seen.add(message)
                errors.append(message)
        elif level == "Warning":
            warnings += 1
        if crash is None and CRASH_RE.search(line):
            crash = line.strip()
    return {"errors": errors, "warnings": warnings, "crash": crash, "callstack": callstack}


def _read(path):
    return Path(path).read_text(encoding="utf-8", errors="replace") if Path(path).exists() else ""


def _crash_folders(exe):
    """Crash report folders of a packaged game (<build>/<Project>/Saved/Crashes)."""
    folder = Path(exe).parents[2] / "Saved" / "Crashes"
    return {p for p in folder.iterdir() if p.is_dir()} if folder.exists() else set()


def run(project, exe, out_dir, map_path=None, execs=(), until=None, seconds=5.0, shot=True, res="1280x720",
        extra_args=(), timeout=300.0, say=print):
    """Run the packaged game once; returns the result dict (see the module docstring)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "game.log"
    shot_path = out_dir / "game.png"
    for stale in (log_path, shot_path):
        if stale.exists():
            stale.unlink()
    shipping = is_shipping(exe)
    args = cmdline(exe, map_path, res, execs, None if shipping else str(log_path), extra_args)
    pattern = re.compile(until or READY_RE)
    crashes_before = _crash_folders(exe)
    say(f"starting {Path(exe).name}" + (f" on {map_path}" if map_path else "") + f" at {res} ...")
    started = time.time()
    process = subprocess.Popen(args, cwd=str(Path(exe).parent), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    result = {"exe": str(exe), "args": args[1:], "log": None if shipping else str(log_path), "ready_s": None,
              "screenshot": None, "closed": None, "exit_code": None, "timed_out": False}
    try:
        # 1. until the map is in play (or the --until line), the game exits, or the timeout
        while True:
            if process.poll() is not None:
                break
            if not shipping and pattern.search(_read(log_path)):
                result["ready_s"] = round(time.time() - started, 1)
                break
            if shipping and procs.windows_of(process.pid) and time.time() - started > 10:
                result["ready_s"] = round(time.time() - started, 1)  # no log: a window and 10 s will do
                break
            if time.time() - started > timeout:
                result["timed_out"] = True
                break
            time.sleep(0.5)
        if result["ready_s"] is not None:
            say(f"ready after {result['ready_s']} s; running {seconds:g} s more")
            end = time.time() + seconds
            while time.time() < end and process.poll() is None:
                time.sleep(0.25)
            windows = procs.windows_of(process.pid) if process.poll() is None else []
            if shot and windows:
                try:
                    winshot.capture(windows[0]["hwnd"], shot_path, max_width=0)
                    result["screenshot"] = str(shot_path)
                except RuntimeError as e:
                    result["screenshot_error"] = str(e)
    finally:
        if process.poll() is None:
            for window in procs.windows_of(process.pid):
                procs.close_window(window["hwnd"])
            try:
                # A first launch once took 26 s to exit (between "Slate User Destroyed" and "Preparing to exit").
                process.wait(timeout=60)
                result["closed"] = "closed"
            except subprocess.TimeoutExpired:
                procs.kill_tree(process.pid)
                process.wait(timeout=30)
                result["closed"] = "killed (it didn't exit within 60 s of being closed)"
        else:
            result["closed"] = "exited on its own"
        result["exit_code"] = process.returncode
    result.update(analyze(_read(log_path)))
    new_crashes = sorted(_crash_folders(exe) - crashes_before)
    result["crash_folders"] = [str(p) for p in new_crashes]
    if new_crashes and not result["crash"]:
        result["crash"] = f"a crash report was written: {new_crashes[-1]}"
    result["took_s"] = round(time.time() - started, 1)
    return result


def failed(result, strict=False):
    """Why the run counts as failed (a list; empty when it passed)."""
    reasons = []
    if result["crash"]:
        reasons.append("it crashed: " + result["crash"])
    elif result["closed"] == "exited on its own" and result["ready_s"] is None:
        reasons.append(f"it exited (code {result['exit_code']}) before it was ready")
    if result["timed_out"]:
        reasons.append("it wasn't ready before the timeout")
    if strict and result["errors"]:
        reasons.append(f"{len(result['errors'])} error line(s) in its log (--strict)")
    return reasons


def format_result(result, strict=False, limit=20):
    lines = [f"game: {result['exe']}"]
    lines.append(f"  ready: {str(result['ready_s']) + ' s' if result['ready_s'] is not None else 'no'}; "
                 f"{result['closed']}; exit code {result['exit_code']}; {result['took_s']} s in all")
    if result.get("screenshot"):
        lines.append(f"  screenshot: {result['screenshot']}")
    elif result.get("screenshot_error"):
        lines.append(f"  no screenshot: {result['screenshot_error']}")
    if result["log"]:
        lines.append(f"  log: {result['log']}  ({len(result['errors'])} error line(s), {result['warnings']} warning(s))")
        for line in result["errors"][:limit]:
            lines.append("    " + line[:200])
        if len(result["errors"]) > limit:
            lines.append(f"    ... {len(result['errors']) - limit} more")
    else:
        lines.append("  no log: a Shipping build doesn't write one (package a Development or Test build to read it)")
    if result["crash"] and result.get("callstack"):
        lines.append("  crash call stack (first frames):")
        lines += ["    " + frame[:200] for frame in result["callstack"]]
    for path in result.get("crash_folders", []):
        lines.append(f"  crash report: {path}")
    reasons = failed(result, strict)
    lines.append("FAILED: " + "; ".join(reasons) if reasons else "OK")
    return "\n".join(lines)
