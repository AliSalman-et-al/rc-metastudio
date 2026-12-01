# SPDX-FileCopyrightText: 2026 Ali Salman and RC MetaStudio contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest


def test_packaged_qualification_commands_validate_their_arguments():
    from rc_metastudio import automation

    with pytest.raises(SystemExit, match="runtime-probe requires"):
        automation.dispatch(["RCMetaStudio", "--automation-package-runtime-probe"])
    with pytest.raises(SystemExit, match="surface-smoke requires"):
        automation.dispatch(["RCMetaStudio", "--automation-package-surface-smoke"])
    with pytest.raises(SystemExit, match="open-report requires"):
        automation.dispatch(["RCMetaStudio", "--automation-package-open-report"])
    with pytest.raises(SystemExit, match="edit-save requires"):
        automation.dispatch(["RCMetaStudio", "--automation-package-edit-save"])
    with pytest.raises(SystemExit, match="analyze requires"):
        automation.dispatch(["RCMetaStudio", "--automation-package-analyze"])


def test_atomic_project_hooks_report_failed_open_without_using_blank_workspace(
    monkeypatch, qapp,
):
    from rc_metastudio import automation

    class Window:
        def open(self, *_args, **_kwargs):
            return False

        @property
        def tableView(self):
            raise AssertionError("a failed open must not edit the blank workspace")

        def save(self):
            raise AssertionError("a failed open must not save the blank workspace")

    from rc_metastudio import r_runtime
    monkeypatch.setattr(r_runtime, "is_ready", lambda: True)
    written = {}
    monkeypatch.setattr(automation, "start_automation", lambda phase_callback=None: (qapp, Window()))
    monkeypatch.setattr(automation, "_configure_package_locale", lambda: None)
    monkeypatch.setattr(
        automation,
        "_close_automation_window",
        lambda *_args: None,
    )
    monkeypatch.setattr(
        automation,
        "_write_json",
        lambda path, value: written.setdefault(path, value),
    )

    assert automation.start_package_edit_save(
        "edit.json", "missing.rcms", "destination.rcms", "name", "Edited"
    ) == 0
    assert automation.start_package_analyze(
        "analysis.json", "missing.rcms", "binary.random"
    ) == 0
    assert written["edit.json"]["opened"] is False
    assert written["edit.json"]["edited"] is False
    assert written["edit.json"]["saved"] is False
    assert written["analysis.json"]["opened"] is False


