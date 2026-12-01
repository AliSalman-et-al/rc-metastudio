"""Small hidden qualification hook for the packaged application."""

from __future__ import annotations

from hashlib import sha256
import json
import os
import platform
import sys
from collections.abc import Callable
from itertools import batched
from pathlib import Path
from time import perf_counter
from typing import TypeVar
from zipfile import ZipFile

from rc_metastudio import app_error_handler
from rc_metastudio.launch import dispose_qobjects


_T = TypeVar("_T")


def _mark_workspace_saved(window) -> None:
    workspace = getattr(window, "workspace", None)
    if workspace is not None and workspace.document is not None:
        workspace.mark_saved()


def start_automation(phase_callback=None):
    """Construct the ordinary application composition for tests and packaging."""
    from rc_metastudio.launch import compose_application

    return compose_application(phase_callback=phase_callback, startup="automation")


def _start_package_application(phase_callback=None):
    app, window = start_automation(phase_callback=phase_callback)
    app.processEvents()
    from rc_metastudio import r_runtime
    if not r_runtime.is_ready():
        raise RuntimeError("Packaged application R startup failed")
    return app, window


def _close_automation_window(app, window) -> None:
    _mark_workspace_saved(window)
    window.close()
    app.processEvents()
    dispose_qobjects(app, (window,))
    app.quit()


def _reject_output_aliases(outputs, inputs) -> None:
    for output in outputs:
        destination = Path(output)
        for source in inputs:
            protected = Path(source)
            if destination.resolve() == protected.resolve() or (
                destination.exists() and protected.exists() and destination.samefile(protected)
            ):
                raise ValueError("Automation output must not alias an input or project destination.")


def start_package_open_report(output_path: str, project_path: str, *additional_paths: str) -> int:
    """Open projects in one app session and report each resulting window state."""
    jobs = list(batched((output_path, project_path, *additional_paths), 2, strict=True))
    outputs, projects = zip(*jobs, strict=True)
    _reject_output_aliases(outputs, projects)
    if len({Path(output).resolve() for output in outputs}) != len(outputs):
        raise ValueError("Each project requires a separate open report.")
    trace_path = os.environ.get("RCMS_AUTOMATION_HANG_TRACE")
    trace_stream = Path(trace_path).open("a", encoding="utf-8") if trace_path else None

    def record_phase(phase: str) -> None:
        if trace_stream is not None:
            trace_stream.write(f"[DEBUG-PACKAGED-OPEN] {phase}\n")
            trace_stream.flush()

    try:
        record_phase("composition:start")
        app, window = _start_package_application(phase_callback=record_phase)
        try:
            for output, project in jobs:
                record_phase(f"project:{Path(project).name}")
                record_phase("project-open:start")
                opened = window.open(os.path.abspath(project), raise_on_error=True)
                record_phase("project-open:complete")
                app.processEvents()
                model = window.tableView.model()
                _write_json(output, {
                    "project": os.path.abspath(project), "opened": bool(opened),
                    "rows": model.rowCount(), "visible": window.isVisible(),
                    "exposed": bool(window.windowHandle() and window.windowHandle().isExposed()),
                    "platform_plugin": app.platformName().lower(),
                })
            return 0
        finally:
            _close_automation_window(app, window)
    finally:
        if trace_stream is not None:
            trace_stream.close()


def _model_column(model, column: str) -> int:
    if column == "name":
        return model.NAME
    if column.startswith("raw-data-"):
        return model.RAW_DATA[int(column.removeprefix("raw-data-"))]
    raise ValueError("edit column must be name or raw-data-N")


def start_package_edit_save(
    output_path: str, project_path: str, destination_path: str, column: str, value: str
) -> int:
    """Edit one explicit cell and save to one explicit destination."""
    _reject_output_aliases([output_path], [project_path, destination_path])
    _configure_package_locale()
    app, window = _start_package_application()
    try:
        opened = bool(window.open(os.path.abspath(project_path), raise_on_error=True))
        edited = saved = False
        destination = Path(destination_path)
        display_value = ""
        if opened:
            model = window.tableView.model()
            index = model.index(0, _model_column(model, column))
            edited = bool(model.setData(index, value))
            destination.parent.mkdir(parents=True, exist_ok=True)
            saved = bool(edited and window.save(destination=destination) is True)
            display_value = str(model.data(index))
        _write_json(output_path, {
            "project": os.path.abspath(project_path), "destination": str(destination),
            "column": column, "value": value,
            "opened": opened, "display_value": display_value,
            "edited": edited, "saved": saved,
        })
        return 0
    finally:
        _close_automation_window(app, window)


