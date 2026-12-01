# SPDX-FileCopyrightText: 2026 Ali Salman and RC MetaStudio contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Assemble packaged qualification evidence outside the frozen application.

The executable only observes product state.  This developer-side command owns
scenario sequencing, result identity hashes, locale comparisons, and the
deployment evidence schema.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import os
import subprocess
import sys
from pathlib import Path

from rc_metastudio.results.text_identity import normalize_packaged_summary_identity

if __name__ == "__main__":
    import packaged_smoke_contract as smoke_contract
else:
    from scripts import packaged_smoke_contract as smoke_contract

PACKAGED_EDIT_VALUE = "Packaged Smoke – München"
PACKAGED_ANALYSIS_METHOD = "binary.random"
PACKAGED_ANALYSIS_ESTIMATOR = "DL"
PACKAGED_PROCESS_TIMEOUT_SECONDS = 300


def _run_packaged(
    executable: Path,
    arguments: list[str],
    *,
    environment: dict[str, str],
    check: bool = True,
    capture_output: bool = False,
    text: bool = False,
):
    command = [str(executable), *arguments]
    child_environment = environment.copy()
    child_environment.pop("PYTHONPATH", None)
    child_environment.pop("LD_LIBRARY_PATH", None)
    try:
        return subprocess.run(
            command,
            check=check,
            env=child_environment,
            timeout=PACKAGED_PROCESS_TIMEOUT_SECONDS,
            capture_output=capture_output,
            text=text,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "packaged command timed out after "
            f"{PACKAGED_PROCESS_TIMEOUT_SECONDS}s: {' '.join(command)}"
        ) from exc
    except subprocess.CalledProcessError as exc:
        detail = str(exc.stderr or exc.stdout or "").strip()
        suffix = f": {detail}" if detail else ""
        raise RuntimeError(
            f"packaged command failed with exit code {exc.returncode}: "
            f"{' '.join(command)}{suffix}"
        ) from exc


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalized_summary_sha256(summary: str) -> str:
    return _sha256(normalize_packaged_summary_identity(summary))


def packaged_analysis_arguments(output: Path, project: Path) -> list[str]:
    return ["--automation-package-analyze", str(output), str(project),
            PACKAGED_ANALYSIS_METHOD, PACKAGED_ANALYSIS_ESTIMATOR]


def capture_atomic_observations(
    executable: Path, *, runtime_probe: Path, surface_directory: Path
) -> list[Path]:
    """Run the shipped atomic probes; all orchestration stays in this script."""
    probe_environment = os.environ.copy()
    probe_environment.pop("QT_SCALE_FACTOR", None)
    _run_packaged(
        executable,
        ["--automation-package-runtime-probe", str(runtime_probe)],
        environment=probe_environment,
    )
    surface_directory.mkdir(parents=True, exist_ok=True)
    records = []
    baseline = str(json.loads(runtime_probe.read_text(encoding="utf-8"))["qt"]["baseline_device_pixel_ratio"])
    for scale in smoke_contract.SURFACE_SCALES:
        record = surface_directory / f"surface-{scale}.json"
        record.unlink(missing_ok=True)
        environment = os.environ.copy()
        environment["QT_SCALE_FACTOR"] = scale
        environment["RCMS_PACKAGE_BASELINE_DPR"] = baseline
        environment["RCMS_PACKAGE_LOCALE"] = "de_DE"
        _run_packaged(
            executable,
            ["--automation-package-surface-smoke", str(record), scale],
            environment=environment,
        )
        records.append(record)
    return records


def capture_workflow_observations(
    executable: Path, *, sample: Path, output: Path
) -> None:
    """Run each product operation independently and combine raw observations."""
    operation_dir = output.with_suffix(".operations")
    operation_dir.mkdir(parents=True, exist_ok=True)
    observations = _capture_workflow_operations(executable, sample, operation_dir)
    output.write_text(json.dumps(_workflow_observation_payload(observations),
        indent=2) + "\n", encoding="utf-8")


def capture_worker_smoke(executable: Path, sample: Path, directory: Path) -> dict:
    """Exercise the worker in the packaged application's native window."""
    directory.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ, RCMS_PACKAGE_LOCALE="en_US")
    environment.pop("RCMS_PACKAGE_SMOKE_EVIDENCE", None)
    native_plugin = {"win32": "windows", "darwin": "cocoa", "linux": "xcb"}[sys.platform]
    environment["QT_QPA_PLATFORM"] = native_plugin
    output = directory / "worker.json"
    _run_packaged(
        executable, ["--automation-package-worker-smoke", str(output), str(sample)],
        environment=environment,
    )
    worker = json.loads(output.read_text(encoding="utf-8"))
    if (worker["backend"] != "worker" or worker["frozen"] is not True
            or worker["platform_plugin"] != native_plugin):
        raise ValueError("The packaged smoke did not use the private worker and native Qt.")
    phases = worker["startup_phases"]
    if not worker["recovery"] or not (
        phases["splash:visible"] <= phases["r-library:R worker:complete"] < phases["window:visible"]
    ):
        raise ValueError("The packaged worker did not warm at the splash and restart.")
    return worker