def test_developer_assembly_emits_evidence_accepted_by_both_inspectors(
    monkeypatch, tmp_path
):
    from scripts import assemble_packaged_smoke_evidence as assembler
    from scripts import inspect_macos_deployment, inspect_windows_deployment
    from scripts import packaged_smoke_contract as smoke_contract

    digest = "a" * 64
    workflow_path = tmp_path / "workflow.json"
    locale_svg = tmp_path / "locale-forest.svg"
    workflow_path.write_text(json.dumps({
        "summary": "Binary Random-Effects Model\nEstimate 1",
        "svg_paths": {"forest": str(tmp_path / "forest.svg")},
        "locale_inputs": [
            {"operation": "analysis", "locale": "en_US", "decimal_point": ".", "input": "1.2", "canonical_value": 1.2, "summary": "Binary Random-Effects Model\nEstimate 2", "svg_paths": {"forest": str(locale_svg)}},
            {"operation": "locale", "locale": "de_DE", "decimal_point": ",", "input": "1,2", "canonical_value": 1.2, "summary": "Binary Random-Effects Model\nEstimate 2", "svg_paths": {"forest": str(locale_svg)}},
        ],
        "edit_observed": True,
        "analysis_observed": True,
        "reopen_observed": True,
        "analysis_after_reopen_observed": True,
    }), encoding="utf-8")
    (tmp_path / "forest.svg").write_text("<svg />", encoding="utf-8")
    locale_svg.write_text("<svg>locale</svg>", encoding="utf-8")
    surfaces_path = tmp_path / "surfaces.json"
    surfaces_path.write_text("[]", encoding="utf-8")
    samples_path = tmp_path / "samples.json"
    samples_path.write_text(json.dumps({"passed": True, "manifest_sha256": digest, "projects": [{"project": "Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", "sha256": digest, "semantic_sha256": digest, "opened_in_packaged_application": True}]}), encoding="utf-8")
    output = tmp_path / "evidence.json"
    evidence = assembler.assemble(workflow_observation=workflow_path, surface_records=surfaces_path, sample_observations=samples_path, sample="Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", output=output)
    assert (output.with_suffix(".plots") / "0-forest.svg").read_bytes() == (tmp_path / "forest.svg").read_bytes()
    assert (output.with_suffix(".plots") / "1-locale-forest.svg").read_bytes() == locale_svg.read_bytes()
    assert (output.with_suffix(".plots") / "2-locale-forest.svg").read_bytes() == locale_svg.read_bytes()
    expected = hashlib.sha256(b"Binary Random-Effects Model Estimate 1").hexdigest()
    assert evidence["workflows"]["normalized_summary_sha256"] == expected
    monkeypatch.setitem(smoke_contract.EXPECTED_SUMMARY_SHA256_BY_SAMPLE, smoke_contract.BCG_SAMPLE, expected)
    inspect_macos_deployment.validate_packaged_workflow_evidence(evidence)
    log = tmp_path / "smoke.log"
    log.write_text("packaged-workflow:post-close\n", encoding="utf-8")
    finalized = inspect_windows_deployment.finalize_smoke_evidence(output, log)
    assert finalized["execution"]["clean_exit"] is True

    for defect in ("aggregate", "observation"):
        samples = json.loads(samples_path.read_text())
        if defect == "aggregate":
            samples["passed"] = False
        else:
            samples["passed"] = True
            samples["projects"][0]["opened_in_packaged_application"] = False
        samples_path.write_text(json.dumps(samples))
        with pytest.raises(ValueError, match="sample observation"):
            assembler.assemble(workflow_observation=workflow_path, surface_records=surfaces_path,
                sample_observations=samples_path, sample="Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", output=tmp_path / "bad.json")
        assert not (tmp_path / "bad.json").exists()


@pytest.mark.parametrize("surface_mode", ["capture", "recorded", "missing"])
def test_assembler_keeps_surface_directory_records_in_place(monkeypatch, tmp_path, surface_mode):
    from scripts import assemble_packaged_smoke_evidence as assembler
    from scripts.packaged_smoke_contract import SURFACE_SCALES

    surface_directory = tmp_path / "surface-records"
    surface_directory.mkdir()
    record = surface_directory / "surface-1.25.json"
    record.write_text(json.dumps({"requested": "1.25"}), encoding="utf-8")
    probe = tmp_path / "runtime-probe.json"
    probe.write_text("{}", encoding="utf-8")
    if surface_mode == "recorded":
        for scale in SURFACE_SCALES:
            (surface_directory / f"surface-{scale}.json").write_text(json.dumps({"requested": scale}), encoding="utf-8")
    workflow = tmp_path / "workflow.json"
    workflow.write_text(
        json.dumps(
            {
                "summary": "summary",
                "svg_paths": {},
                "locale_inputs": [
                    {
                        "operation": "analysis",
                        "locale": "en_US",
                        "decimal_point": ".",
                        "input": "1.2",
                        "canonical_value": 1.2,
                        "summary": "summary",
                        "svg_paths": {},
                    },
                    {
                        "operation": "locale",
                        "locale": "de_DE",
                        "decimal_point": ",",
                        "input": "1,2",
                        "canonical_value": 1.2,
                        "summary": "summary",
                        "svg_paths": {},
                    },
                ],
                "edit_observed": True,
                "analysis_observed": True,
                "reopen_observed": True,
                "analysis_after_reopen_observed": True,
            }
        ),
        encoding="utf-8",
    )
    samples = tmp_path / "samples.json"
    samples.write_text(json.dumps({"passed": True, "manifest_sha256": "a"*64, "projects": [{"project": "Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", "sha256": "b"*64, "semantic_sha256": "c"*64, "opened_in_packaged_application": True}]}), encoding="utf-8")
    output = tmp_path / "packaged-smoke.json"
    def capture(executable, runtime_probe, surface_directory):
        assert surface_mode == "capture", "recorded native surfaces must not launch again"
        return [record]

    monkeypatch.setattr(assembler, "capture_atomic_observations", capture)
    monkeypatch.setattr(assembler, "capture_worker_smoke", lambda *_args: {"backend": "worker"})
    monkeypatch.setattr(
        assembler,
        "capture_workflow_observations",
        lambda executable, sample, output: None,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "assemble_packaged_smoke_evidence.py",
            "--workflow-observation",
            str(workflow),
            "--surface-records",
            str(surface_directory),
            "--sample-observations",
            str(samples),
            "--sample",
            "Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms",
            "--sample-path",
            str(tmp_path / "sample.rcms"),
            "--executable",
            str(tmp_path / "RCMetaStudio.exe"),
            "--runtime-probe",
            str(probe),
            "--surface-directory",
            str(surface_directory),
            "--output",
            str(output),
            *(["--use-recorded-surfaces"] if surface_mode != "capture" else []),
        ],
    )

    if surface_mode == "missing":
        with pytest.raises(ValueError, match="every native surface observation"):
            assembler.main()
        assert not output.exists()
        return
    assert assembler.main() == 0
    assert surface_directory.is_dir()
    assert json.loads(output.read_text(encoding="utf-8"))["scales"] == [
        {"requested": scale} for scale in (SURFACE_SCALES if surface_mode == "recorded" else ("1.25",))
    ]