def start_package_analyze(output_path: str, project_path: str, analysis_method: str, estimator: str | None = None) -> int:
    """Open one explicit project and run one explicit analysis method."""
    _reject_output_aliases([output_path], [project_path])
    _configure_package_locale()
    app, window = _start_package_application()
    try:
        opened = bool(window.open(os.path.abspath(project_path), raise_on_error=True))
        if not opened:
            _write_json(output_path, {
                "project": os.path.abspath(project_path),
                "analysis_method": analysis_method,
                "opened": False,
                "texts": {},
                "display_images": {},
            })
            return 0
        result = _run_analysis(window, analysis_method, estimator=estimator)
        _write_json(output_path, {
            "project": os.path.abspath(project_path), "analysis_method": analysis_method,
            "requested_estimator": estimator,
            "opened": True,
            "texts": dict(result.texts), "display_images": dict(result.display_images),
        })
        return 0
    finally:
        _close_automation_window(app, window)


def start_package_import_export(output_path, project_path, xlsx_path, rm5_path):
    """Exercise frozen import readers and manuscript output on explicit inputs."""
    destination = Path(output_path).with_suffix(".docx")
    _reject_output_aliases([output_path, destination], [project_path, xlsx_path, rm5_path])
    _reject_output_aliases([output_path], [destination])
    from rc_metastudio.importing import tabular as csv_import, revman as rm5_import
    from rc_metastudio.results.report import ManuscriptReport
    from rc_metastudio.results.report_export import write_docx
    from docx import Document

    headers, rows, names, selected = csv_import.read_xlsx(xlsx_path)
    review = rm5_import.read_rm5(rm5_path)
    app, window = _start_package_application()
    try:
        if not window.open(os.path.abspath(project_path), raise_on_error=True):
            raise RuntimeError("project did not open")
        result = _run_analysis(window, "binary.random")
        report = ManuscriptReport.from_result(result)
        write_docx(report, destination)
        paragraphs = [p.text for p in Document(str(destination)).paragraphs]
        if report.methods not in paragraphs:
            raise RuntimeError("DOCX Methods did not round-trip")
        _write_json(output_path, {
            "frozen": bool(getattr(sys, "frozen", False)),
            "xlsx_headers": headers, "xlsx_rows": rows,
            "xlsx_sheets": names, "xlsx_selected": selected,
            "rm5_sheets": len(review.dataset.sheets),
            "docx": str(destination), "methods": report.methods,
        })
        return 0
    finally:
        _close_automation_window(app, window)


def start_package_worker_smoke(output_path: str, project_path: str) -> int:
    """Qualify the first real jobs and worker restart in the packaged application."""
    from rc_metastudio import r_operations
    from rc_metastudio.results.report import ManuscriptReport
    from rc_metastudio.results.report_export import write_docx

    output = Path(output_path).resolve()
    plot = output.with_suffix(".svg")
    document = output.with_suffix(".docx")
    _reject_output_aliases((output, plot, document), (project_path,))
    _configure_package_locale()
    start = perf_counter()
    phases = {}
    app, window = _start_package_application(lambda phase: phases.update({phase: perf_counter() - start}))
    seconds = {"startup": perf_counter() - start}
    try:
        effect = _measure(seconds, "calculator", lambda: r_operations.effect_for_study(4, 20, 6, 22))
        if not effect.get("calc_scale"):
            raise RuntimeError("The packaged calculator did not return effect estimates.")
        opened = _measure(seconds, "open_project", lambda: window.open(project_path, raise_on_error=True))
        if not opened:
            raise RuntimeError("Packaged worker smoke could not open the sample project.")
        result = _measure(seconds, "fit", lambda: _run_analysis(window, "binary.random"))
        report = ManuscriptReport.from_result(result)
        figure = report.figures[0]
        if not result.texts.get("Summary") or not figure.plot_data:
            raise RuntimeError("The packaged fit did not produce a summary and a plot bundle.")
        render = lambda: _render_smoke_plot(figure.plot_data, plot)
        _measure(seconds, "plot", render)
        _measure(seconds, "docx", lambda: write_docx(report, document))
        with ZipFile(document) as archive:
            if archive.testzip() is not None or "word/document.xml" not in archive.namelist():
                raise RuntimeError("Packaged worker smoke produced an invalid DOCX.")
        recovery = _restart_smoke_worker(render, plot, Path(figure.display_image or figure.value))
        _write_json(output_path, {
            "backend": "worker",
            "frozen": bool(getattr(sys, "frozen", False)), "platform_plugin": app.platformName(),
            "project": str(Path(project_path).resolve()), "seconds": seconds, "startup_phases": phases,
            "plot_bytes": plot.stat().st_size, "docx_bytes": document.stat().st_size,
            "recovery": recovery,
        })
        return 0
    finally:
        _close_automation_window(app, window)


