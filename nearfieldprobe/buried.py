"""Two-face buried-line reconciliation for a coated laminated teaching sheet.

The same physical buried line is observed from both coated outside surfaces.
A common electrical retreat ``e`` of the two identical coatings and the true
line admittance are shared across the faces; the true depths add to the
measured outside-to-outside thickness.  Single-face apparent depths are kept
as witnesses only: the joint work-card model is the authoritative estimate.
"""

from dataclasses import dataclass

import numpy as np

from . import materials
from .native import InputError, float_value, int_value

SCREENING_UM = 0.60


def _bounds(settings, key, default, low, high):
    raw = settings.get(key, default)
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise InputError(f"{key} needs a [minimum, maximum] interval.")
    lo = float_value(raw[0], f"{key} minimum", low, high)
    hi = float_value(raw[1], f"{key} maximum", lo, high)
    return lo, hi


@dataclass(frozen=True)
class FiducialVerdict:
    orientation: str
    passes: bool
    marks: tuple

    def public(self):
        return {"declared_face": self.orientation, "both_fiducials_witnessed": bool(self.passes),
                "fiducial_checks": list(self.marks)}


def verify_orientation(capture, face, settings):
    """Locate both work-card fiducials on this visit using its own landmark support."""
    if face not in ("A", "B"):
        raise InputError("Choose face A or face B for the laminated sheet.")
    width = capture.grid.width
    declared = settings.get("fiducials_face_a")
    tolerance = float_value(settings.get("fiducial_tolerance", 0.05),
                            "Fiducial level tolerance", 1e-4, 1.0)
    if not isinstance(declared, list) or len(declared) != 2:
        raise InputError("The work order needs the two face-A fiducial marks.")
    landmark = capture.array("landmark")
    support = capture.array("landmark_support")
    if landmark is None or support is None:
        raise InputError("This scan carries no separate fiducial landmark window.")
    checks = []
    for item in declared:
        x_a, y_a = int_value(item["xy"][0], "Fiducial column", 0, width - 1), \
                   int_value(item["xy"][1], "Fiducial row", 0, capture.grid.height - 1)
        nominal = float_value(item.get("nominal_mark_level", 0.0), "Nominal mark level", -10.0, 10.0)
        x, y = (x_a, y_a) if face == "A" else (width - 1 - x_a, y_a)
        observed = float(landmark[y, x])
        supported = bool(support[y, x])
        within = abs(observed - nominal) <= tolerance
        checks.append({"face_a_xy": [x_a, y_a], f"face_{face.lower()}_xy": [x, y],
                       "nominal_level": float(nominal), "observed_level": observed,
                       "landmark_supported": supported, "within_tolerance": bool(supported and within)})
    passes = all(row["within_tolerance"] for row in checks)
    return FiducialVerdict(face, passes, tuple(checks))


def _flip_zone(zone, width):
    left, top, right, bottom = zone
    return [width - right, top, width - left, bottom]


def _zone_cells(zone):
    left, top, right, bottom = zone
    return [(x, y) for y in range(top, bottom) for x in range(left, right)]


@dataclass(frozen=True)
class FaceReadings:
    face: str
    stack: object
    gaps: np.ndarray
    observed_us: np.ndarray
    sigma_us: np.ndarray
    cells: tuple


def _collect_face(capture, face, zone, settings):
    stack = materials.open_stack(capture, settings,
                                 frequency=settings.get("frequency_ghz", 5.0))
    gaps, observed, sigma, cells = [], [], [], []
    for x, y in _zone_cells(zone):
        for sweep in range(capture.count):
            if not stack.valid[sweep, y, x]:
                continue
            gaps.append(float(stack.gap_um[sweep, y, x]))
            observed.append(complex((stack.converted[sweep, y, x] - stack.tip.stray_si) * 1e6))
            sigma.append(float(stack.uncertainty[sweep, y, x] * 1e6))
            cells.append((int(sweep), int(x), int(y)))
    if not gaps:
        raise InputError(f"Face {face} has no supported original lift reading in the line window.")
    return FaceReadings(face, stack, np.array(gaps), np.array(observed),
                        np.maximum(np.array(sigma), 1e-6), tuple(cells))


def _buried_factor(tip, gap, retreat, depth, screening):
    return tip.factor(gap + retreat + depth) * np.exp(-depth / screening)


def _line_design(face_a, face_b, retreat, depth_a, depth_b, screening):
    rows_a = np.column_stack((face_a.stack.tip.factor(face_a.gaps + retreat),
                              _buried_factor(face_a.stack.tip, face_a.gaps, retreat, depth_a, screening)))
    rows_b = np.column_stack((face_b.stack.tip.factor(face_b.gaps + retreat),
                              _buried_factor(face_b.stack.tip, face_b.gaps, retreat, depth_b, screening)))
    # Parameters: surface admittance A, surface admittance B, common buried line admittance.
    design = np.zeros((len(face_a.gaps) + len(face_b.gaps), 3), complex)
    design[:len(face_a.gaps), 0] = rows_a[:, 0]
    design[:len(face_a.gaps), 2] = rows_a[:, 1]
    design[len(face_a.gaps):, 1] = rows_b[:, 0]
    design[len(face_a.gaps):, 2] = rows_b[:, 1]
    return design