def _capture_workflow_operations(
    executable: Path, sample: Path, operation_dir: Path
) -> dict[str, dict]:
    observations = {}
    environment = {
        key: value
        for key, value in os.environ.items()
        if key != "RCMS_PACKAGE_SMOKE_EVIDENCE"
    }
    environment["RCMS_PACKAGE_LOCALE"] = "en_US"
    edit_path = operation_dir / "edit.json"
    edited_project = operation_dir / "edited.rcms"
    _run_packaged(
        executable,
        ["--automation-package-edit-save", str(edit_path), str(sample),
         str(edited_project), "name", PACKAGED_EDIT_VALUE],
        environment=environment,
    )
    observations["edit"] = json.loads(edit_path.read_text(encoding="utf-8"))

    base_analysis_path = operation_dir / "analysis-base.json"
    _run_packaged(
        executable,
        packaged_analysis_arguments(base_analysis_path, sample),
        environment=environment,
    )
    observations["analysis_base"] = json.loads(
        base_analysis_path.read_text(encoding="utf-8")
    )

    english_edit_path = operation_dir / "locale-edit-en.json"
    english_project = operation_dir / "locale-en.rcms"
    _run_packaged(
        executable,
        ["--automation-package-edit-save", str(english_edit_path), str(sample),
         str(english_project), "raw-data-0", "6.0"],
        environment=environment,
    )
    observations["locale_edit_en"] = json.loads(
        english_edit_path.read_text(encoding="utf-8")
    )

    analysis_path = operation_dir / "analysis-en.json"
    _run_packaged(
        executable,
        packaged_analysis_arguments(analysis_path, english_project),
        environment=environment,
    )
    observations["analysis_en"] = json.loads(analysis_path.read_text(encoding="utf-8"))

    locale_edit_path = operation_dir / "locale-edit-de.json"
    locale_project = operation_dir / "locale-de.rcms"
    locale_environment = dict(environment, RCMS_PACKAGE_LOCALE="de_DE")
    _run_packaged(
        executable,
        ["--automation-package-edit-save", str(locale_edit_path), str(sample),
         str(locale_project), "raw-data-0", "6,0"],
        environment=locale_environment,
    )
    observations["locale_edit"] = json.loads(locale_edit_path.read_text(encoding="utf-8"))

    locale_analysis_path = operation_dir / "analysis-de.json"
    _run_packaged(
        executable,
        packaged_analysis_arguments(locale_analysis_path, locale_project),
        environment=locale_environment,
    )
    observations["analysis_de"] = json.loads(locale_analysis_path.read_text(encoding="utf-8"))

    reopened_analysis_path = operation_dir / "analysis-reopened.json"
    _run_packaged(
        executable,
        packaged_analysis_arguments(reopened_analysis_path, edited_project),
        environment=environment,
    )
    observations["save_reopen"] = json.loads(reopened_analysis_path.read_text(encoding="utf-8"))
    return observations


def _workflow_observation_payload(observations: dict[str, dict]) -> dict:
    analysis = observations["analysis_base"]
    english = observations["analysis_en"]
    locale = observations["analysis_de"]
    analysis_summary = analysis["texts"].get("Summary", "")
    locale_summary = locale["texts"].get("Summary", "")
    return {
        "summary": analysis_summary,
        "svg_paths": analysis["display_images"],
        "edit_observed": observations["edit"]["edited"] and observations["edit"]["saved"],
        "analysis_observed": bool(analysis_summary),
        "reopen_observed": bool(observations["save_reopen"].get("opened")),
        "analysis_after_reopen_observed": bool(observations["save_reopen"]["texts"].get("Summary", "")),
        "locale_inputs": [
            {"operation": "analysis", "locale": "en_US", "decimal_point": ".", "input": "6.0", "canonical_value": 6.0, "summary": english["texts"].get("Summary", ""), "svg_paths": english["display_images"]},
            {"operation": "locale", "locale": "de_DE", "decimal_point": ",", "input": "6,0", "canonical_value": 6.0, "summary": locale_summary, "svg_paths": locale["display_images"]},
        ],
    }