def test_assembler_analyzes_equivalent_locale_edits(monkeypatch, tmp_path):
    from scripts import assemble_packaged_smoke_evidence as assembler

    calls = []

    def fake_run(_executable, arguments, *, environment, **_kwargs):
        calls.append((arguments, environment["RCMS_PACKAGE_LOCALE"]))
        Path(arguments[1]).write_text("{}", encoding="utf-8")

    monkeypatch.setattr(assembler, "_run_packaged", fake_run)
    operation_dir = tmp_path / "operations"
    operation_dir.mkdir()
    assembler._capture_workflow_operations(
        tmp_path / "RCMetaStudio", tmp_path / "Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", operation_dir
    )

    locale_edits = [
        (arguments[5], locale, Path(arguments[3]).name)
        for arguments, locale in calls
        if arguments[0] == "--automation-package-edit-save"
        and arguments[4] == "raw-data-0"
    ]
    locale_analyses = [
        (locale, Path(arguments[2]).name)
        for arguments, locale in calls
        if arguments[0] == "--automation-package-analyze"
        and Path(arguments[2]).name.startswith("locale-")
    ]
    assert locale_edits == [
        ("6.0", "en_US", "locale-en.rcms"),
        ("6,0", "de_DE", "locale-de.rcms"),
    ]
    assert locale_analyses == [
        ("en_US", "locale-en.rcms"),
        ("de_DE", "locale-de.rcms"),
    ]
    analyses = [arguments for arguments, _locale in calls if arguments[0] == "--automation-package-analyze"]
    assert len(analyses) == 4
    assert all(arguments[3:] == ["binary.random", "DL"] for arguments in analyses)


def test_assembler_runtime_probe_is_neutral_under_scale_smoke(monkeypatch, tmp_path):
    from scripts import assemble_packaged_smoke_evidence as assembler

    runtime_probe = tmp_path / "runtime-probe.json"
    surface_directory = tmp_path / "surface-records"
    calls = []

    def fake_run(command, *, check, env=None, timeout=None, **_kwargs):
        calls.append((command, env, timeout))
        if command[1] == "--automation-package-runtime-probe":
            runtime_probe.write_text(
                json.dumps({"qt": {"baseline_device_pixel_ratio": 1.0}}),
                encoding="utf-8",
            )
        else:
            Path(command[2]).write_text(
                json.dumps({"requested": command[3]}), encoding="utf-8"
            )

    monkeypatch.setenv("QT_SCALE_FACTOR", "1.75")
    monkeypatch.setattr(assembler.subprocess, "run", fake_run)

    assembler.capture_atomic_observations(
        tmp_path / "RCMetaStudio.exe",
        runtime_probe=runtime_probe,
        surface_directory=surface_directory,
    )

    assert calls[0][1] is not None
    assert "QT_SCALE_FACTOR" not in calls[0][1]
    assert all(call[2] == assembler.PACKAGED_PROCESS_TIMEOUT_SECONDS for call in calls)


