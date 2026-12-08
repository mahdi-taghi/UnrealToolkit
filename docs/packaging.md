# Packaged builds

`ue.py package` builds, cooks, stages and archives a Win64 game with AutomationTool (BuildCookRun), and `--run` then
starts the packaged game once and checks it, since a packaged game has no Python and the bridge can't reach it.

```
ue.py package                                   # Development build -> Saved/UnrealToolkit/Packaged/Development
ue.py package --config Shipping                 # no .pdb (-nodebuginfo); no log when it runs
ue.py package --run                             # build, then run it once
ue.py package --run --no-build                  # run the build already in the archive
ue.py package --run --no-build --map /Game/Maps/Arena --exec "stat fps" --seconds 10 --strict
ue.py package --run --no-build --until "LogMyGame: Ready" --args "-dx11"
```

## The build

When the cook finishes or fails, `package` condenses its log instead of printing every line: how many errors and
warnings each log category had (`LogCook`, `LogSavePackage`, ...), each distinct message once (errors first, 25 of
each), AutomationTool's own `ERROR:` lines and its exit code by name (`Error_UnknownCookFailure`, ...). The full log
is `Saved/UnrealToolkit/package-<Config>.log`.

## Running it

`--run` finds the game binary in the archive (`Windows/<Project>/Binaries/Win64/<Project>[-Win64-<Config>].exe`; the
`<Project>.exe` beside `Windows/` is a launcher stub that starts it and exits, so waiting on the stub says nothing),
then:

1. starts it windowed (`--res`, 1280x720) with its own log (`-abslog`), `-unattended` (no dialogs) and the `--exec`
   commands (`-ExecCmds`, run once the engine is up; no commas, `-ExecCmds` splits at them);
2. waits until its log shows the map in play (`Bringing World ... up for play`), or the `--until` regex, for up to
   `--timeout` seconds;
3. lets it run `--seconds` (5), captures its window to `Saved/UnrealToolkit/package-run/game.png`;
4. closes it as its close button would (WM_CLOSE), and kills it only if it hasn't exited 30 s later;
5. reads the log: error lines (each once) and the number of warnings, a crash (`=== Critical error: ===`, `Fatal
   error`, a failed assertion, or a new folder in the build's `Saved/Crashes`), or an exit before it was ready.

The exit code is 1 when it crashed, exited early or never got ready; `--strict` adds error lines. `--json` prints the
result as data.

A Shipping build writes no log, so `--run` can only see its window, its exit and its crash folder; it counts as
ready once it has a window and has run 10 s. Package a Development or Test build to read the log.

## Checked on

UE 5.8.3, a Development build of a First Person template project (2026-12-09): packaged in 3 minutes with a warm
derived data cache; `--run` was ready 3 to 5 s after starting, the screenshot showed the level with `stat fps` from
`--exec`, and the game exited about 1.5 s after WM_CLOSE. A `--until` regex that never appears failed after
`--timeout`, and `--exec "debug crash"` was reported as a crash with its call stack and crash report folder. The cook
summary has only met a clean cook (no errors or warnings); its parsing is tested on sample lines. Shipping and Test
builds haven't been run.

## What tripped up the first version

- **One slow exit:** the first run of a fresh build took 26 s to exit, idle between `Slate User Destroyed` and
  `LogExit: Preparing to exit`; every run after took 1.5 s, with or without `-unattended`, `--exec` or the screenshot.
  `--run` waits 60 s after closing before it kills the game.
- **A crash's call stack is logged as error lines,** which buried the rest; the frames are listed under the crash
  instead.