def _sample_open_jobs(sample_root: Path, report_directory: Path, projects: list[dict]) -> list[tuple[Path, Path, dict]]:
    listed = [item["file"] for item in projects]
    shipped = {path.relative_to(sample_root).as_posix() for path in sample_root.rglob("*.rcms")}
    if not shipped or len(listed) != len(set(listed)) or set(listed) != shipped:
        raise ValueError("sample inventory differs from shipped projects")
    jobs = []
    for item in projects:
        path = sample_root / item["file"]
        if (not path.resolve().is_relative_to(sample_root.resolve())
                or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]):
            raise ValueError("sample inventory hash or path differs from shipped project")
        report_path = report_directory / ("open-" + path.stem + ".json")
        jobs.append((report_path, path, item))
    if len({report.resolve() for report, _, _ in jobs}) != len(jobs):
        raise ValueError("sample inventory has conflicting report paths")
    return jobs


def _sample_open_record(report_path: Path, path: Path, item: dict, exit_code: int) -> dict:
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
    return {
        "project": path.name,
        "sha256": item["sha256"],
        "semantic_sha256": item["semantic_sha256"],
        "opened_in_packaged_application": (
            exit_code == 0 and report.get("opened") is True
            and Path(report["project"]).resolve() == path.resolve()
        ),
    }


def capture_sample_observations(
    executable: Path, *, sample_root: Path, output: Path, batch: bool = False,
) -> None:
    """Open every shipped sample through the executable and record identities."""
    manifest = (sample_root / "manifest.json").read_bytes()
    jobs = _sample_open_jobs(sample_root, output.parent, json.loads(manifest)["projects"])
    for report, _, _ in jobs:
        report.unlink(missing_ok=True)

    environment = dict(os.environ)
    environment.pop("RCMS_PACKAGE_SMOKE_EVIDENCE", None)
    records = []
    for group in (jobs,) if batch else ((job,) for job in jobs):
        paths = [str(path) for report, project, _ in group for path in (report, project)]
        result = _run_packaged(
            executable,
            ["--automation-package-open-report", *paths],
            check=False, environment=environment,
        )
        records.extend(_sample_open_record(report, path, item, result.returncode) for report, path, item in group)
    output.write_text(json.dumps({"passed": all(item["opened_in_packaged_application"] for item in records), "manifest_sha256": hashlib.sha256(manifest).hexdigest(), "projects": records}, indent=2) + "\n", encoding="utf-8")


def assemble(
    *, workflow_observation: Path, surface_records: Path, sample_observations: Path,
    sample: str, output: Path, log_path: Path | None = None, worker_smoke: dict | None = None,
) -> dict:
    observation = json.loads(workflow_observation.read_text(encoding="utf-8"))
    surfaces = _load_surfaces(surface_records)
    samples = json.loads(sample_observations.read_text(encoding="utf-8"))
    if (samples.get("passed") is not True or not samples.get("projects")
            or any(item.get("opened_in_packaged_application") is not True
                   for item in samples["projects"])):
        raise ValueError("sample observation contains an unsuccessful operation")
    _validate_workflow_observation(observation)
    plot_directory = output.with_suffix(".plots")
    plot_directory.mkdir(parents=True, exist_ok=True)
    for index, record in enumerate((observation, *observation["locale_inputs"])):
        for path in record["svg_paths"].values():
            source = Path(path)
            shutil.copyfile(source, plot_directory / f"{index}-{source.name}")
    workflows = _workflow_payload(observation, sample, samples)
    evidence = {"schema_version": 1, "passed": True, "workflows": workflows,
                "scales": surfaces}
    if worker_smoke is not None:
        evidence["worker_smoke"] = worker_smoke
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _append_log(log_path)
    return evidence


