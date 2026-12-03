"""Re-openable buried-line work orders binding every stage to original scans.

A work order follows one physical laminated sheet through the two-face
reconciliation, the fixed-fixture delivery decision and the guarded
end-fixture witness.  Captures are content-addressed library entries, so any
stage can be reopened with a replacement original scan and recomputed; every
stage record keeps the capture hashes it actually used.
"""

from . import buried, delivery, endfixture
from .native import InputError, object_value, string_value

WORK_CARD_DEFAULTS = {
    "frequency_ghz": 5.0,
    "physical_thickness_um": 1.12,
    "fiducial_tolerance": 0.05,
    "fiducials_face_a": [{"xy": [6, 4], "nominal_mark_level": 0.83},
                         {"xy": [58, 8], "nominal_mark_level": 0.58}],
    "zones_face_a": [[19, 16, 24, 22], [41, 24, 47, 29]],
    "screening_length_um": 0.60,
    "retreat_bounds_um": [0.04, 0.35],
    "depth_bounds_um": [0.08, 1.04],
    "maximum_fit_rms_uS": 2.0,
    "valid_gap_um": [0.10, 1.90],
    "minimum_contrast_uS": 12.0,
    "port_native_window": [13, 15, 19, 21],
    "minimum_reflection_difference": 0.10,
    "minimum_window_cells": 6,
    "certified_open_tolerance": 0.05,
}
STAGES = ("reconciliation", "delivery", "end_fixture", "confirmation")


def _settings(overrides):
    settings = dict(WORK_CARD_DEFAULTS)
    if overrides:
        object_value(overrides, "Work order settings")
        settings.update(overrides)
    return settings


def _bindings(document):
    return document["bindings"]


def _hash_list(library, capture_ids):
    return [library.capture(identity)[1].input_hash for identity in capture_ids if identity]


def create(library, payload):
    body = object_value(payload, "Work order request")
    label = string_value(body.get("label"), "Work order name", 95)
    specimen = string_value(body.get("specimen", "laminate-mount-bench"), "Specimen ID", 60)
    document = {"label": label, "specimen": specimen,
                "settings": _settings(body.get("settings")),
                "bindings": {"face_a": body.get("face_a_capture_id"),
                             "face_b": body.get("face_b_capture_id"),
                             "installed_a": body.get("installed_a_capture_id"),
                             "installed_b": body.get("installed_b_capture_id"),
                             "edge_packages": {}},
                "stages": {}, "history": []}
    identity = library.order_id(document)
    document["id"] = identity
    _, created = library.put_order(document)
    return identity, created, document


def _note(document, stage, message):
    document.setdefault("history", []).append({"stage": stage, "message": message})


def _require_binding(document, key):
    identity = _bindings(document).get(key)
    if not identity:
        raise InputError(f"This work order has no original scan bound for {key}.")
    return identity


def run_reconciliation(library, identity):
    document = library.get_order(identity)
    cap_a = library.capture(_require_binding(document, "face_a"))[1]
    cap_b = library.capture(_require_binding(document, "face_b"))[1]
    lines, summary = buried.reconcile(cap_a, cap_b, document["settings"])
    document["stages"]["reconciliation"] = {
        "capture_ids": [_bindings(document)["face_a"], _bindings(document)["face_b"]],
        "input_sha256": _hash_list(library, [_bindings(document)["face_a"], _bindings(document)["face_b"]]),
        "report": summary}
    _note(document, "reconciliation", "Recomputed true depths, shared coating retreat and common line admittance.")
    saved, _ = library.put_order(document)
    return document


def run_delivery(library, identity, adopted_face=None):
    document = library.get_order(identity)
    settings = delivery.delivery_settings(document["settings"])
    cap_a = library.capture(_require_binding(document, "installed_a"))[1]
    cap_b = library.capture(_require_binding(document, "installed_b"))[1]
    lines, reconciliation = buried.reconcile(cap_a, cap_b, settings)
    face_a = delivery.evaluate_face(cap_a, "A", lines, settings)
    face_b = delivery.evaluate_face(cap_b, "B", lines, settings)
    report = delivery.delivery_report(face_a, face_b, adopted_face)
    document["settings"]["adopted_mounted_face"] = report["adopted_mounted_face"]
    document["stages"]["delivery"] = {
        "capture_ids": [_bindings(document)["installed_a"], _bindings(document)["installed_b"]],
        "input_sha256": _hash_list(library, [_bindings(document)["installed_a"],
                                             _bindings(document)["installed_b"]]),
        "report": report, "reconciliation_summary": reconciliation}
    _note(document, "delivery", "Rechecked orientation and actual fixed-face signal levels for every line.")
    library.put_order(document)
    return document