def _weighted_fit(design, faces, sigmas):
    weights = 1.0 / sigmas
    beta, *_ = np.linalg.lstsq(design * weights[:, None], faces * weights, rcond=None)
    residual = (design @ beta - faces) * weights
    return beta, float(np.sqrt(np.mean(np.abs(residual) ** 2)))


@dataclass(frozen=True)
class LineResult:
    index: int
    zone_face_a: list
    zone_face_b: list
    depth_a_um: float
    depth_b_um: float
    apparent_a_um: float
    apparent_b_um: float
    retreat_um: float
    buried_si: complex
    surface_a_si: complex
    surface_b_si: complex
    rms_us: float
    independent_apparent: dict
    reading_counts: dict
    lift_rows: tuple
    within_rms_gate: bool
    passive_real: bool

    def public(self):
        return {"line_index": self.index, "zone_face_a": self.zone_face_a,
                "zone_face_b": self.zone_face_b,
                "true_depth_from_face_a_um": float(self.depth_a_um),
                "true_depth_from_face_b_um": float(self.depth_b_um),
                "depth_sum_um": round(float(self.depth_a_um + self.depth_b_um), 6),
                "common_coating_electrical_retreat_um": float(self.retreat_um),
                "apparent_depth_face_a_um": float(self.apparent_a_um),
                "apparent_depth_face_b_um": float(self.apparent_b_um),
                "buried_admittance_uS": [float(self.buried_si.real), float(self.buried_si.imag)],
                "surface_admittance_face_a_uS": [float(self.surface_a_si.real), float(self.surface_a_si.imag)],
                "surface_admittance_face_b_uS": [float(self.surface_b_si.real), float(self.surface_b_si.imag)],
                "joint_fit_rms_uS": float(self.rms_us), "within_work_card_rms_gate": bool(self.within_rms_gate),
                "passive_buried_conductance": bool(self.passive_real),
                "independent_single_face_apparent_fits": self.independent_apparent,
                "certified_lift_reading_counts": self.reading_counts,
                "certified_lift_rows": list(self.lift_rows)}


def _apparent_single_face(face, screening):
    """Single-face apparent depth; deliberately free to drift as a witness."""
    best = None
    for apparent in np.linspace(0.08, 1.04, 49):
        design = np.column_stack((face.stack.tip.factor(face.gaps),
                                  _buried_factor(face.stack.tip, face.gaps, 0.0, apparent, screening)))
        beta, rms = _weighted_fit(design, face.observed_us, face.sigma_us)
        if best is None or rms < best[0]:
            best = (rms, apparent, beta[1])
    rms, apparent, buried = best
    return {"apparent_depth_um": float(apparent), "fit_rms_uS": float(rms),
            "single_face_buried_admittance_uS": [float(buried.real), float(buried.imag)]}


def _lift_table(face_a, face_b, beta, retreat, depth_a, depth_b, screening):
    rows = []
    for face, depth in (("A", depth_a), ("B", depth_b)):
        reading = face_a if face == "A" else face_b
        for sweep in sorted({cell[0] for cell in reading.cells}):
            chosen = [i for i, cell in enumerate(reading.cells) if cell[0] == sweep]
            gaps = reading.gaps[chosen]
            observed = reading.observed_us[chosen]
            surface = beta[0] if face == "A" else beta[1]
            predicted = (reading.stack.tip.factor(gaps + retreat) * surface
                         + _buried_factor(reading.stack.tip, gaps, retreat, depth, screening) * beta[2])
            rows.append({"face": face, "sweep": reading.stack.capture.sweeps[sweep],
                         "supported_cells": len(chosen),
                         "median_physical_gap_um": float(np.median(gaps)),
                         "median_observed_load_uS": [float(np.median(observed.real)),
                                                     float(np.median(observed.imag))],
                         "median_model_load_uS": [float(np.median(predicted.real)),
                                                  float(np.median(predicted.imag))],
                         "residual_abs_uS": float(np.median(np.abs(observed - predicted)))})
    return tuple(rows)


