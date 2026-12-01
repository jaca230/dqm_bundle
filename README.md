# PIONEER DQM demo bundle

This repository pins and orchestrates the complete local DQM demonstration:

```text
four MIDAS simulator frontends
              │
              ▼
     zmq_publisher + containerized Gaudi online pipeline
              │ ZeroMQ
              ▼
         dqm_gateway
              │ bounded HTTP views
              ▼
      MIDAS-hosted React dashboard
```

The bundle does not clone or build the complete PIONEER simulation. It pins
only the PIONEER top-level build files, `shared`, and `reco_testbeam`, then
constructs a minimal ignored source layout used inside the existing Gaudi
Apptainer image.

## Builder-aware online pipeline

The simulator and Gaudi pipeline support current SAMPIC `BD/BC/BS/BT` and
HDSoC `HB/HC/HS` builder banks, plus compact standalone frontend banks. Crate and
board identifiers reach the existing gateway/webapp schemas. Every event is
processed; the demo publishes plot snapshots once per second, independent of
input rate.

For development on component branches, including uncommitted changes:

```sh
./scripts/build.sh --working-tree --jobs 4
./scripts/run.sh --rate-hz 100 --hdsoc-windows 61
```

`--working-tree` preserves the component checkouts and copies the current
`reco_testbeam` working files into the container build layout. Normal setup
rejects uncommitted detector code rather than silently archiving stale HEAD.
The ordinary build still uses committed, pinned sources.

Simulator options: `--bank-mode builder|frontend`,
`--sampic-mode periodic_readout|time_grouping`, `--hdsoc-windows 1..61`, and
`--dummy-cut-every N` (`0` disables selection; `1` removes all SAMPIC/HDSoC data
while preserving builder envelopes). These fixtures synthesize final banks;
they do not run the actual hardware UDP/collector/builder chain.

If host MIDAS exports incompatible host ROOT/Conda flags, set
`PIONEER_GAUDI_MIDAS_SOURCE` in `.env` to a complete MIDAS source checkout. The
sidecar scripts build and use a separate MIDAS installation under ignored
publisher artifacts; the host simulators continue using `MIDASSYS`.

## Prerequisites

- Linux or WSL with CMake, a C++ compiler, Git, Python 3, curl, Node.js/npm,
  ZeroMQ/cppzmq, UUID development headers (`uuid-dev`), and Apptainer;
- an installed MIDAS tree containing `bin`, `include`, and `lib`;
- the PIONEER Gaudi Apptainer image.

If the image is not already present:

```sh
mkdir -p "$HOME/.local/share/pioneer/containers"
apptainer pull "$HOME/.local/share/pioneer/containers/pioneer-gaudi.sif" \
  docker://ghcr.io/pioneer-experiment/pioneer:latest-x86_64
```

## First setup

Clone the bundle itself; its setup command initializes only the explicitly
required submodules, not the nested full simulation:

```sh
git clone <DQM-bundle-repository-url>
cd DQM_bundle
cp .env.example .env
```

Edit `.env` with the two machine-specific absolute paths:

```sh
export MIDASSYS=/path/to/midas
export PIONEER_GAUDI_IMAGE=/path/to/pioneer-gaudi.sif
```

Then prepare and build everything:

```sh
./scripts/setup.sh
./scripts/build.sh
```

The first build downloads normal CMake/npm dependencies and builds the online
Gaudi module inside the container, so it takes longer than later incremental
builds. Use `./scripts/build.sh --clean` for a clean rebuild or
`./scripts/build.sh --skip-sidecar` when the sidecar is already current.

## Run the full demo

One command starts the isolated MIDAS experiment, all four detector
simulators, acquisition, publisher/Gaudi sidecar, gateway, and MIDAS webpage:

```sh
./scripts/run.sh
```

Open:

- DQM dashboard: <http://127.0.0.1:8080/DQM>
- MIDAS: <http://127.0.0.1:8080>
- gateway catalog: <http://127.0.0.1:8000/api/v1/catalog>

Press Ctrl-C once in the bundle terminal to stop the complete chain. Logs are
replaced on each launch under `.runtime/logs/`.

Useful local-demo overrides are discoverable through:

```sh
./scripts/run.sh --help
./scripts/run.sh --rate-hz 200 --payload-bytes 32768
```

The default disables the MIDAS hostlist for a local-only demonstration. Use
`--with-hostlist` on a configured DAQ network.

## Pinned components

All source dependencies are ordinary Git submodules under `components/`:

- `frontend` — React dashboard and MIDAS custom-page launcher;
- `gateway` — C++ HTTP/WebSocket DQM gateway;
- `publisher` — ZeroMQ publisher, Gaudi client, and detector simulators;
- `midas_receiver` — publisher MIDAS input dependency;
- `pioneer_main` — top-level PIONEER CMake structure only;
- `pioneer_shared` — Gaudi/shared types at the compatible online revision;
- `reco_testbeam` — online DQM Gaudi algorithms and products.

Submodule commits, rather than moving branches, define a reproducible bundle.
To update one component, check out and test the desired revision inside its
directory, then commit the changed gitlink in this repository.

## Individual processes

The bundle run script is the supported demonstration entry point. For
debugging, its four underlying commands remain the component-native ones
documented in each submodule: `run_midas_demo.py`, publisher `scripts/run.sh`,
gateway `scripts/run.sh`, and frontend `scripts/midas/launch.sh`.


### Full channel-view fixture

After building the current working trees, exercise all 512 SAMPIC and 64 HDSoC
channel identities with:

```sh
ZMQ_RATE_TEST_SAMPIC_FULL_OCCUPANCY=1 ZMQ_RATE_TEST_WFD5_SAMPLES=256 \
  ./scripts/run.sh --rate-hz 100 --payload-bytes 96256 --hdsoc-windows 8
```

Open the SAMPIC/HDSoC channel browser buttons in the dashboard toolbar. The
SAMPIC flag selects a flat synthetic 512-channel monitoring geometry; it is
not a calibrated detector geometry. Without the flag the existing geometry
fixture remains unchanged.

The DQM dashboard now includes a custom **Pipeline controls** tab. Use the tab
bar's **+ → Pipeline controls** menu to add it to any saved layout. It controls
publication cadence, automatic run resets, manual all/selected resets, and
supported source plot settings through the gateway and publisher. Every change
requires a confirmation explaining its effect on other clients and a freshly
entered password (default **pioneer**). Viewing or refreshing the tab is read-only.

The existing loopback operator panel remains available at
**http://127.0.0.1:8090/** and uses the same password/confirmation requirements.
Set `PIONEER_DQM_CONTROL_PASSWORD` in `.env` to override the default for both
publisher and gateway. Passwords are never saved in a dashboard layout.

With automatic reset enabled, STOP publishes the completed run's final snapshot
before clearing internal accumulators. That snapshot remains visible until the
next START or an explicit operator action; START publishes a new monitoring epoch.
Pause/resume and logger subruns do not reset counts. Turning automatic reset off
accumulates across run boundaries. Plot configuration persists for the publisher
session, including across runs; restarting reloads the job defaults.

Changing source bins/ranges discards only that plot's existing counts/history.
Available live settings include 1D ROOT histogram bin counts/ranges, ATAR 2D
bin counts/ranges and rolling-event limits, multiplicity limits, and baseline/noise
history windows. Geometry, sampling periods, calibration and algorithm selection
require a restart. These source settings differ from local tab zoom/pause/refresh
controls, which affect only the current viewer.

The control integration check launches its own isolated demo, exercises rejected
and confirmed writes, selected resets and source binning, and STOP/START plus
pause/resume. Stop any running demo first, then run:

```sh
source .env
python3 scripts/test_controls.py
```

It stops its own processes on exit. The test intentionally clears the demo's
monitoring counts and stores its launch log in `.runtime/`.

Grouped plot controls use one searchable detector/path tree for resets and
settings. Compatible selections share an editor; only edited fields are sent.
Mixed plot types can reset together but cannot share settings. Pulse-integral
bounds offer fixed limits or a fresh sample-based calibration with independent
lower/upper sigma widths (for example minus 2 sigma/plus 1 sigma). Other plots
retain their data. Batch controls support 4096 targets with a 1 MiB payload.