def _measure(seconds: dict[str, float], label: str, operation: Callable[[], _T]) -> _T:
    start = perf_counter()
    result = operation()
    seconds[label] = perf_counter() - start
    return result


def _render_smoke_plot(prefix: str, plot: Path) -> None:
    from PyQt6.QtSvg import QSvgRenderer
    from rc_metastudio.results.plot_service import PlotService

    PlotService().export(regenerator="forest", params_path=prefix, output_path=str(plot))
    if not QSvgRenderer(str(plot)).isValid():
        raise RuntimeError("Packaged worker smoke produced an invalid SVG.")


def _restart_smoke_worker(render: Callable[[], None], plot: Path, committed: Path) -> dict:
    from rc_metastudio import r_worker

    worker = r_worker.current_worker()
    runtime = worker.runtime_info()
    interpreter, script = r_worker._runtime_paths()
    home = Path(runtime["home"])
    rscript = home / "bin" / ("Rscript.exe" if sys.platform == "win32" else "Rscript")
    if getattr(sys, "frozen", False) and (
        not rscript.is_file() or not script.parent.parent.samefile(home / "library")
    ):
        raise RuntimeError("The packaged worker did not use its private Rscript and RCMetaR installation.")
    pid = worker.pid
    previous = committed.read_bytes()
    plot_contents = plot.read_bytes()
    start = perf_counter()
    worker._kill()
    worker._wait(lambda: worker.pid != pid, delay_ms=5_000)
    worker.ensure_ready()
    if not worker.pid or worker.pid == pid:
        raise RuntimeError("The packaged R worker did not restart.")
    restart_seconds = perf_counter() - start
    render()
    if previous != committed.read_bytes() or plot_contents != plot.read_bytes():
        raise RuntimeError("The packaged worker did not preserve and reuse the fitted result after restart.")
    return {"old_pid": pid, "new_pid": worker.pid, "seconds": restart_seconds,
            "interpreter": str(interpreter), "script": str(script), "runtime": runtime}


def _configure_package_locale() -> None:
    from PyQt6 import QtCore

    configured_locale = os.environ.get("RCMS_PACKAGE_LOCALE")
    if configured_locale:
        QtCore.QLocale.setDefault(QtCore.QLocale(configured_locale))


def _run_analysis(window, analysis_method: str, *, estimator: str | None = None):
    from rc_metastudio.analysis.setup_dialog import AnalysisSetupDialog

    dialog = AnalysisSetupDialog(window.model, parent=window, confidence_level=window.model.get_confidence_level())
    try:
        dialog.current_method = analysis_method
        dialog.current_param_vals = {}
        dialog.setup_params()
        dialog.current_param_vals.update(dialog.current_defaults)
        if estimator is not None:
            if "rm.method" not in dialog.current_defaults:
                raise ValueError(f"{analysis_method} has no random-effects estimator parameter")
            dialog.current_param_vals["rm.method"] = estimator
        return dialog.execute_configured_analysis()
    finally:
        dialog.close()