def fit_lines(capture_a, capture_b, settings, zones):
    screening = float_value(settings.get("screening_length_um", SCREENING_UM),
                            "Declared evanescent screening length", 0.015, 20.0)
    thickness = float_value(settings.get("physical_thickness_um"),
                            "Measured outside-to-outside thickness", 0.01, 100.0)
    retreat_lo, retreat_hi = _bounds(settings, "retreat_bounds_um", [0.04, 0.35], 0.001, 5.0)
    depth_lo, depth_hi = _bounds(settings, "depth_bounds_um", [0.08, 1.04], 0.001, thickness)
    rms_gate = float_value(settings.get("maximum_fit_rms_uS", 2.0), "Maximum joint fit RMS in µS", 0.01, 1e5)
    retreat_trials = int_value(settings.get("retreat_trials", 32), "Retreat trial count", 4, 120)
    depth_trials = int_value(settings.get("depth_trials", 49), "Depth trial count", 4, 160)
    width = capture_a.grid.width
    if capture_b.grid.width != width or capture_b.grid.height != capture_a.grid.height:
        raise InputError("The two faces must share the same native scanner grid.")
    if capture_a.specimen != capture_b.specimen:
        raise InputError("The two visits must observe the same physical laminated sheet.")
    retreats = np.linspace(retreat_lo, retreat_hi, retreat_trials)
    depths = np.linspace(depth_lo, min(depth_hi, thickness - depth_lo), depth_trials)
    lines = []
    for index, zone_a in enumerate(zones):
        if not isinstance(zone_a, list) or len(zone_a) != 4:
            raise InputError("Each buried line needs an [left,top,right,bottom] face-A zone.")
        zone_b = _flip_zone(zone_a, width)
        face_a = _collect_face(capture_a, "A", zone_a, settings)
        face_b = _collect_face(capture_b, "B", zone_b, settings)
        design_gaps = np.concatenate((face_a.gaps, face_b.gaps))
        design_obs = np.concatenate((face_a.observed_us, face_b.observed_us))
        design_sig = np.concatenate((face_a.sigma_us, face_b.sigma_us))
        best = None
        for retreat in retreats:
            for depth_a in depths:
                depth_b = thickness - depth_a
                if not depth_lo <= depth_b <= depth_hi:
                    continue
                design = _line_design(face_a, face_b, retreat, depth_a, depth_b, screening)
                beta, rms = _weighted_fit(design, design_obs, design_sig)
                if best is None or rms < best[0]:
                    best = (rms, float(retreat), float(depth_a), float(depth_b), beta)
        if best is None:
            raise InputError("The depth bounds and measured thickness leave no feasible two-face depth pair.")
        rms, retreat, depth_a, depth_b, beta = best
        independent = {"face_a": _apparent_single_face(face_a, screening),
                       "face_b": _apparent_single_face(face_b, screening)}
        counts = {"face_a": len(face_a.gaps), "face_b": len(face_b.gaps)}
        lift_rows = _lift_table(face_a, face_b, beta, retreat, depth_a, depth_b, screening)
        lines.append(LineResult(
            index, list(zone_a), zone_b, depth_a, depth_b, depth_a + retreat, depth_b + retreat,
            retreat, complex(beta[2]), complex(beta[0]), complex(beta[1]), rms,
            independent, counts, lift_rows, rms <= rms_gate, beta[2].real >= -2.0 * float(np.median(design_sig))))
    return tuple(lines), screening, thickness


def reconcile(capture_a, capture_b, settings):
    """Full two-face work-card reconciliation including orientation witnesses."""
    zones = settings.get("zones_face_a")
    if not isinstance(zones, list) or not zones:
        raise InputError("The work order needs the face-A zones of the buried lines.")
    fiducial_a = verify_orientation(capture_a, "A", settings)
    fiducial_b = verify_orientation(capture_b, "B", settings)
    missing = []
    if not fiducial_a.passes:
        missing.append("face-A visit is missing a supported, in-tolerance orientation fiducial")
    if not fiducial_b.passes:
        missing.append("face-B (flipped) visit is missing a supported, in-tolerance orientation fiducial")
    lines, screening, thickness = fit_lines(capture_a, capture_b, settings, zones)
    for line in lines:
        if line.reading_counts["face_a"] < 4 or line.reading_counts["face_b"] < 4:
            missing.append(f"line {line.index + 1} needs at least four certified lift readings on each face")
        if not line.within_rms_gate:
            missing.append(f"line {line.index + 1} joint fit RMS exceeds the work-card gate")
        if not line.passive_real:
            missing.append(f"line {line.index + 1} buried conductance is not physically passive")
    summary = {"frequency_ghz": capture_a.frequencies[capture_a.frequency(settings.get("frequency_ghz", 5.0))],
               "physical_thickness_um": thickness, "screening_length_um": screening,
               "fiducial_face_a": fiducial_a.public(), "fiducial_face_b": fiducial_b.public(),
               "flip_rule": "Face B is the same fixture flipped through the y axis: x -> width-1-x, y unchanged.",
               "lines": [line.public() for line in lines],
               "shared_model_note": "Coating retreat and the complex buried admittance are common to both faces; "
                                    "true depths add to the measured thickness. Single-face apparent depths are "
                                    "displayed as witnesses and can drift when one face barely couples to the line.",
               "missing_or_blocking": missing}
    return lines, summary
