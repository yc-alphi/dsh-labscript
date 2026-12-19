# Changelog

## 0.4.0 (2026-12-19)

- **Package split.** The host-agnostic core, Python bridge, YAML protocol runner, lyse multishot
  analysis, mock backend, MCP stdio server, protocol examples and their tests moved to the
  companion `labscript-mcp` package (0.4.0). This repository is the DeepSeek Harness adapter only.
- **Core 0.4.0 features.** `labs_analysis`, protocol `analysis:` blocks, multi-run data and
  analysis, whole-batch wait diagnosis and comment-tail-safe restore arrive through the
  dependency; the [labscript-mcp changelog](https://github.com/yc-alphi/labscript-mcp/blob/main/CHANGELOG.md)
  has the detail.
- `lib/index.js` imports `createRuntime`, `createToolDefs`, `WORKFLOW_INSTRUCTIONS`,
  `writeUiConfig` and `LabError` from `labscript-mcp`. DSH still supplies the one-shot approval
  service; `labs_engage` and `labs_protocol run` require `allowed-once` and fail closed when
  approval is unavailable.
- DSH's historical defaults are preserved: runtime state under `DSH_HOME` (`~/.dsh`), panel
  snapshots and mock state under `~/.dsh-labscript`. The core package's own default state base is
  `~/.labscript-mcp`.
- The ten tools (including `labs_analysis`), the runtime skill, the `/dsh-labscript/api`
  config/doctor routes and the browser configuration page remain available through the adapter.
- Depends on `labscript-mcp: ^0.4.0`, installed from npm as a normal runtime dependency.
- Tests: 8 DSH tests (client bundle plus adapter integration with a fake bridge); core and Python
  tests live in `labscript-mcp` (74 Node, 65 Python, 21 branch-analyzer tests).

## 0.3.9

Repository maintenance; no behaviour change. The GitHub account was renamed from `ycAlphi`
to `yc-alphi`, so `author`, `repository`, `homepage` and `bugs` in `package.json` point at
the new URLs. The old ones still redirect, so nothing breaks for existing links.

## 0.3.8

- User-facing text no longer names a deployment-specific BLACS control plugin. Stopping a
  queue that BLACS already holds is described as operator work in the BLACS GUI, true for
  any stock labscript-suite install; 0.3.7 pointed at a lab-local plugin a generic package
  must not depend on. Affects the skill, README, docs/README.zh.md, docs/ENGAGE.md and the
  note returned by the internal abort command. The vendored analyzer's docstring also drops
  lab-specific example paths.

## 0.3.7

Field round from a laboratory deployment (2026-11-18), where the plugin is driven
against a live runmanager and BLACS every day. Three behaviours changed; the rest is
reporting.

- **engage is verified, not assumed.** runmanager's `on_engage_clicked` catches every
  exception from `parse_globals` / `make_h5_files` and prints it only in its GUI output
  box, so `Client.engage()` returns normally even when nothing was compiled. `labs_engage`
  and `labs_protocol run` now wait up to `engage.verifyS` (default 8 s) for the run folder
  and its first shot file, and refuse with `ENGAGE_NOT_STARTED` instead of reporting a
  submission that never started. A successful submit says `verified: shot file(s) appeared
  in N s`.
- **A leftover pending run no longer gates engage.** `clearStalePending` threw
  `RUN_PENDING` for every unfinished run, and its auto-drop branch required
  `folder_exists`, which a silent engage failure never creates, so one phantom submission
  blocked every later engage. `resolvePending` replaces it: a zero-shot entry older than
  `engage.staleS` is dropped (`dropped_stale_pending`); anything else is superseded and
  reported (`superseded_pending`, with shot count and age). runmanager itself accepts
  another engage at any time, so the tool must not be stricter than the hardware.
  `labs_status` labels its last-run line as bookkeeping.
- **`labs_abort` removed from the tool list.** runmanager's abort only sets a sticky
  `compilation_aborted` flag that a close-following engage inherits, so "abort then engage"
  printed `Compilation aborted.` and built no shot files. Stopping an executed shot queue
  belongs to the operator in the BLACS GUI; the bridge keeps the `abort` command for
  scripts and internal use. Hints that offered `labs_abort` now point at `labs_wait` with
  an explicit `run_folder`.
- **`labs_branch`: read-only branch reachability.** Vendors the
  `tools/active_path.py` analyzer (three-valued evaluation; function bodies, loops and
  `exec` are MAYBE) and exposes it through a new `branch` bridge command. Panel mode uses
  the loaded script and the current panel globals; run mode (`run_folder=`) uses that
  run's own `.py` copy and first-shot globals, so an old shot is judged by the script that
  produced it, offline. It parses the labscript and never executes it: no writes, no runs,
  no labscript import, and it never gates engage. It reports run/skip/maybe counts and the
  switches that are true but whose gates never opened, with the parent gate that blocks
  them.
- `docs/ENGAGE.md` documents every pre-engage check, in order, and why each one exists.
- Tests: 48 python (44 + the analyzer suite + 3 integration) + 53 node.

## 0.3.5

Field audit 2026-11-16 (labscript 3.3.1, labscript_utils 3.3.1, runmanager 3.2.1,
Python 3.10.13, h5py 3.11.0). Two upstream reports were split off: labscript-utils'
`h5_lock` raising KeyError instead of ImportError, and DSH's auto-review denial being
reported to the model as "the user rejected the tool".

- labs_set now reports what the write did to the shot count: `wrote 18 keys (3 unchanged),
  n_shots 57`, the axes that survive the write, and the axis keys the batch never touched.
  A leftover scan axis (3 x 19 x 18 = 1026) is how a 21-key write became 1026 shots while
  the tool said "wrote 21 keys". `unchanged` is annotated, never skipped: an idempotent
  write is how a panel gets documented, and skipping it would change the tool's meaning.
- labs_set reports `n_shots > run_limits.maxTotalShots` without refusing: the write is
  how a panel gets repaired.
- labs_engage enforces run_limits.maxTotalShots before backend.engage(), and the tool
  layer refuses before the approval popup, so nobody is asked to approve a run that cannot
  start. Previously labs_set passed expected_n_shots=None and labs_engage never checked,
  so the limit was dead.
- Hard-limit errors now name the limit: `hard limit exceeded: n_shots 1026 > maxTotalShots
  400` instead of a bare `hard limit exceeded` (findings stay in detail).
- labs_status returns max_total_shots and prints it next to n_shots when exceeded.
- The engage approval reason carries the note (`| purpose: ...`).
- A corrupt labscript.config.json now fails loudly: every tool refuses with "config file is
  unusable: ..." and labs_doctor adds `[fail] config-file`. Falling back would silently
  drop to the profile defaults (often the mock panel) while writes still report success.
  A failed read is never cached, so fixing the file repairs the next call; the settings
  page still loads, because otherwise the file could no longer be repaired from it.
- Skill: enumerate leftover axes before writing, check n_shots == points x reps after,
  a denied write is a scope problem, contradicting numbers go in the report, a corrupt
  config is reported instead of retried.
- Tests: 44 python + 55 node.

## 0.3.4

Second round from the field. 0.3.3 stopped `labs_doctor` from importing labscript, but its
runmanager probe still ran in the same process, after the numpy/h5py checks, so it still
hit labscript_utils' process-wide import hook and reported a false `[fail]`.

- `labs_doctor` now runs the runmanager probe in a child interpreter (a new internal
  `probe` command), the same kind of process every tool call gets. Importing
  labscript_utils installs an import hook that makes any later import in the process
  unsafe, and doctor has already imported h5py by then; a child process cannot be
  poisoned by the checks that ran before it.
- `labs_data` reports `executed: M` next to `h5: N`: shot files are written before each
  shot is compiled, so the file count is not progress, and a run folder holding only
  compile artefacts now says `executed: 0`. It also prints the real expansion structure
  recorded in the shot file, `axes: name(outer, n) x [a, b](zip, n) = n_shots` (runmanager
  writes a per-group `expansion` group; `lyse.Run.get_globals_expansion` reads the same
  attrs). Two 50-point globals can be one zip axis, which the panel-product heuristic in
  `labs_status` cannot see; that line now points at `labs_data`.
- `labs_protocol show` prints the write-back plan before the run: the postprocess label
  and its configured entry, plus the `finish` panel/history targets and the restore flag.
- The runtime skill explains the three new outputs (`finish skipped`, "panel field, not a
  global", expansion axes) and the optional `scan_globals` postprocess argument.
- Tests: 41 python + 51 node.

## 0.3.3

Makes the tools report what actually happened instead of hiding it, and removes a backend
nobody could reach. Net change is negative: about 40 lines of reporting added, a dead
backend removed.

- `labs_doctor` no longer imports labscript to check the environment. That import has side
  effects (labscript's double-import denier walks the stack and leaves half-initialised
  modules behind) and it broke the runmanager probe that runs right after it in the same
  process, so a working environment was reported as two `[fail]` lines pointing at an h5py
  path. The check is now `importlib.util.find_spec` (presence only: nothing in this plugin
  imports labscript), error messages keep the exception type instead of only its text, and
  doctor prints `python-executable` so "wrong interpreter" is visible at a glance.
- `labs_status` prints a panel field passed as if it were a global (`keys: ["n_shots"]`) as
  `<value> (panel field, not a global)` instead of `<missing>`.
- `finish.panel` and `finish.history` report values they cannot write as `finish.skipped`,
  with the dotted path and the reason (`missing` / `not a number (str)`); `labs_wait` renders
  one `finish skipped:` line. These used to be dropped without a word, which reads exactly
  like "the calibration number did not land".
- Postprocess receives `scan_globals` (every axis, in plan order) when its signature accepts
  it; `scan_global` is unchanged. Dispatch uses `inspect.signature` instead of retrying on
  `TypeError`, which also stops a `TypeError` raised inside the analysis function from running
  it a second time.
- Removed the `http-sim` backend: an HTTP client for a local simulator service, added for a
  one-off benchmark in v0.1 and later renamed to hide the internal service name. It had no
  tests, no documentation and no entry on the Plugins page. `backend` is `labscript` or
  `mock-labscript` again.
- Tests: 38 python + 49 node.

## 0.3.2

Implements the upstream request written from the field (labscript-suite workflow terms and
`runmanager.remote` limits). No output field is renamed or removed.

- `n_shots` is documented and rendered as the authoritative shot count. The scan-axes line is
  labelled a heuristic: runmanager expands list/array globals but passes tuples through, and an
  expansion setting of `none` turns an array into a non-axis; neither is visible through
  `runmanager.remote`. A mismatch reads "n_shots is authoritative" instead of printing two numbers
  with no verdict. The bridge's axis guess ignores tuples and dicts, and the mock backend follows the
  same rule (it used to multiply tuples in, pinning the wrong semantics into the tests); the mock
  also keeps Python types, without which the tuple/list distinction was untestable.
- Skill and tool descriptions no longer tell the agent to "read the runmanager output": compilation
  errors appear only in runmanager's output tab (the compiler subprocess writes its traceback to
  stderr and runmanager redirects it to an in-memory Qt widget), so the instruction is now to say
  that no shot file appeared, ask the operator to paste the tab, and not guess the cause.
  `labs_set` also warns that a global name must not shadow a Python builtin or a
  `from labscript import *` name: runmanager accepts it and labscript fails at compile time.
- `compiled_not_executed` explains the other official causes: BLACS may keep a shot out of its
  queue (the shot's connection table must be a subset of the lab connection table) or put it back
  at the head after a device programming timeout; all of that is visible only in the BLACS GUI.
  More shot files than expected points at a changed panel or BLACS Repeat all / Repeat last, which
  re-runs completed shots without creating new files.
- `labs_status` reports `shuffle` (from `get_shuffle`; "unknown" when that runmanager version has
  no such method). With shuffle on, shot order is not axis order: read each shot's parameters from
  its own h5 globals.
- runmanager host/port/timeout default to labscript's labconfig when unset, resolved by
  `runmanager.remote.Client` itself (`[servers]/[ports]/[timeouts]`, port 42523, timeout 60 s);
  configured values still win. The Plugins page leaves host/port blank for that reason, and clearing
  them hands the endpoint back to labconfig. `labs_doctor` prints the effective endpoint and its
  source. The DSH-side bridge budget (`requestTimeoutMs`) defaults to 180 s so it stays above
  runmanager's client timeout instead of racing it.
- mock backend: `mock.errorInGlobals` makes `error_in_globals` true so the engagement refusal can
  be tested, and `mock.shuffle` sets the reported shuffle flag.
- Docs: a terminology table maps the plugin's short names to the suite's (shot output folder,
  sequence, shot file, parameter space/axes, acquired data) without renaming fields.
- Compilation logs stay out of scope: nothing about a compilation failure is written anywhere
  readable (see README), so no `labs_compile_log` was added; a guessed diagnosis would be worse
  than none.
- Tool descriptions stay close to their 0.2.8 size (+147 characters): the explanations live in the
  runtime skill (loaded on demand) and in the wait/engage diagnostics (shown only when they matter),
  so they do not sit in context on every turn.
- Tests: 33 python + 47 node.

## 0.2.8

Fixes from a real labscript-suite session (2026-11-14, 145 tool calls, no run submitted by the
plugin). Each defect was reproduced against the stock runmanager source before the fix.

- Fix: labs_set failed with "TypeError: 'NoneType' object is not iterable" after the write had
  already landed. runmanager's set_globals RPC is a side-effect call whose handler returns None,
  and the bridge fed that reply to dict(). It now reports the requested values and lets the
  readback decide success. When a write really fails, the error carries `landed` (what the panel
  holds now) and the hint says to read the keys back instead of claiming the panel may be half
  written and pointing at labs_restore.
- Fix: labs_wait blocked for the whole timeout when compilation aborted. It returns after
  engage.noShotS seconds (default 25) with diagnosis no_shots (no shot file appeared at all) or
  compile_stalled (files stopped appearing), so the runmanager compile error can be read instead
  of waiting 5-15 minutes. The hint says to call labs_wait again if a slow compile is expected.
- Fix: a pending run that never produced a shot blocked labs_engage forever. A pending submission
  with zero shots and older than engage.staleS (default 180 s) is dropped and reported as
  dropped_stale_pending; the RUN_PENDING error now states the run's age and both ways out.
- Fix: with pathMap configured, labs_wait(run_folder=<the folder labs_engage printed>) failed with
  RUN_FOLDER_MISSING: the pending run kept the unmapped path and the wait compared strings. Pending
  state now stores the mapped folder (raw kept as remote_run_folder) and both forms match.
- Fix: shot h5 files that only hold compiled globals were counted as progress, so h5=1/64 looked
  like "a shot ran". Progress reports n_h5 (files) and n_executed (shots with acquisition data,
  located by binary search over the file order), completion requires acquisition data in the last
  shot, and labs_status renders executed=.
- labs_protocol show prints the closest key names for plan keys missing from the loaded labscript
  (previously only the run path did), so stale protocols can be renamed without guessing.
- labs_set description: one call can mix scalars, an expression scan axis and reps=N.
- Tests: 28 python + 46 node, adding a client whose set_globals returns None, a stalled
  compilation, a stale zero-shot pending run, mapped/raw pending folders and the show suggestions.

## 0.2.7

- Fix: labs_wait no longer fails with "value is not lossless JSON". Tool results must be
  pure JSON; a completed wait could carry an undefined hint field, which the DSH host
  rejects when recording the result (the run itself was fine). labs_status pending
  progress and the aborted-wait result are cleaned the same way.
- Fix: non-ASCII arguments (e.g. a Chinese note) no longer break the bridge. Python's
  stdin on Windows uses the locale encoding (GBK); the bridge now reads stdin as UTF-8.
  Such a note used to submit the run and then fail with UnicodeEncodeError in the event
  log, which made a successful engage look failed.
- Fix: a failed event-log write can no longer turn a successful action into an error; it
  is reported on stderr and the action result is returned as usual.
- Tests: Unicode note end-to-end through the bridge process, event-log failure
  isolation, and a lossless-JSON check on tool results.

## 0.2.6

- Fix: labs_data rendered only counts. It now prints selected first-shot globals
  (keys=[...] to choose, ["*"] for all, <missing> for absent keys), the results group
  names when results: true, and a scan axis summary (unique points, min/max, median
  step, numeric column count). Pass limit to print up to 20 raw scan rows; the bridge
  only returns rows when limit is given.
- Tests: first-shot key selection, scan axis summary and columns, on-demand rows, and
  the rendered output for keys/results/scan/limit.

## 0.2.5

- labs_status can list every panel global: keys=["*"] prints all of them, sorted
  (raw=true prints the raw expressions). This makes leftover array globals visible,
  which is what makes labs_protocol refuse to run with N_SHOTS_MISMATCH.
- labs_status reports scan axes: the array-valued globals with their lengths and
  n_shots_from_arrays (their product), and flags when the panel n_shots differs from
  that product.
- labs_wait fails immediately when an explicit run folder does not exist and is not
  this session's pending run (it used to wait for the full timeout), and the result
  shows whether the folder exists.
- labs_data description: run_folder defaults to the pending run, else the last run
  submitted through this plugin (persisted across restarts).
- cmd_progress returns folder_exists.
- Tests: scan axes, all-globals rendering, wait fast-fail, progress folder_exists.

## 0.2.4

- Fix: labs_data no longer answers h5: 0 for a run folder that does not exist. A missing
  folder raises RUN_FOLDER_MISSING with the raw and mapped paths plus a hint: runmanager's
  shot output folder is the folder the NEXT run will use and only exists after engage, so
  historical runs must be passed explicitly. An existing folder with no shots reports
  empty: true instead.
- Fix: labs_status with keys=[...] drops keys that are not panel globals instead of
  returning null, so the rendered output shows <missing>. UI group names (for example
  Select_Sequence) are not globals: read their leaf keys or a run's h5.
- Descriptions: labs_status says the shot output folder is the NEXT run folder and that
  keys are leaf global names; labs_data explains the run_folder default and the error.
- Tests: missing run folder, empty run folder, missing keys dropped.

## 0.2.3

- Fix: labs_status now prints panel values. keys=[...] and raw=true were accepted but the
  rendered summary never showed any global, so the model could only see the key count
  (the tool result content is the render output; the returned object is not in context).
  With keys the selected values are printed (240 chars each, <missing> when absent);
  without keys it prints the count and a hint to pass keys.
- Tests: labs_status value rendering (values, count-only, missing keys).

## 0.2.2

- Fix: labs_status and labs_engage report pathMap-mapped paths. `labs_status.labscript`
  and `labs_status.shot_output_folder` used to be raw runmanager paths (e.g. E:\...)
  and were unusable from the agent's machine; they are now what pathMap maps them to.
  This is a field-semantics fix: read them as local paths, do not map again.
- Fix: tool output renders mapped run folders. The rendered lines of labs_engage,
  labs_wait, labs_data, labs_protocol and the pending-run progress now prefer
  `mapped_run_folder` over the raw `run_folder`.
- Fix: labs_status now lists the shot output folder, and the status progress object
  reports `mapped_run_folder`.
- Tests: pathMap exit coverage (status mapping, idempotency, progress mapping).

## 0.2.1

- Hard limits support a lower bound: limits entries can now use min as well as max
  (panel writes and scan expressions are checked on both sides).
- Boolean globals can be limited too: true/false count as 1/0, so max: 0 forbids "on"
  and min: 1 requires it.
- labs_protocol show reports keys that are missing from the currently loaded labscript;
  protocol runs ask for an explicit confirmation on real hardware before proceeding.
- labs_abort now also stops an in-flight labs_wait, so a running batch can be cancelled
  without waiting for the wait timeout.

## 0.2.0

- Safe default: backend is mock-labscript unless the config explicitly sets labscript.
- labs_abort bypasses the serial queue, so it is never blocked behind labs_wait.
- Pending/last-run state is persisted under DSH_HOME and reloaded after a restart.
- labs_doctor: read-only diagnostic for python, numpy/h5py, labscript/runmanager, paths and versions.
- Minimal Plugins-page configuration page (backend, python, runmanager, protocolsDir) + doctor results.
- Python environment requirements documented per backend.

## 0.1.0

- Eight labs_* tools: status, set, engage, wait, abort, data, protocol, restore.
- Fixed-operation YAML protocols with postprocess write-back and panel restore.
- Panel snapshots before writes plus an events.jsonl action log.
- Built-in mock-labscript backend for tests, examples and hardware-free development.
- Runmanager (labscript) backend built on the stock remote API and shot HDF5.
- Stalled-queue diagnosis, selective panel restore and accurate abort semantics.