def _write_json(path: str, value: dict) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def start_package_runtime_probe(output_path: str) -> int:
    """Observe the concrete runtime loaded by the packaged executable."""
    from PyQt6 import QtCore, sip

    from rc_metastudio.project import archive as project_format
    from rc_metastudio import r_runtime, r_worker

    for member in ("manifest.json", "project.json", "state.json"):
        project_format._schema(1, member)
    configured = r_runtime.configure_bundled_r_environment()

    app = app_error_handler.get_or_create_application(sys.argv)
    from rc_metastudio.launch import configure_application

    configure_application(app)
    primary = app.primaryScreen()
    if primary is None:
        raise SystemExit("Packaged runtime probe found no primary screen.")

    worker = r_worker.current_worker()
    runtime = worker.runtime_info()
    shared_path = Path(configured.get("R_HOME", "")) / "bin" / "x64" / "R.dll"
    if sys.platform == "darwin":
        shared_path = Path(configured.get("R_HOME", "")) / "lib" / "libR.dylib"
    elif sys.platform == "linux":
        shared_path = Path(configured.get("R_HOME", "")) / "lib" / "libR.so"
    if not shared_path.is_file():
        raise RuntimeError("Packaged runtime has no private R shared library.")
    probe = {
            "schema_version": 1,
            "frozen": bool(getattr(sys, "frozen", False)),
            "python": {"version": platform.python_version(), "executable": str(Path(sys.executable).resolve()), "architecture": platform.machine(), "bundle_root": str(Path(getattr(sys, "_MEIPASS", "")).resolve())},
            "qt": {
                "pyqt_version": QtCore.PYQT_VERSION_STR,
                "compiled_qt_version": QtCore.QT_VERSION_STR,
                "runtime_qt_version": QtCore.qVersion(),
                "sip_runtime_version": sip.SIP_VERSION_STR,
                "platform_plugin": app.platformName().lower(),
                "plugins_path": QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.PluginsPath),
                "library_paths": list(app.libraryPaths()),
                "scale_factor_environment": os.environ.get("QT_SCALE_FACTOR"),
                "baseline_device_pixel_ratio": float(primary.devicePixelRatio()),
                "baseline_logical_dpi": float(primary.logicalDotsPerInch()),
            },
            "project_schemas": {"version": 1, "validated_members": ["manifest.json", "project.json", "state.json"]},
            "r": {"version": runtime["version"].split()[2], "home": runtime["home"], "library_paths": runtime["libraries"], "configured_home": configured.get("R_HOME"), "configured_library": configured.get("R_LIBS"), "shared_library_path": str(shared_path.resolve()), "shared_library_sha256": sha256(shared_path.read_bytes()).hexdigest(), "lc_numeric": os.environ.get("LC_NUMERIC"), "backend": "worker"},
    }
    _write_json(output_path, probe)
    worker.close()
    app.quit()
    return 0


def start_package_surface_smoke(evidence_path: str, requested_scale: str) -> int:
    """Observe raw facts from the ordinary main window at one Qt scale."""
    from PyQt6 import QtCore, QtGui, QtNetwork, QtWidgets

    _configure_surface_locale(QtCore)
    app, window = _start_package_application()
    close_attempted = False
    try:
        record = _surface_record(
            QtCore, QtGui, QtNetwork, QtWidgets, app, window, requested_scale
        )
        _mark_workspace_saved(window)
        closed = window.close()
        close_attempted = True
        window_visible = window.isVisible()
        app.processEvents()
        record["cleanup"] = {
            "close_accepted": bool(closed),
            "window_visible": window_visible,
        }
        _write_json(evidence_path, record)
        return 0
    finally:
        if not close_attempted:
            _mark_workspace_saved(window)
            window.close()
        app.processEvents()
        dispose_qobjects(app, (window,))
        app.quit()


def _configure_surface_locale(QtCore) -> None:
    configured_locale = os.environ.get("RCMS_PACKAGE_LOCALE")
    if configured_locale:
        QtCore.QLocale.setDefault(QtCore.QLocale(configured_locale))


