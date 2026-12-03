"""Fixed-fixture delivery check for the buried teaching lines.

One shift mounts one face toward the probe and cannot flip during the scan.
A line is signed only when an actually supported lift inside the permitted
gap window shows background-corrected buried conductance at the work-card
level.  The shared reconciliation supplies the physical depths and the
common coating retreat used to predict the attainable near-lift contrast.
"""

from dataclasses import dataclass

import numpy as np

from . import buried, materials
from .native import InputError, float_value


@dataclass(frozen=True)
class LiftSignal:
    sweep: str
    supported_cells: int
    median_gap_um: float
    gap_allowed: bool
    measured_contrast_us: float
    predicted_buried_conductance_us: float
    passes: bool

    def public(self):
        return {"sweep": self.sweep, "supported_cells": self.supported_cells,
                "median_physical_gap_um": self.median_gap_um, "gap_inside_permitted_window": self.gap_allowed,
                "background_corrected_conductance_uS": self.measured_contrast_us,
                "predicted_buried_conductance_uS": self.predicted_buried_conductance_us,
                "meets_work_card_contrast": self.passes}


@dataclass(frozen=True)
class FaceSigning:
    face: str
    capture_id_note: str
    fiducial: object
    line_signals: tuple
    signed_lines: tuple
    blocked_lines: tuple

    def public(self):
        return {"mounted_face": self.face, "fiducial_recheck": self.fiducial.public(),
                "line_signal_ladders": [
                    {"line_index": index + 1, "signed": index in self.signed_lines,
                     "lift_rows": [row.public() for row in rows]}
                    for index, rows in enumerate(self.line_signals)],
                "signed_line_indices": [index + 1 for index in self.signed_lines],
                "blocked_line_indices": [index + 1 for index in self.blocked_lines]}


def _line_ladder(capture, face, zone, stack, depth, retreat, buried_conductance_us, settings):
    gap_lo, gap_hi = settings["valid_gap_um"]
    threshold = float_value(settings.get("minimum_contrast_uS", 12.0),
                            "Minimum background-corrected conductive contrast", 0.01, 1e6)
    screening = float_value(settings.get("screening_length_um", buried.SCREENING_UM),
                            "Declared evanescent screening length", 0.015, 20.0)
    left, top, right, bottom = zone
    line_mask = np.zeros(capture.shape, bool)
    line_mask[top:bottom, left:right] = True
    background = np.zeros(capture.shape, bool)
    for other in settings["zones_face_a"]:
        zone_b = buried._flip_zone(other, capture.grid.width)
        target = other if face == "A" else zone_b
        background[target[1]:target[3], target[0]:target[2]] = True
    background = ~background
    conductance = (stack.converted.real - stack.tip.stray_si.real) * 1e6
    rows = []
    for sweep in range(capture.count):
        kept = stack.valid[sweep] & line_mask
        if not kept.any():
            rows.append(LiftSignal(capture.sweeps[sweep], 0, None, False, None, None, False))
            continue
        reference = stack.valid[sweep] & background
        gap = float(np.median(stack.gap_um[sweep][kept]))
        contrast = float(np.median(conductance[sweep][kept]) - np.median(conductance[sweep][reference]))
        factor = stack.tip.factor(gap + retreat + depth) * np.exp(-depth / screening)
        predicted = float(factor * buried_conductance_us)
        allowed = gap_lo <= gap <= gap_hi
        rows.append(LiftSignal(capture.sweeps[sweep], int(kept.sum()), gap, allowed,
                               contrast, predicted, bool(allowed and contrast >= threshold)))
    return tuple(rows)


def evaluate_face(capture, face, lines, settings):
    """Evaluate every line from one fixed mounted face using its own original scan."""
    fiducial = buried.verify_orientation(capture, face, settings)
    stack = materials.open_stack(capture, settings, frequency=settings.get("frequency_ghz", 5.0))
    signals, signed, blocked = [], [], []
    for line in lines:
        zone = line.zone_face_a if face == "A" else line.zone_face_b
        depth = line.depth_a_um if face == "A" else line.depth_b_um
        ladder = _line_ladder(capture, face, zone, stack, depth, line.retreat_um,
                              line.buried_si.real * 1e6, settings)
        signals.append(ladder)
        if any(row.passes for row in ladder):
            signed.append(line.index)
        else:
            blocked.append(line.index)
    return FaceSigning(face, capture.input_hash[:12], fiducial, tuple(signals), tuple(signed), tuple(blocked))


def delivery_settings(settings):
    raw = settings.get("valid_gap_um", [0.10, 1.90])
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise InputError("valid_gap_um needs a [minimum, maximum] interval.")
    lo = float_value(raw[0], "Permitted gap minimum", 0.0, 100.0)
    hi = float_value(raw[1], "Permitted gap maximum", lo, 100.0)
    return {**settings, "valid_gap_um": (lo, hi)}


def choose_mount(face_a, face_b):
    """Recommend the single mount that delivers the most, then strongest, lines."""
    def score(face):
        margins = []
        for rows in face.line_signals:
            passing = [row.measured_contrast_us for row in rows if row.passes]
            margins.append(max(passing) if passing else -np.inf)
        return sum(np.isfinite(margins)), margins
    score_a, score_b = score(face_a), score(face_b)
    if score_a[0] != score_b[0]:
        return "A" if score_a[0] > score_b[0] else "B"
    compare_a = sorted((m for m in score_a[1] if np.isfinite(m)), reverse=True)
    compare_b = sorted((m for m in score_b[1] if np.isfinite(m)), reverse=True)
    return "A" if compare_a >= compare_b else "B"


def delivery_report(face_a, face_b, adopted_face):
    recommended = choose_mount(face_a, face_b)
    if adopted_face is not None and adopted_face not in ("A", "B"):
        raise InputError("The adopted mounting face must be A or B.")
    adopted = adopted_face if adopted_face in ("A", "B") else recommended
    chosen = face_a if adopted == "A" else face_b
    limited = []
    for face in (face_a, face_b):
        for index in face.blocked_lines:
            rows = face.line_signals[index]
            best_gap = min((row for row in rows if row.median_gap_um is not None),
                           key=lambda row: row.median_gap_um, default=None)
            limited.append({"face": face.face, "line_index": index + 1,
                            "reason": "No supported lift inside the permitted gap window reaches the "
                                      "work-card background-corrected conductance level.",
                            "nearest_lift": best_gap.public() if best_gap else None,
                            "retained_evidence": "All certified lift rows, gaps and original contrasts stay "
                                                 "in the work order; the line is not signed on this face."})
    return {"recommended_mounted_face": recommended, "adopted_mounted_face": adopted,
            "face_a": face_a.public(), "face_b": face_b.public(),
            "adopted_signed_line_indices": [index + 1 for index in chosen.signed_lines],
            "restricted_line_records": limited,
            "adoption_basis": "One fixed face per shift. The adopted face keeps every signed line; restricted "
                              "lines retain their original evidence, lift step and adoption basis in this order."}