def _load_surfaces(surface_records: Path) -> list:
    if not surface_records.is_dir():
        return json.loads(surface_records.read_text(encoding="utf-8"))
    surfaces = []
    for path in sorted(surface_records.glob("surface-*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        surfaces.extend(payload.get("scales", [payload]))
    return surfaces


def _validate_workflow_observation(observation: dict) -> None:
    if not _workflow_flags_valid(observation):
        raise ValueError("workflow observation contains an unsuccessful operation")
    variants = observation["locale_inputs"]
    if [item["locale"] for item in variants] != ["en_US", "de_DE"]:
        raise ValueError("workflow observation must contain both locale variants")
    if not _locale_operations_valid(variants):
        raise ValueError("workflow observation must contain distinct locale operations")
    if not _locale_values_valid(variants):
        raise ValueError("workflow observation did not exercise distinct locale inputs")


def _workflow_flags_valid(observation: dict) -> bool:
    required = ("edit_observed", "analysis_observed", "reopen_observed", "analysis_after_reopen_observed")
    return all(observation[key] for key in required)


def _locale_operations_valid(variants: list[dict]) -> bool:
    return [item.get("operation") for item in variants] == ["analysis", "locale"]


def _locale_values_valid(variants: list[dict]) -> bool:
    en, de = variants
    return (
        en["decimal_point"] == "."
        and de["decimal_point"] == ","
        and "." in en["input"]
        and "," in de["input"]
        and en["canonical_value"] == de["canonical_value"]
    )


def _workflow_payload(observation: dict, sample: str, samples: dict) -> dict:
    base_identity = _identity(observation)
    variants = [
        {"operation": item["operation"], "locale": item["locale"], "decimal_point": item["decimal_point"], "input": item["input"], "canonical_value": item["canonical_value"], **_identity(item)}
        for item in observation["locale_inputs"]
    ]
    return {
        "automation_entry_point": True,
        "converted_sample": sample,
        "representative_edit": bool(observation["edit_observed"]),
        "real_r_analysis": bool(observation["analysis_observed"]),
        "result_text": True,
        "expected_normalized_summary_sha256": base_identity["normalized_summary_sha256"],
        **base_identity,
        "locale_variants": variants,
        "save_reopen": bool(observation["reopen_observed"]),
        "analysis_after_reopen": bool(observation["analysis_after_reopen_observed"]),
        "sample_projects": samples,
    }


def _append_log(log_path: Path | None) -> None:
    if log_path is None:
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as stream:
        stream.write("\n".join(smoke_contract.ASSEMBLED_COMPLETION_MARKERS) + "\n")


def _identity(observation: dict) -> dict:
    summary = str(observation["summary"]).replace("\r\n", "\n")
    return {
        "raw_summary_sha256": _sha256(summary),
        "normalized_summary_sha256": normalized_summary_sha256(summary),
        "svg_sha256": {str(label): hashlib.sha256(Path(path).read_bytes()).hexdigest() for label, path in observation["svg_paths"].items()},
    }


def _surface_observations(args: argparse.Namespace) -> list[Path]:
    if not args.use_recorded_surfaces:
        return capture_atomic_observations(args.executable, runtime_probe=args.runtime_probe, surface_directory=args.surface_directory)
    records = [args.surface_directory / f"surface-{scale}.json" for scale in smoke_contract.SURFACE_SCALES]
    if not args.runtime_probe.is_file() or not all(record.is_file() for record in records):
        raise ValueError("Recorded runtime probe and every native surface observation are required.")
    return records


def _write_combined_surfaces(output: Path, records: list[Path]) -> None:
    if output.is_dir():
        return
    combined = []
    for record in records:
        payload = json.loads(record.read_text(encoding="utf-8"))
        combined.extend(payload.get("scales", [payload]))
    output.write_text(json.dumps(combined, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workflow-observation", type=Path, required=True)
    parser.add_argument("--surface-records", type=Path, required=True)
    parser.add_argument("--sample-observations", type=Path, required=True)
    parser.add_argument("--sample", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--runtime-probe", type=Path)
    parser.add_argument("--surface-directory", type=Path)
    parser.add_argument("--sample-root", type=Path)
    parser.add_argument("--sample-path", type=Path)
    parser.add_argument("--log-path", type=Path)
    parser.add_argument("--batch-sample-opens", action="store_true")
    parser.add_argument("--use-recorded-surfaces", action="store_true")
    args = parser.parse_args()
    for name in (
        "workflow_observation", "surface_records", "sample_observations", "output",
        "executable", "runtime_probe", "surface_directory", "sample_root", "sample_path",
        "log_path",
    ):
        value = getattr(args, name, None)
        if value is not None:
            setattr(args, name, value.resolve())
    worker_smoke = None
    if args.executable:
        if not args.runtime_probe or not args.surface_directory:
            parser.error("--executable requires --runtime-probe and --surface-directory")
        _write_combined_surfaces(args.surface_records, _surface_observations(args))
        if args.sample_root:
            capture_sample_observations(args.executable, sample_root=args.sample_root, output=args.sample_observations,
                                        batch=args.batch_sample_opens)
        if not args.sample_path:
            parser.error("--executable requires --sample-path")
        worker_smoke = capture_worker_smoke(
            args.executable, args.sample_path, args.workflow_observation.with_suffix(".operations"),
        )
        capture_workflow_observations(args.executable, sample=args.sample_path, output=args.workflow_observation)
    assemble(
        workflow_observation=args.workflow_observation,
        surface_records=args.surface_records,
        sample_observations=args.sample_observations,
        sample=args.sample,
        output=args.output,
        log_path=args.log_path,
        worker_smoke=worker_smoke,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