def _surface_record(QtCore, QtGui, QtNetwork, QtWidgets, app, window, requested_scale):
    actual_locale = QtCore.QLocale()
    primary = app.primaryScreen()
    menu_bar = window.menuBar()
    menu_actions = menu_bar.actions()
    accessibility = _surface_accessibility(app, window)
    actual_dpr = float(primary.devicePixelRatio()) if primary is not None else None
    baseline_value = os.environ.get("RCMS_PACKAGE_BASELINE_DPR")
    baseline = float(baseline_value) if baseline_value is not None else actual_dpr
    display = _surface_display_facts(QtGui, QtNetwork, QtWidgets, window)
    return {
        "requested": requested_scale,
        "qt_scale_factor": os.environ.get("QT_SCALE_FACTOR"),
        "device_pixel_ratio": actual_dpr,
        "baseline_device_pixel_ratio": baseline,
        "logical_dpi": float(primary.logicalDotsPerInch()) if primary is not None else None,
        "binary_resources": display["binary_resources"],
        "native_menu": {"is_native": bool(menu_bar.isNativeMenuBar()), "menu_count": len(menu_actions), "action_count": sum(len(action.menu().actions()) for action in menu_actions if action.menu() is not None)},
        "accessibility": accessibility,
        "tls_backends": display["tls_backends"],
        "active_style": display["active_style"],
        "available_styles": display["available_styles"],
        "image_formats": display["image_formats"],
        "platform_plugin": app.platformName().lower(),
        "locale": actual_locale.name(),
        "decimal_point": actual_locale.decimalPoint(),
        "frame": [window.frameGeometry().x(), window.frameGeometry().y(), window.frameGeometry().width(), window.frameGeometry().height()],
        "visible": window.isVisible(),
        "exposed": bool(window.windowHandle() and window.windowHandle().isExposed()),
    }


def _surface_accessibility(app, window):
    table = getattr(window, "tableView", None)
    if table is not None:
        table.setFocus()
        app.processEvents()
    focus = app.focusWidget()
    return {
        "focus_widget": focus.objectName() if focus is not None else None,
        "accessible_name": window.accessibleName(),
        "accessible_description": window.accessibleDescription(),
    }


def _surface_display_facts(QtGui, QtNetwork, QtWidgets, window):
    style = window.style()
    if isinstance(style, QtWidgets.QProxyStyle):
        style = style.baseStyle()
    return {
        "binary_resources": not QtGui.QPixmap(":/misc/meta.png").isNull(),
        "tls_backends": list(QtNetwork.QSslSocket.availableBackends()),
        "active_style": style.objectName(),
        "available_styles": list(QtWidgets.QStyleFactory.keys()),
        "image_formats": sorted(
            value.data().decode("ascii").lower()
            for value in QtGui.QImageReader.supportedImageFormats()
        ),
    }


def dispatch(startup_argv: list[str]) -> int:
    """Dispatch only narrow, raw qualification observations."""
    if len(startup_argv) > 1 and startup_argv[1] == "--automation-package-runtime-probe":
        if len(startup_argv) != 3:
            raise SystemExit("--automation-package-runtime-probe requires an output path.")
        return start_package_runtime_probe(startup_argv[2])
    if len(startup_argv) > 1 and startup_argv[1] == "--automation-package-open-report":
        if len(startup_argv) < 4 or len(startup_argv) % 2 != 0:
            raise SystemExit("--automation-package-open-report requires pairs of output and project paths.")
        return start_package_open_report(startup_argv[2], startup_argv[3], *startup_argv[4:])
    if len(startup_argv) > 1 and startup_argv[1] == "--automation-package-edit-save":
        if len(startup_argv) != 7:
            raise SystemExit("--automation-package-edit-save requires output, project, destination, column, and value.")
        return start_package_edit_save(*startup_argv[2:])
    if len(startup_argv) > 1 and startup_argv[1] == "--automation-package-analyze":
        if len(startup_argv) not in (5, 6):
            raise SystemExit("--automation-package-analyze requires output, project, method, and an optional estimator.")
        return start_package_analyze(*startup_argv[2:])
    if len(startup_argv) > 1 and startup_argv[1] == "--automation-package-surface-smoke":
        if len(startup_argv) != 4:
            raise SystemExit("--automation-package-surface-smoke requires an evidence path and scale.")
        return start_package_surface_smoke(startup_argv[2], startup_argv[3])
    if len(startup_argv) > 1 and startup_argv[1] == "--automation-package-import-export":
        if len(startup_argv) != 6:
            raise SystemExit("--automation-package-import-export requires output, project, XLSX and RM5 paths.")
        return start_package_import_export(*startup_argv[2:])
    if len(startup_argv) > 1 and startup_argv[1] == "--automation-package-worker-smoke":
        if len(startup_argv) != 4:
            raise SystemExit("--automation-package-worker-smoke requires an output and project path.")
        return start_package_worker_smoke(*startup_argv[2:])
    raise SystemExit("Unknown packaged qualification command: %s" % startup_argv[1])
