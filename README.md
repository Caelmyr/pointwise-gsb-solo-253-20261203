# NearFieldProbe

NearFieldProbe reads a scanning microwave microscope's complex one-port receiver raster with its independent original masks, terminations, stage position, and measured relief. It estimates local capacitance and conductance, shows the effects of tip distance, and compares another independently recorded scan. The ten included fixtures are explicitly procedural images of inert teaching coupons.

## Run the local workbench

Run `docker compose up --build -d` and open http://127.0.0.1:20656/. The `nearfieldprobe-256-data` volume retains original uploads and saved findings. `NEARFIELDPROBE_HOST_PORT` and `NEARFIELDPROBE_VOLUME` select an alternate port and volume. A pinned local wheel cache can be supplied as `.wheelhouse` for offline builds. Builds with no local cache use the versions in `requirements.lock`.

To run without Docker, use Python 3.11, install `requirements.lock` in a virtual environment, and run `./start.sh`. The app requires the single local data directory specified by `NEARFIELDPROBE_DATA`.

## Scan workflow

1. Select a teaching fixture or import the native scanner ZIP. Original I/Q, phase, stage, and height are separate channels. Select a recorded frequency and lift.
2. Click an original pixel to read its physical X/Y, original I/Q, separately measured tip gap, and row time. Inspect its mask and download the original ZIP, raw native window, or recorded stage and terminal tables.
3. Choose a measurement. For comparison operations, select a genuinely independent input on the same physical datum. Measurement settings use original zero-based `[column,row]`, and regions use the half-open `[left,top,right,bottom]` convention. The frequency selector names measured GHz values.
4. Inspect the result's layers and unit-bearing receipt. Save the finding to download the numerical ZIP, report, supported transect, or complete evidence. Evidence exchange validates member hashes and independently recomputes the finding before restoring it.

| Core operation | User output |
| --- | --- |
| Original complex receiver | Native real, imaginary, magnitude, and phase with source row and support |
| One-port reference-plane correction | Three complex error terms and error of an actual withheld termination |
| Measured gap and height | Local actuator minus independently measured relief in micrometres |
| Probe approach calibration | Certified approach scale, decay and withheld physical gap |
| Local capacitance and conductance | Calibrated joint multi-lift estimates in fF and µS with residual and coverage |
| Separate relief from material | Gap-mediated uniform-coupon contribution and separately supported material excess |
| Frequency dispersion with a held observation | Independent actual-frequency comparison of passive constant C/G and Debye alternatives |
| Independent lift reproduction | Prediction of the separately measured sweep outside the fit and its residual |
| Physical electrical boundary | Supported plateau-to-plateau width in µm with a separate topographic derivative |
| Independent material return | Exact physical registration, changed or missing cells, and separately calibrated comparison |
| Two-face buried line reconciliation | True depth from each outside surface, a shared coating electrical retreat and the common complex buried-line admittance |
| Fixed-face buried line delivery check | Work-card conductance gate inside the permitted gap window from one non-flipping mounted face |
| End-fixture external load witness | Per-package de-embedded remote match/open reflection change at the guarded near port |

Auxiliary operations check transfer of the actual reference plane, low and high lifts, possible buried-load intervals, overlapping scan directions, material area, declared systematic offsets, native relief diagnostics, and reciprocal impedance. Each uses the same raw inputs or a separately recorded same-specimen return.

## Re-openable buried-line work orders

For a coated laminated sheet with buried lines observed from both faces, the workbench keeps a re-openable work order in the local library. The order binds content-addressed original scans by role, so any scan or end-fixture package can be replaced and its stage recomputed without losing the order:

1. **Reconciliation** binds the two opposite-face visits. Both physical fiducials are checked in each visit's own landmark support, and the flipped visit is mapped through the y-axis rule `x -> width-1-x`. All certified lift readings jointly estimate one common coating electrical retreat, one true depth per face (the two depths add to the measured thickness) and one complex buried-line admittance per line. Single-face apparent depths are retained as witnesses and may drift when one face barely couples to the line; the joint model remains authoritative.
2. **Fixed-fixture delivery** binds the two installed-face candidate scans. Because one shift mounts only one face and cannot flip, a line is signed only when a supported lift inside the permitted gap window shows background-corrected conductance at the work-card level. The order recommends one mounted face, signs the deliverable lines, and records the restricted line's original evidence, lift step and adoption basis when both lines cannot be guaranteed.
3. **End-fixture witness** binds the guarded near-port packages. Each package de-embeds its remote-match and remote-open sweeps with its own one-port standards; a line's external connection is accepted only when the median de-embedded reflection difference reaches the work-card limit and the certified open matches. Missing state windows are reported as missing evidence, never as a pass.
4. **Confirmation** signs a line only when both the fixed-face signal gate and the external load-change witness pass for the adopted face. Orders survive saving, reopening, capture swaps and library restarts; the usual evidence exchange, original standard checks and layered reports remain available for every analysis.

## Native data and limits

An observation ZIP uses `scan.json` with format `nearfieldprobe-scan/1` and little-endian numerical arrays under `native/`. The manifest states the grid pitch and datum, scanner origin, ordered frequency keys in GHz, sweep IDs, forward or reverse travel labels, probe identity and reference impedance, and distinct supported training and verification terminals. An uploaded ZIP declares its provenance as `scanner-export` or `procedural-inert`.

- `raw.npy` is complex I/Q in frequency, lift, row, column order. `support.npy` is the corresponding boolean receiver mask.
- `lift.npy` records absolute stage positions in µm per lift and site. `height.npy` and `height_support.npy` retain the independent relief and its true support. `scan_times.npy` records elapsed seconds per sweep and original row. `sweep_height.npy` holds nominal reference gaps for comparison.
- `standard_known.npy` and `standard_raw.npy` are complex certified Γ and observed terminal reads. `standard_support.npy` distinguishes actual supported repeats. The last dimension of the raw terminal array indexes the observed repeats.
- `coupling_known.npy` specifies known complex material admittance in siemens. `coupling_gap_um.npy` specifies its separately measured increasing gaps. `coupling_raw.npy` and `coupling_support.npy` retain the raw observations in frequency, material standard, gap order.
- `trace_coupon.npy` identifies a uniformly referenceable physical area. Optional `landmark.npy` and `landmark_support.npy` retain the separate registration witness.
- The ZIP limit is 32 MiB and the expanded input limit is 64 MiB. Native grids may contain up to 224×224 cells, with 16 frequencies and 12 lifts subject to the expanded limit. Verified evidence ZIPs are limited to 64 MiB. The fixed teaching fixtures use 64×46 sites, five frequencies, and six lifts.

The error model uses (m=d+t\Gamma/(1-s\Gamma)). Relative approach weights follow the declared empirical teaching kernel (a/(1+(g/l)^2)). Fitting the coupled response is conditional on the calibrated probe and the recorded gap bracket. The buried and dispersive fits describe model hypotheses. They preserve ambiguity, missing support, and out-of-range controls. For published calibration and topography context see [NIST scanning microwave calibration](https://www.nist.gov/publications/calibration-techniques-scanning-microwave-microscopy) and [NIST topographic contribution study](https://www.nist.gov/publications/disentangling-topographic-contributions-near-field-scanning-microwave-microscopy-images).
