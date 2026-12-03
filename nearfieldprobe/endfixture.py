"""Guarded end-fixture external-load witness for a signed buried line.

The same near-port window observes two physical challenge sweeps at one fixed
measurement position: remote match then the work-card remote open.  Each
return package carries its own one-port standards, so each state is
de-embedded with that package's local reference plane before the near-port
reflection difference is evaluated.
"""

from dataclasses import dataclass

import numpy as np

from . import calibration
from .native import InputError, float_value, int_value

CERTIFIED_OPEN = (0.91, 0.02)


@dataclass(frozen=True)
class StateWindow:
    state: str
    sweep: str
    supported_cells: int
    distinct_unclipped_cells: int
    median_reflection: object

    def public(self):
        return {"state": self.state, "sweep": self.sweep,
                "supported_window_cells": self.supported_cells,
                "distinct_unclipped_cells": self.distinct_unclipped_cells,
                "median_deembedded_reflection": ([self.median_reflection.real, self.median_reflection.imag]
                                                 if self.median_reflection is not None else None)}


@dataclass(frozen=True)
class PackageVerdict:
    package: str
    states: tuple
    difference_abs: float
    calibration_witnessed: bool
    certified_open_matches: bool
    passes: bool
    missing: tuple

    def public(self):
        return {"package": self.package, "states": [state.public() for state in self.states],
                "median_absolute_deembedded_reflection_difference": self.difference_abs,
                "local_port_calibration_witnessed": self.calibration_witnessed,
                "certified_remote_open_within_tolerance": self.certified_open_matches,
                "external_load_witness_passes": self.passes, "missing_window_evidence": list(self.missing)}


def _window(settings):
    raw = settings.get("port_native_window", [13, 15, 19, 21])
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise InputError("The near-port window is [left,top,right,bottom].")
    left = int_value(raw[0], "Port window left", 0, 223)
    top = int_value(raw[1], "Port window top", 0, 223)
    right = int_value(raw[2], "Port window right", left + 1, 224)
    bottom = int_value(raw[3], "Port window bottom", top + 1, 224)
    return slice(top, bottom), slice(left, right)


def _state_read(capture, model, frequency, sweep_index, window_rows, window_cols, state):
    raw = capture.array("raw")[frequency, sweep_index]
    support = capture.array("support")[frequency, sweep_index]
    corrected, usable = model.correct(raw)
    kept = support & usable
    kept_window = kept[window_rows, window_cols]
    values = corrected[window_rows, window_cols][kept_window]
    distinct = len(np.unique(np.round(values, 9))) if kept_window.any() else 0
    finite = values[np.isfinite(values)]
    median = complex(np.median(finite)) if finite.size else None
    return StateWindow(state, capture.sweeps[sweep_index], int(kept_window.sum()), distinct, median)


def evaluate_package(capture, settings):
    frequency = capture.frequency(settings.get("frequency_ghz", 5.0))
    rows, cols = _window(settings)
    minimum_cells = int_value(settings.get("minimum_window_cells", 6),
                              "Distinct supported window cells", 1, 4096)
    minimum_difference = float_value(settings.get("minimum_reflection_difference", 0.10),
                                     "Minimum de-embedded reflection difference", 1e-6, 10.0)
    open_tolerance = float_value(settings.get("certified_open_tolerance", 0.05),
                                 "Certified remote-open tolerance", 1e-4, 2.0)
    try:
        sweep_match = capture.sweep("remote-match")
        sweep_open = capture.sweep("remote-open")
    except InputError as exc:
        raise InputError("The end-fixture package needs remote-match and remote-open challenge sweeps.") from exc
    model = calibration.fit(capture, frequency, settings)
    try:
        calibration.require_witness(capture, model, settings)
        witnessed = True
    except InputError:
        witnessed = False
    known = capture.array("standard_known")[frequency]
    open_index = capture.standards.names.index("offset-open") if "offset-open" in capture.standards.names else -1
    certified_open_matches = (open_index >= 0 and abs(complex(known[open_index]) - complex(*CERTIFIED_OPEN)) <= open_tolerance)
    state_match = _state_read(capture, model, frequency, sweep_match, rows, cols, "remote-match")
    state_open = _state_read(capture, model, frequency, sweep_open, rows, cols, "remote-open")
    missing = []
    for state in (state_match, state_open):
        if state.supported_cells < minimum_cells:
            missing.append(f"{state.state}: fewer than {minimum_cells} supported cells in the near-port window")
        elif state.distinct_unclipped_cells < minimum_cells:
            missing.append(f"{state.state}: clipped or repeated window pixels")
    finite_pair = (state_open.median_reflection is not None
                   and state_match.median_reflection is not None)
    difference = abs(state_open.median_reflection - state_match.median_reflection) if finite_pair else None
    if difference is not None and difference < minimum_difference:
        missing.append(f"de-embedded open-minus-match difference {difference:.4f} is below {minimum_difference:.2f}")
    if not witnessed:
        missing.append("the package's own one-port standards fail the local reference-plane witness")
    if not certified_open_matches:
        missing.append("the local certified open standard does not match the work-card 0.91+0.02i certificate")
    passes = not missing and difference is not None and difference >= minimum_difference
    return PackageVerdict(capture.title, (state_match, state_open),
                          float(difference) if difference is not None else None,
                          witnessed, certified_open_matches, passes, tuple(missing))


def face_verdict(face, packages, settings):
    verdicts = [evaluate_package(capture, settings) for capture in packages]
    passing = next((verdict for verdict in verdicts if verdict.passes), None)
    return {"mounted_face": face,
            "packages": [verdict.public() for verdict in verdicts],
            "external_witness_passes": passing is not None,
            "passing_package": passing.package if passing else None,
            "interpretation": "A same-body depth or one near-port reflection alone cannot guarantee an external "
                              "connection. The remote load change must be visible after per-package de-embedding."}