def test_packaged_runner_reports_timeout_with_command(monkeypatch, tmp_path):
    from scripts import assemble_packaged_smoke_evidence as assembler

    def fake_run(command, **_kwargs):
        raise subprocess.TimeoutExpired(command, assembler.PACKAGED_PROCESS_TIMEOUT_SECONDS)

    monkeypatch.setattr(assembler.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="packaged command timed out.*RCMetaStudio.exe"):
        assembler._run_packaged(
            tmp_path / "RCMetaStudio.exe",
            ["--automation-package-analyze", "analysis.json"],
            environment={},
        )


def test_assembler_rejects_unobserved_reopen_analysis(tmp_path):
    from scripts import assemble_packaged_smoke_evidence as assembler

    observation = {"summary": "summary", "svg_paths": {},
        "edit_observed": True, "analysis_observed": True, "reopen_observed": True,
        "analysis_after_reopen_observed": True,
        "locale_inputs": [
            {"operation": "analysis", "locale": "en_US", "decimal_point": ".", "input": "1.2", "canonical_value": 1.2, "summary": "summary", "svg_paths": {}},
            {"operation": "locale", "locale": "de_DE", "decimal_point": ",", "input": "1,2", "canonical_value": 1.2, "summary": "summary", "svg_paths": {}},
        ]}
    workflow = tmp_path / "workflow.json"
    surfaces = tmp_path / "surfaces.json"
    surfaces.write_text("[]", encoding="utf-8")
    samples = tmp_path / "samples.json"
    samples.write_text(json.dumps({"passed": True, "manifest_sha256": "a"*64, "projects": [{"project": "Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", "sha256": "b"*64, "semantic_sha256": "c"*64, "opened_in_packaged_application": True}]}), encoding="utf-8")
    def assemble():
        workflow.write_text(json.dumps(observation), encoding="utf-8")
        return assembler.assemble(workflow_observation=workflow, surface_records=surfaces,
            sample_observations=samples, sample="Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", output=tmp_path / "out.json")
    assert assemble()["passed"]
    observation["analysis_after_reopen_observed"] = False
    with pytest.raises(ValueError, match="workflow observation contains an unsuccessful operation"):
        assemble()


def test_assembler_rejects_reused_locale_operation_observation(tmp_path):
    from scripts import assemble_packaged_smoke_evidence as assembler

    svg = tmp_path / "forest.svg"
    svg.write_text("<svg />", encoding="utf-8")
    locale = {
        "operation": "analysis",
        "locale": "en_US",
        "decimal_point": ".",
        "input": "1.2",
        "canonical_value": 1.2,
        "summary": "summary",
        "svg_paths": {"forest": str(svg)},
    }
    workflow = tmp_path / "workflow.json"
    workflow.write_text(json.dumps({
        "summary": "summary",
        "svg_paths": {"forest": str(svg)},
        "locale_inputs": [locale, {**locale, "locale": "de_DE", "decimal_point": ",", "input": "1,2"}],
        "edit_observed": True,
        "analysis_observed": True,
        "reopen_observed": True,
        "analysis_after_reopen_observed": True,
    }), encoding="utf-8")
    surfaces = tmp_path / "surfaces.json"
    surfaces.write_text("[]", encoding="utf-8")
    samples = tmp_path / "samples.json"
    samples.write_text(json.dumps({"passed": True, "manifest_sha256": "a"*64, "projects": [{"project": "Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", "sha256": "b"*64, "semantic_sha256": "c"*64, "opened_in_packaged_application": True}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="distinct locale operations"):
        assembler.assemble(workflow_observation=workflow, surface_records=surfaces, sample_observations=samples, sample="Binary - BCG vaccine and tuberculosis, Colditz 1994.rcms", output=tmp_path / "out.json")
