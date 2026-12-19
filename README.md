# dsh-labscript

DeepSeek Harness (DSH) integration for [labscript-suite](https://labscriptsuite.org/) experiment
control. This package is now a thin DSH adapter: the tools, Python bridge, YAML protocol runner,
lyse multishot analysis, mock backend and stdio MCP server live in the companion
[`labscript-mcp`](https://github.com/yc-alphi/labscript-mcp) repository and package.

The adapter supplies only the DSH-specific behaviour:

- the ten `labs_*` tools, mounted through the DSH tools service;
- the `labscript` runtime skill;
- one-shot `allowed-once` hardware approval through DSH's approval service;
- the `/dsh-labscript/api` routes and the Plugins-page configuration form.

## Status

v0.4.0. The runtime core is `labscript-mcp@0.4.0`. The DSH plugin keeps its historical state
locations (`DSH_HOME` for runtime state, `~/.dsh-labscript` for panel snapshots and mock state).
The MCP server is not shipped in this package; start it from `labscript-mcp` when you need an MCP
host. The 0.4.0 core changes are listed in the companion
[changelog](https://github.com/yc-alphi/labscript-mcp/blob/main/CHANGELOG.md).

## Requirements

- DSH >= 0.2 and Node.js `^22.19` or `>=24`.
- Python >= 3.9. Mock mode needs `numpy >= 1.23` and `h5py >= 3.8`; real hardware needs the
  labscript-suite Python environment (`labscript`, `runmanager`, `labscript_utils`, `zprocess`
  importable).

## Install

Add the plugin to a DSH profile as `"dsh-labscript": "^0.4.0"`; `labscript-mcp@^0.4.0` is installed
as a dependency. Then restart DSH. See [docs/INSTALL.zh.md](docs/INSTALL.zh.md) for the profile
steps and the local `link:` development option.

## Configuration

The plugin receives a normal DSH config mapping. The full key reference lives in the
[labscript-mcp README](https://github.com/yc-alphi/labscript-mcp#readme); the common settings are:

    - id: dsh-labscript
      name: dsh-labscript
      config:
        python: /path/to/labscript-suite/python
        backend: labscript                 # mock-labscript is the default
        # runmanager: { host: 127.0.0.1, port: 42523, timeoutS: 10 }   # labconfig otherwise
        protocolsDir: /path/to/protocols
        scriptsFile: /path/to/scripts.json
        hardLimitsFile: /path/to/hard_limits.json
        calibrationLog: /path/to/calibration.jsonl
        pathMap:
          - { remotePrefix: "Z:/data", localPrefix: "/mnt/data" }
        reps: { global: dummy_iterator }
        postprocess:
          entry: my_analysis.analyze:analyze
          pythonPaths: [/path/to/my_analysis]
        analysis:
          enabled: true
          scriptDirs: [/path/to/lyse_multishot_scripts]
          logRoot: /path/to/analysis_logs
          timeoutS: 180
        engage:
          timeoutS: 900
          noShotS: 25
          staleS: 180
          verifyS: 8

The Plugins page edits `backend`, `python`, `runmanager` and `protocolsDir`. Everything else stays
in the profile patch. A corrupt `labscript.config.json` makes every tool refuse to run rather than
silently falling back to the mock panel.

Connection defaults: when `runmanager` is omitted, host, port and timeout come from labscript's
labconfig. `backend` defaults to `mock-labscript`; real hardware requires an explicit `backend:
labscript`. The Python interpreter must be able to import numpy and h5py. zprocess credentials are
read by labscript itself from labconfig; this package stores no credentials.

## Tools and skill

The DSH adapter mounts the same ten tools as `labscript-mcp`. Their descriptions and full behaviour
are documented in the companion README; the short version:

| Tool | Purpose |
|---|---|
| `labs_doctor` | Read-only configuration and environment diagnostic. |
| `labs_status` | Read the panel and pending-run progress. |
| `labs_set` | Write panel globals, with a snapshot and readback. |
| `labs_engage` | Submit the panel as one sequence. |
| `labs_wait` | Wait for completion; finalize protocols and their analysis. |
| `labs_data` | Read and summarize shot HDF5 data. |
| `labs_analysis` | Re-host a lyse multishot script and record its artifacts. |
| `labs_branch` | Read-only branch reachability check of the labscript. |
| `labs_protocol` | List, show and run YAML fixed-operation protocols. |
| `labs_restore` | Restore the panel from a write snapshot. |

The runtime skill `labscript` carries the operating rules (read first, prefer fixed protocols,
submit then end the turn, report missing numbers, never guess panel state). Loading it is optional
for the user but the model can invoke it.

## Approval and the MCP server

On the real backend, `labs_engage` and `labs_protocol run` call DSH's approval service and require
`allowed-once`; a rejected or unavailable approval fails closed. Panel writes do not prompt. This is
the existing DSH behaviour and is not a hardware interlock. The launch and wait tools are not
approval-gated separately; the validation and hard-limit checks precede any prompt.

The companion package also ships a stdio MCP server (`labscript-mcp`). Do not run that server and
this DSH plugin against the same runmanager or panel at the same time; there is no cross-process
lock. Stop one controller before switching. MCP hosts confirm writes per call using tool annotations
rather than this plugin's approval service.

## Development

    npm install
    npm test          # node --test, 8 tests: client bundle + adapter integration

The tests use a JavaScript fake bridge; no Python is required. They cover the ten mounted tools,
skill registration, allowed-once approval, trusted-origin `/dsh-labscript/api` config and doctor
routes, and the DSH default state locations.

## Docs

- [docs/INSTALL.zh.md](docs/INSTALL.zh.md) — DSH profile installation.
- [docs/README.zh.md](docs/README.zh.md) — Chinese guide.
- The companion `labscript-mcp` repository provides `README.md`, `docs/ENGAGE.md`, `docs/MCP.md`,
  protocol examples and the MCP/CITATION metadata.

## Boundaries

- Real hardware: engage and protocol run ask DSH for one-shot confirmation when the backend is
  `labscript`; panel writes do not. This is not a safety interlock.
- Only one controller should use a given runmanager at a time. Do not run DSH and the MCP server (or
  another labscript client) against the same panel simultaneously; there is no cross-process lock.
- `hard_limits` and `run_limits.maxTotalShots` are advisory numeric guards, not interlocks.
- `n_shots` on the panel is authoritative; reported scan axes are a heuristic, because runmanager
  does not expand tuples and an expansion setting of `none` can make an array a non-axis.
- Compilation errors are visible only in runmanager's output tab, which the tools cannot read. They
  report that no shot file appeared and ask for the tab to be pasted.
- Cancelling `labs_wait` stops waiting only; the run continues. There is no abort tool; stopping a
  BLACS queue is operator work in the BLACS GUI.
- `labs_analysis` never writes the shot HDF5 files (lyse is forced to `no_write`) and is a separate
  bridge call; its failure never changes a completed run's verdict.
- The full, itemised list of boundaries (completion detection, BLACS queue behaviour, comment-tailed
  panel values, pending-run semantics, path mapping, multi-run merging and MCP limits) is maintained
  in the companion
  [labscript-mcp README](https://github.com/yc-alphi/labscript-mcp#boundaries).

---

Development note: implemented with assistance from a DeepSeek Harness coding agent.