def run_end_fixture(library, identity):
    document = library.get_order(identity)
    packages = _bindings(document).get("edge_packages", {})
    if not packages:
        raise InputError("Bind at least one end-fixture original package before running the external witness.")
    settings = document["settings"]
    face_reports = {}
    for face, capture_ids in sorted(packages.items()):
        if face not in ("A", "B"):
            raise InputError("End-fixture packages must be grouped under mounted face A or B.")
        verdicts = [endfixture.evaluate_package(library.capture(cid)[1], settings).public()
                    for cid in capture_ids if cid]
        passing = next((row["package"] for row in verdicts if row["external_load_witness_passes"]), None)
        face_reports[face] = {"packages": verdicts, "external_witness_passes": passing is not None,
                              "passing_package": passing}
    document["stages"]["end_fixture"] = {
        "capture_ids": {face: ids for face, ids in packages.items()},
        "input_sha256": {face: _hash_list(library, ids) for face, ids in packages.items()},
        "report": face_reports}
    _note(document, "end_fixture", "Per-package local de-embedding of remote match and open states.")
    library.put_order(document)
    return document


def confirm(library, identity):
    document = library.get_order(identity)
    stages = document["stages"]
    missing = [name for name in ("reconciliation", "delivery", "end_fixture") if name not in stages]
    problems = [f"Run the {name} stage before confirmation." for name in missing]
    delivery_stage = stages.get("delivery", {}).get("report", {})
    adopted = delivery_stage.get("adopted_mounted_face")
    signed = delivery_stage.get("adopted_signed_line_indices", [])
    edge_report = stages.get("end_fixture", {}).get("report", {}).get(adopted, {})
    external_ok = bool(edge_report.get("external_witness_passes"))
    if adopted and not external_ok:
        problems.append(f"No end-fixture package on mounted face {adopted} shows the remote load change.")
    for record in delivery_stage.get("restricted_line_records", []):
        problems.append(f"Face {record['face']} line {record['line_index']} stays restricted: {record['reason']}")
    confirmation = {"adopted_mounted_face": adopted, "signed_line_indices": signed,
                    "signal_and_external_witness_both_pass": bool(adopted and external_ok and signed),
                    "open_items": problems}
    document["stages"]["confirmation"] = confirmation
    _note(document, "confirmation",
          "Confirmed" if confirmation["signal_and_external_witness_both_pass"] else "Recorded as not fully confirmable")
    library.put_order(document)
    return document


def update_binding(library, identity, payload):
    body = object_value(payload, "Binding update")
    document = library.get_order(identity)
    stage = string_value(body.get("stage"), "Work order stage", 24)
    if stage not in STAGES:
        raise InputError("Choose reconciliation, delivery, end_fixture or confirmation.")
    binding = string_value(body.get("binding"), "Binding name", 24)
    allowed = {"reconciliation": ("face_a", "face_b"),
               "delivery": ("installed_a", "installed_b"),
               "end_fixture": ("edge_packages",)}
    if binding not in allowed.get(stage, ()):
        raise InputError(f"Stage {stage} cannot rebind {binding}.")
    capture_id = body.get("capture_id")
    face = body.get("face")
    if binding == "edge_packages":
        if face not in ("A", "B"):
            raise InputError("End-fixture packages need a mounted face A or B.")
        group = document["bindings"].setdefault("edge_packages", {})
        entries = group.setdefault(face, [])
        if capture_id:
            library.capture(capture_id)
            if capture_id not in entries:
                entries.append(capture_id)
        elif body.get("remove"):
            entries[:] = [cid for cid in entries if cid != body.get("remove")]
    else:
        if capture_id:
            library.capture(capture_id)
        document["bindings"][binding] = capture_id or None
    document["stages"].pop(stage, None)
    if stage == "confirmation":
        document["stages"].pop("confirmation", None)
    _note(document, stage, f"Binding {binding} replaced; stage marked for recomputation.")
    library.put_order(document)
    return document
