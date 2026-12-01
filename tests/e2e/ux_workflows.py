"""Real desktop proof for result controls, mapped CSV and input recovery."""

import csv
import copy
import io
import math
from pathlib import Path
from typing import Callable, cast
from unittest.mock import patch

from PyQt6 import QtCore, QtGui, QtWidgets, QtTest

from tests.python.gui.qt_test_support import mouse_click, key_click, metric_action, required, wait


def table_editing_case(app, window, work, root, record, case):
    """Exercise table transactions; the clipboard substitute never touches the OS."""
    assert window.open(str(root / "tests/fixtures/desktop-projects/amino.rcms"), raise_on_error=True)
    table = window.tableView
    role = QtCore.Qt.ItemDataRole.EditRole

    def cells():
        model = window.model
        return [[model.data(model.index(r, c), role) for c in range(model.columnCount())]
                for r in range(len(model.current_sheet.rows))]

    def select(coordinates):
        selection = required(table.selectionModel())
        selection.clearSelection()
        for row, column in coordinates:
            selection.select(window.model.index(row, column), QtCore.QItemSelectionModel.SelectionFlag.Select)

    if case == "sorted-paste":
        canonical = [row.id for row in window.model.current_sheet.rows]
        window.model.sort_studies(window.model.NAME, True)
        if window.model.get_ordered_study_ids() == canonical:
            window.model.sort_studies(window.model.NAME, False)
        ordered = window.model.get_ordered_study_ids()
        assert ordered != canonical
        before = {row.id: row.year for row in window.model.current_sheet.rows}
        assert table.paste_contents(window.model.index(0, window.model.YEAR), [["2001"], ["2002"]])
        expected = dict(before, **{ordered[0]: 2001, ordered[1]: 2002})
        assert {row.id: row.year for row in window.model.current_sheet.rows} == expected
        assert window.model.get_ordered_study_ids() == ordered
        assert [row.id for row in window.model.current_sheet.rows] == canonical
        window.undo()
        assert {row.id: row.year for row in window.model.current_sheet.rows} == before
        window.redo()
        assert {row.id: row.year for row in window.model.current_sheet.rows} == expected
        window.model.sort_studies(window.model.NAME, True)
        if window.model.get_ordered_study_ids() == canonical:
            window.model.sort_studies(window.model.NAME, False)
        ordered = window.model.get_ordered_study_ids()
        assert ordered != canonical
        labels = {row.id: row.label for row in window.model.current_sheet.rows}
        name = window.model.index(0, window.model.NAME)
        assert window.model.setData(name, "Sorted study renamed")
        renamed = dict(labels, **{ordered[0]: "Sorted study renamed"})
        assert {row.id: row.label for row in window.model.current_sheet.rows} == renamed
        assert [row.id for row in window.model.current_sheet.rows] == canonical
        window.undo()
        assert {row.id: row.label for row in window.model.current_sheet.rows} == labels
        window.redo()
        assert {row.id: row.label for row in window.model.current_sheet.rows} == renamed
    elif case == "sparse-fill":
        year, name = window.model.YEAR, window.model.NAME
        assert table.paste_contents(window.model.index(0, year), [["1991"], ["1992"], ["1993"]])
        before = cells()
        select([(0, year), (2, year), (1, name)])
        with patch.object(QtWidgets.QMessageBox, "warning"):
            table.fill_down()
        expected = copy.deepcopy(before)
        expected[2][year] = before[0][year]
        assert cells() == expected
        window.undo()
        assert cells() == before
        window.redo()
        assert cells() == expected
    elif case == "quoted-copy":
        labels = ['"München"', 'Trial\twith tab', 'Line one\nLine two']
        assert table.paste_contents(window.model.index(0, window.model.NAME), [[label] for label in labels])
        copied = table.copy_contents_in_range(window.model.index(0, window.model.NAME), window.model.index(2, window.model.NAME), False)
        assert list(csv.reader(io.StringIO(copied, newline=""), delimiter="\t")) == [[label] for label in labels]
        with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
            clipboard.return_value.text.return_value = copied
            assert table.paste_from_clipboard(window.model.index(0, window.model.NAME))
        assert [window.model.data(window.model.index(r, window.model.NAME), role) for r in range(3)] == labels
    elif case == "sparse-copy":
        name, year = window.model.NAME, window.model.YEAR
        select([(0, year), (2, name)])
        before = cells()
        with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
            table.copy()
        copied = clipboard.return_value.setText.call_args.args[0]
        assert list(csv.reader(io.StringIO(copied), delimiter="\t")) == [["", str(before[0][year])], ["", ""], [str(before[2][name]), ""]]
    elif case == "raw-paste":
        model = window.model
        column = model.RAW_DATA[0]
        assert model.setData(model.index(1, model.INCLUDE_STUDY), QtCore.Qt.CheckState.Unchecked,
                             QtCore.Qt.ItemDataRole.CheckStateRole)
        before = window.workspace.runtime_digest
        with patch.object(QtWidgets.QMessageBox, "warning") as error:
            assert not table.paste_contents(model.index(0, column), [["2"], ["10000"]])
        assert "Events cannot exceed the arm total" in error.call_args.args[2]
        assert window.workspace.runtime_digest == before

        raw_before = model.get_current_raw_data_for_study(1)
        pasted = [["2", "40", "3", "40"], ["not a number", "40", "4", "40"]]
        with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
            clipboard.return_value.text.return_value = "\n".join("\t".join(row) for row in pasted)
            table.setCurrentIndex(model.index(0, column))
            window.action_paste.trigger()
        expected = [[2, 40, 3, 40], [raw_before[0], 40, 4, 40]]

        def verify_pasted_rows():
            model = window.model
            assert [model.get_current_raw_data_for_study(row) for row in range(2)] == expected
            assert model.current_sheet.rows[0].include
            assert model.current_sheet.rows[1].manually_excluded and not model.current_sheet.rows[1].include
            assert model.current_effect == "OR"
            unit = model.current_sheet.rows[0].analysis_unit
            preview = unit.get_effect_for_source("derived_preview", "OR", model.get_current_arm_key())
            assert preview.estimate is not None
            assert math.isclose(preview.estimate, math.log((2 * 37) / (38 * 3)), abs_tol=1e-12)

        verify_pasted_rows()
        window.action_undo.trigger()
        assert window.workspace.runtime_digest == before
        window.action_redo.trigger()
        verify_pasted_rows()
        destination = work / "raw-paste.rcms"
        assert window.save(destination=destination) and window.open(str(destination), raise_on_error=True)
        verify_pasted_rows()
        record("table-raw-paste-reopened", window, pasted=pasted, observed=expected, invalid_paste_rolled_back=True)
    else:
        before = cells()
        dataset = window.model.dataset
        dirty = window.workspace.is_dirty
        with patch.object(QtWidgets.QMessageBox, "warning") as error:
            duplicate = window.model.current_sheet.rows[2]
            assert not table.paste_contents(
                window.model.index(0, window.model.NAME),
                [["Changed", "2000"], [duplicate.label, str(duplicate.year or "")]],
            )
        assert "already exists in row 3" in error.call_args.args[2]
        assert window.model.dataset is dataset
        assert window.workspace.is_dirty == dirty
        assert cells() == before

    record("table-" + case, window, cells=cells())
    if case in ("sorted-paste", "sparse-fill"):
        year = window.model.YEAR
        select([(1, year)])
        assert table.clear_selected_cells()
        expected = cells()
        destination = work / (case + ".rcms")
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(destination), "")):
            assert window.save_as()
        assert window.open(str(destination), raise_on_error=True)
        assert sorted((row[window.model.NAME], row[year]) for row in cells()) == sorted((row[window.model.NAME], row[year]) for row in expected)
        record("table-reopened-" + case, window, project=str(destination), cells=cells())
    window.workspace.mark_saved()


def export_destination_case(view, work, record, kind):
    """Check the final destination using real writers and test-owned files."""
    extension = kind if kind in ("pdf", "docx") else "png"
    selected = work / (kind + "-export.jpg")
    destination = selected.with_suffix("." + extension) if kind in ("pdf", "docx") else Path(str(selected) + ".png")
    sentinel = b"existing export must survive cancellation"
    destination.write_bytes(sentinel)

    def export():
        if kind in ("pdf", "docx"):
            view._export_report()
        elif kind == "regenerated":
            view.save_image_as(view._selected_plot()[0], format="png")
        else:
            from rc_metastudio.results.plot_capabilities import PlotCapability
            from rc_metastudio.results.window import PlotArtifact

            image = QtGui.QPixmap(24, 24)
            image.fill(QtGui.QColor("#336699"))
            artifact = PlotArtifact("Raster", "fixture.png", PlotCapability("forest", False, False, "forest"))
            view.save_image_as(artifact, image, format="png")

    for answer in (QtWidgets.QMessageBox.StandardButton.No, QtWidgets.QMessageBox.StandardButton.Yes):
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(selected), extension)), \
             patch.object(QtWidgets.QMessageBox, "question", return_value=answer) as confirm:
            export()
        assert confirm.call_count == 1
        assert str(destination) in confirm.call_args.args[2]
        assert confirm.call_args.args[-1] == QtWidgets.QMessageBox.StandardButton.No
        if answer == QtWidgets.QMessageBox.StandardButton.No:
            assert destination.read_bytes() == sentinel
            record("export-overwrite-cancelled", view, kind=kind, destination=str(destination))
        else:
            header = b"%PDF" if kind == "pdf" else b"PK" if kind == "docx" else b"\x89PNG\r\n\x1a\n"
            assert destination.read_bytes().startswith(header)
            record("export-overwrite-confirmed", view, kind=kind, destination=str(destination))


def run(app, window, work, root, record, analyze):
    # Copy MIME bytes, not the Qt-owned object invalidated by the first copy.
    saved = QtCore.QMimeData()
    clipboard = app.clipboard()
    original = clipboard.mimeData()
    if original is not None:
        for mime in original.formats():
            saved.setData(mime, original.data(mime))
    try:
        clipboard.setText("RCMS verification clipboard")
        return _run(app, window, work, root, record, analyze)
    finally:
        clipboard.setMimeData(saved)


def _run(app, window, work, root, record, analyze):
    from rc_metastudio import add_new_dialogs, main_wizard, automation
    from PyQt6 import sip

    def close_result(view):
        view.close()
        automation.dispose_qobjects(app, (view,))
        assert sip.isdeleted(view)

    window.showMaximized()
    app.processEvents()
    app.processEvents()
    assert not window.workspace.is_dirty
    assert not window.workspace.is_dirty
    assert "*" not in window.windowTitle()
    record("ux-empty-workspace", window, guidance=window.start_page.accessibleName(), device_pixel_ratio=window.devicePixelRatioF(), logical_size=[window.width(), window.height()])
    for case in ("sorted-paste", "sparse-fill", "quoted-copy", "sparse-copy", "invalid-paste", "raw-paste"):
        table_editing_case(app, window, work, root, record, case)
    assert window.open(str(root / "tests/fixtures/desktop-projects/amino.rcms"), raise_on_error=True)
    year = str(window.model.data(window.model.index(0, window.model.YEAR)))
    assert window.tableView.columnWidth(window.model.YEAR) >= window.tableView.fontMetrics().horizontalAdvance(year) + 8
    lower_column = window.model.OUTCOMES[1]
    lower = str(window.model.data(window.model.index(2, lower_column)))
    assert window.tableView.columnWidth(lower_column) >= window.tableView.fontMetrics().horizontalAdvance(lower) + 8
    from rc_metastudio.analysis.setup_dialog import AnalysisSetupDialog
    window.action_go.trigger()
    app.processEvents()
    setup = next(widget for widget in app.topLevelWidgets() if isinstance(widget, AnalysisSetupDialog) and widget.isVisible())
    assert setup.col1_str_edit.text() == "Study"
    setup.current_param_vals["rm.method"] = "invalid-estimator"
    mouse_click(required(setup.buttonBox.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)), QtCore.Qt.MouseButton.LeftButton)
    app.processEvents()
    assert setup.isVisible()
    assert setup.analysis_error_label.isVisible()
    assert setup.analysis_error_toggle.hasFocus()
    assert "Unknown 'method' specified" in setup.analysis_error_label.text()
    assert setup.analysis_error_details.isHidden()
    mouse_click(setup.analysis_error_toggle, QtCore.Qt.MouseButton.LeftButton)
    assert setup.analysis_error_details.isVisible()
    assert "Unknown 'method' specified" in setup.analysis_error_details.toPlainText()
    app.processEvents()
    details = setup.analysis_error_details
    assert details.height() <= details.fontMetrics().lineSpacing() * 8 + 2 * details.frameWidth() + 8
    viewport = required(setup.content_scroll_area.viewport())
    advanced = QtCore.QRect(setup.advanced_toggle.mapTo(viewport, QtCore.QPoint()), setup.advanced_toggle.size())
    assert viewport.rect().contains(advanced), (viewport.rect(), advanced)
    record("ux-expanded-analysis-error", setup, advanced=advanced.getRect(), details_height=details.height())
    mouse_click(setup.analysis_error_toggle, QtCore.Qt.MouseButton.LeftButton)
    assert not any(isinstance(widget, QtWidgets.QMessageBox) and widget.isVisible() for widget in app.topLevelWidgets())
    record("ux-inline-analysis-error", setup, message=setup.analysis_error_label.text())
    setup.current_param_vals["rm.method"] = "DL"
    mouse_click(required(setup.buttonBox.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)), QtCore.Qt.MouseButton.LeftButton)
    app.processEvents()
    from rc_metastudio.results.window import ResultsWindow
    recovered = next(widget for widget in app.topLevelWidgets() if isinstance(widget, ResultsWindow) and widget.isVisible())
    assert recovered.results.images
    record("ux-analysis-recovered", recovered, plots=dict(recovered.results.display_images), texts=dict(recovered.texts))
    close_result(recovered)
    app.processEvents()
    window.effect_direction_menu.aboutToShow.emit()
    window.effect_direction_menu.actions()[1].trigger()
    view = analyze(app, window, "binary.random")
    for kind in ("pdf", "docx", "raster", "regenerated"):
        export_destination_case(view, work, record, kind)
    assert "clinical failure" in view.results.identity
    assert "Odds ratio" in view.results.identity
    assert view.nav_tree.width() < view.width() / 3, (view.nav_tree.width(), view.width(), view.results_nav_splitter.sizes(), view._restored_splitter_proportions)
    assert not view.report_action.isChecked()
    assert view.content_stack.currentWidget() is view.figure_page
    from xml.etree import ElementTree
    svg = " ".join(ElementTree.parse(next(iter(view.results.display_images.values()))).getroot().itertext())
    nodes = list(ElementTree.parse(next(iter(view.results.display_images.values()))).getroot().iter("{http://www.w3.org/2000/svg}text"))
    directions = [node for node in nodes if "Favours" in "".join(node.itertext())]
    assert len(directions) == 2
    def box(node):
        import re
        x, y = float(node.attrib["x"]), float(node.attrib["y"])
        match = re.search(r"font-size:\s*([\d.]+)", node.attrib["style"])
        assert match is not None
        size = float(match[1])
        width = float(node.attrib["textLength"].removesuffix("px"))
        anchor = node.attrib.get("text-anchor", "start")
        x -= width if anchor == "end" else width / 2 if anchor == "middle" else 0
        return QtCore.QRectF(x, y - size, width, size)
    for node in directions:
        assert "\n" not in "".join(node.itertext())
        assert not any(box(node).intersects(box(other)) for other in nodes if other is not node)
    assert directions[0].attrib["y"] == directions[1].attrib["y"]
    view.showNormal()
    view.resize(1280, 800)
    app.processEvents()
    app.processEvents()
    selected_item = view._selected_plot()[1]
    effective_scale = selected_item.deviceTransform(view.graphics_view.viewportTransform()).m11()
    svg_root = ElementTree.parse(view._selected_plot()[0].display_path()).getroot()
    coordinate_scale = selected_item.boundingRect().width() / float(svg_root.attrib["viewBox"].split()[2])
    study = next(node for node in nodes if "Gonzalez" in "".join(node.itertext()))
    label_pt = box(study).height() * coordinate_scale * effective_scale * 72 / 96
    bounds = box(nodes[0])
    for node in nodes[1:]:
        bounds = bounds.united(box(node))
    coverage = bounds.width() * coordinate_scale * effective_scale / view.graphics_view.viewport().width()
    nav_names = {item.text(0) for item in view.nav_tree.findItems("", QtCore.Qt.MatchFlag.MatchContains | QtCore.Qt.MatchFlag.MatchRecursive)}
    duplicates = [action.text() for toolbar in view.findChildren(QtWidgets.QToolBar) for action in toolbar.actions() if action.text() in nav_names]
    record("slice8b-readability", view, study_label_pt=label_pt, drawn_width_fraction=coverage, duplicate_navigation=duplicates)
    assert not duplicates, duplicates
    assert label_pt >= 9, label_pt
    assert .5 <= coverage <= 1, coverage
    plot_width = selected_item.boundingRect().width() * effective_scale
    assert plot_width <= view.graphics_view.viewport().width(), plot_width
    original_font = app.font()
    larger_font = QtGui.QFont(original_font)
    larger_font.setPointSizeF(original_font.pointSizeF() + 6)
    app.setFont(larger_font)
    app.processEvents()
    app.processEvents()
    large_scale = selected_item.deviceTransform(view.graphics_view.viewportTransform()).m11()
    large_label_pt = box(study).height() * coordinate_scale * large_scale * 72 / 96
    assert large_label_pt >= 9, large_label_pt
    record("large-font-study-readability", view, application_font_pt=app.font().pointSizeF(),
           study_label_pt=large_label_pt, horizontal_scroll_max=view.graphics_view.horizontalScrollBar().maximum())
    app.setFont(original_font)
    app.processEvents()
    app.processEvents()
    original_palette = app.palette()
    for theme, background, text, base in (("light", "#efefef", "#202020", "#ffffff"), ("dark", "#303238", "#f0f0f0", "#25272b")):
        palette = QtGui.QPalette(original_palette)
        for role in (QtGui.QPalette.ColorRole.Window, QtGui.QPalette.ColorRole.Button):
            palette.setColor(role, QtGui.QColor(background))
        for role in (QtGui.QPalette.ColorRole.WindowText, QtGui.QPalette.ColorRole.Text, QtGui.QPalette.ColorRole.ButtonText):
            palette.setColor(role, QtGui.QColor(text))
        palette.setColor(QtGui.QPalette.ColorRole.Base, QtGui.QColor(base))
        palette.setColor(QtGui.QPalette.ColorRole.AlternateBase, QtGui.QColor(background))
        app.setPalette(palette)
        for page in ("forest", "manuscript", "tables"):
            item = next(item for item in view.nav_tree.findItems("", QtCore.Qt.MatchFlag.MatchContains | QtCore.Qt.MatchFlag.MatchRecursive) if item.text(0) == {"forest": "Forest plot", "manuscript": "Text report", "tables": "Data tables"}[page])
            view.nav_tree.setCurrentItem(item)
            app.processEvents()
            app.processEvents()
            if page == "tables":
                table = view.result_table
                assert table.accessibleName() == "Pooled effect"
                assert not table.horizontalScrollBar().isVisible()
                last_row = table.visualRect(table.model().index(table.rowCount() - 1, 0))
                assert table.viewport().rect().contains(last_row), (last_row, table.viewport().rect())
                assert view.table_selector.geometry().bottom() < table.geometry().top()
            record("slice8b-results-" + page + "-" + theme, view)
    app.setPalette(original_palette)
    view.nav_tree.setCurrentItem(next(item for item in view.nav_tree.findItems("Forest plot", QtCore.Qt.MatchFlag.MatchExactly)))
    app.processEvents()


    for arm in window.model.arm_names:
        assert "Favours" in svg and arm in svg
    assert view.result_identity.isVisible()
    assert view._fit_width_active
    for width in (900, 796):
        view.resize(width, 796)
        app.processEvents()
        app.processEvents()
        selected_item = view._selected_plot()[1]
        effective_scale = selected_item.deviceTransform(view.graphics_view.viewportTransform()).m11()
        assert view.zoom_control.value() == round(effective_scale * 100), (view.zoom_control.value(), effective_scale)
    record("slice2d-results-forest", view, effective_scale=effective_scale)
    for item in view.nav_tree.findItems("", QtCore.Qt.MatchFlag.MatchContains | QtCore.Qt.MatchFlag.MatchRecursive):
        assert view.nav_tree.fontMetrics().horizontalAdvance(item.text(0)) + 30 < view.nav_tree.width(), item.text(0)
    view.report_action.trigger()
    app.processEvents()
    assert view.manuscript_text.isVisible()
    view.activateWindow()
    view.manuscript_text.setFocus()
    app.processEvents()
    assert cast(Callable[..., bool], QtTest.QTest.qWaitForWindowActive)(view, 2000)
    assert view.manuscript_text.hasFocus()
    assert view.manuscript_text.find("Model:")
    record("ux-copy-selection-before", view, selection=view.manuscript_text.textCursor().selectedText(), focus=app.focusWidget().objectName(), active=view.isActiveWindow())
    key_click(view.manuscript_text, QtCore.Qt.Key.Key_C, QtCore.Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    record("ux-copy-selection-after", view, selection=view.manuscript_text.textCursor().selectedText(), clipboard=app.clipboard().text(), owns=app.clipboard().ownsClipboard())
    assert app.clipboard().text() == "Model:", repr(app.clipboard().text())
    view.manuscript_text.selectAll()
    key_click(view.manuscript_text, QtCore.Qt.Key.Key_C, QtCore.Qt.KeyboardModifier.ControlModifier)
    copied_report = app.clipboard().text()
    assert copied_report.startswith("Methods\n"), copied_report
    from tests.e2e.report_retention import assert_report
    assert_report(view)
    report_path = work / "analysis.pdf"
    with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(report_path), "")):
        view.export_report_action.trigger()
    assert report_path.read_bytes().startswith(b"%PDF")
    assert str(report_path) in view.statusbar.currentMessage()
    with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=("", "")):
        view.export_report_action.trigger()
    record("ux-readable-report", view, clipboard=app.clipboard().text(), saved=str(report_path))
    assert view.table_selector.count() >= 2
    view.activateWindow()
    view.manuscript_text.setFocus()
    assert cast(Callable[..., bool], QtTest.QTest.qWaitForWindowActive)(view, 2000)
    key_click(view.manuscript_text, QtCore.Qt.Key.Key_T, QtCore.Qt.KeyboardModifier.ControlModifier | QtCore.Qt.KeyboardModifier.ShiftModifier)
    app.processEvents()
    app.processEvents()
    table = view._report_tables[0]
    assert view.result_table.horizontalHeaderItem(0).text() == table.headers[0]
    assert view.result_table.item(0, 0).text() == table.rows[0][0]
    assert view.result_table.isVisible()
    view.result_table.setFocus()
    view.result_table.clearSelection()
    app.processEvents()
    assert view.result_table.hasFocus()
    key_click(view.result_table, QtCore.Qt.Key.Key_C, QtCore.Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    from rc_metastudio.results.formatting import numeric_cell, report_cell
    clipboard_rows = [[report_cell(cell) if numeric_cell(cell) else cell for cell in row] for row in table.rows]
    copied_rows = list(csv.reader(app.clipboard().text().splitlines(), delimiter="\t"))
    assert copied_rows == [list(table.headers), *clipboard_rows], (copied_rows[:4], clipboard_rows[:3])
    csv_path = work / "model-results.csv"
    with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(csv_path), "CSV")):
        view.export_table_action.trigger()
    with csv_path.open(encoding="utf-8-sig", newline="") as exported:
        assert list(csv.reader(exported)) == [list(table.headers), *map(list, table.rows)]
    record("ux-native-result-table", view, title=table.title, headers=table.headers,
           rows=table.rows, csv=str(csv_path))
    view.report_action.trigger()
    view.zoom_control.setValue(200)
    app.processEvents()
    assert view.manuscript_text.font().pointSizeF() >= 22
    assert not view.fit_width_action.isEnabled()
    text_zoom = view.zoom_control.value()
    view.report_action.trigger()
    app.processEvents()
    assert view.fit_width_action.isEnabled()
    view.zoom_control.setValue(125)
    view.report_action.trigger()
    app.processEvents()
    assert view.zoom_control.value() == text_zoom
    assert view.manuscript_text.font().pointSizeF() >= 22
    assert view.graphics_view.transform().m11() == 1.25
    record("ux-independent-view-zoom", view, report_zoom=text_zoom,
           report_font=view.manuscript_text.font().pointSizeF(), figure_zoom=125)
    view.zoom_control.setValue(100)
    plot_item = next(item for item in view._svg_plot_items)
    nav = next(item for item in view.nav_tree.findItems("Forest plot", QtCore.Qt.MatchFlag.MatchExactly))
    mouse_click(view.nav_tree.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=view.nav_tree.visualItemRect(nav).center())
    app.processEvents()
    assert view.export_plot_action.isEnabled()
    assert not view.manuscript_text.isVisible()
    artifact = view._selected_plot()[0]
    saved_params = view.plot_service.load_params(artifact.params_path)
    assert saved_params["fp_col1_str"] == "Study", saved_params
    view.fit_width_action.trigger()
    app.processEvents()
    assert plot_item.sceneBoundingRect().width() <= view.graphics_view.viewport().width()
    plot_path = work / "toolbar-forest.pdf"
    with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(plot_path), "PDF")):
        from rc_metastudio.results.plot_export import PlotExportDialog
        def accept_export():
            dialog = app.activeModalWidget()
            if not isinstance(dialog, PlotExportDialog):
                QtCore.QTimer.singleShot(10, accept_export)
                return
            dialog.format_control.setCurrentIndex(dialog.format_control.findData('pdf'))
            record('plot-export-options', dialog, dimensions=dialog.dimensions())
            dialog.accept()
        view.activateWindow()
        view.nav_tree.setFocus()
        app.processEvents()
        QtCore.QTimer.singleShot(0, accept_export)
        key_click(view.nav_tree, QtCore.Qt.Key.Key_E, QtCore.Qt.KeyboardModifier.ControlModifier | QtCore.Qt.KeyboardModifier.ShiftModifier)
    assert plot_path.read_bytes().startswith(b"%PDF")
    assert str(plot_path) in view.statusbar.currentMessage()
    view.zoom_control.setValue(125)
    app.processEvents()
    assert view.graphics_view.transform().m11() == 1.25
    view.graphics_view.horizontalScrollBar().setValue(view.graphics_view.horizontalScrollBar().maximum())
    view.fit_width_action.trigger()
    app.processEvents()
    plot_rect = view.graphics_view.mapFromScene(plot_item.sceneBoundingRect()).boundingRect()
    assert plot_rect.left() >= 0 and plot_rect.right() < view.graphics_view.viewport().width(), plot_rect
    assert view.graphics_view.horizontalScrollBar().value() == 0
    record("ux-plot-toolbar", view, saved=str(plot_path), zoom=view.zoom_control.value(), plot_bounds=[plot_rect.left(), plot_rect.right()], viewport_width=view.graphics_view.viewport().width())
    record("slice2c-results-forest", view)
    close_result(view)
    for direction in ("", "below", "above"):
        window._populate_effect_direction()
        action = window.effect_direction_menu.actions()[("", "below", "above").index(direction)]
        action.trigger()
        window.action_swap_arms.trigger()
        swapped = analyze(app, window, "binary.random")
        svg = ElementTree.parse(next(iter(swapped.results.display_images.values()))).getroot()
        labels = {node.text: float(node.attrib["x"]) for node in svg.iter("{http://www.w3.org/2000/svg}text")
                  if (node.text or "").startswith("Favours ")}
        below, above = window.model.current_sheet.effect_direction_arms()
        if not direction:
            assert not labels
        else:
            assert labels[f"Favours {below}"] < labels[f"Favours {above}"]
        record("effect-direction-swapped", swapped, direction=direction, labels=labels)
        close_result(swapped)
        window.action_swap_arms.trigger()

    original_palette = app.palette()
    dark_palette = QtGui.QPalette(original_palette)
    dark_palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor("#202020"))
    app.setPalette(dark_palette)
    dark_wizard = main_wizard.MainWizard()
    def luminance(colour):
        channels = [colour.redF(), colour.greenF(), colour.blueF()]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return sum(c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    for page_id in dark_wizard.pageIds():
        palette = required(dark_wizard.page(page_id)).palette()
        link = luminance(palette.color(QtGui.QPalette.ColorRole.Link))
        background = luminance(palette.color(QtGui.QPalette.ColorRole.Window))
        assert (max(link, background) + 0.05) / (min(link, background) + 0.05) >= 4.5
    dark_wizard.close()
    app.setPalette(original_palette)

    wizard = main_wizard.MainWizard(path="csv_import")
    wizard.set_dataset_info({"arms": "two", "data_type": "binary", "sub_type": "proportions", "effect": "OR", "metric_choices": [], "name": "Mapped mortality"})
    name_page = wizard.page(main_wizard.Page_OutcomeName)
    assert isinstance(name_page, main_wizard.OutcomeNamePage)
    name_page.outcome_name_LineEdit.setText("Mapped mortality")
    wizard.setStartId(main_wizard.Page_CsvImport)
    wizard.restart()
    wizard.show()
    app.processEvents()
    page = wizard.currentPage()
    assert isinstance(page, main_wizard.CsvImportPage)
    cast(Callable[[int], None], QtTest.QTest.qWait)(100)
    scrollbar = required(page.pageScrollArea.verticalScrollBar())
    assert scrollbar.value() == 0
    assert page.instructions.mapTo(page, QtCore.QPoint()).y() >= 0
    scrollbar.setValue(scrollbar.maximum())
    assert page.instructions.visibleRegion().boundingRect().height() == page.instructions.height()
    scrollbar.setValue(0)
    record("ux-csv-page-entry", wizard, scroll=scrollbar.value())
    source = work / "mapped.csv"
    source.write_text('Citation,Year,A events,A total,B events,B total,OR,Lower,Upper,Dose\n"Alpha, München",2020,1,10,2,12,,,,5\nBeta,2021,3,11,4,13,,,,7\n', encoding="utf-8")
    with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(source), "")):
        mouse_click(page.select_file_btn, QtCore.Qt.MouseButton.LeftButton)
    assert not page.isComplete()
    assert "study name" in page.import_status.text().casefold()
    record("ux-csv-invalid", wizard, message=page.import_status.text())
    for control, index in zip(page.mapping_controls, range(9)):
        control.setCurrentIndex(control.findData(index))
    assert page.isComplete()
    assert page.preview_table.rowCount() == 2
    page.mapping_controls[1].setCurrentIndex(0)
    assert not page.isComplete()
    assert "Year" in page.import_status.text()
    assert not required(wizard.button(QtWidgets.QWizard.WizardButton.FinishButton)).isEnabled()
    assert page.csv_data() is None
    assert page.file_path == str(source)
    record("ux-csv-cleared-required", wizard, message=page.import_status.text(), selected_file=page.file_path)
    page.mapping_controls[1].setCurrentIndex(page.mapping_controls[1].findData(1))
    page.mapping_controls[1].setCurrentIndex(page.mapping_controls[1].findData(0))
    assert not page.isComplete()
    assert "different file column" in page.import_status.text()
    page.mapping_controls[1].setCurrentIndex(page.mapping_controls[1].findData(1))
    assert page.isComplete()
    template = work / "template.csv"
    with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(template), "")):
        mouse_click(page.template_btn, QtCore.Qt.MouseButton.LeftButton)
    with template.open(encoding="utf-8-sig", newline="") as stream:
        assert next(csv.reader(stream)) == page.required_header_labels
    record("ux-csv-mapped", wizard, headers=page.headers, template=str(template))
    with template.open("a", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerow(["Exact headers", 2022, 1, 10, 2, 12, "", "", ""])
    with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(template), "")):
        mouse_click(page.select_file_btn, QtCore.Qt.MouseButton.LeftButton)
    assert page.isComplete()
    page.mapping_controls[1].setCurrentIndex(0)
    assert not page.isComplete()
    assert page.preview_table.rowCount() == 1
    assert required(page.preview_table.item(0, 0)).text() == "Exact headers"
    assert page.csv_data() is None
    assert "Year" in page.import_status.text()
    record("ux-csv-cleared-exact-headers", wizard, message=page.import_status.text())
    page.mapping_controls[1].setCurrentIndex(page.mapping_controls[1].findData(1))
    assert page.isComplete()
    assert required(page.preview_table.item(0, 0)).text() == "Exact headers"
    with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(source), "")):
        mouse_click(page.select_file_btn, QtCore.Qt.MouseButton.LeftButton)
    assert not page.isComplete()
    for control, index in zip(page.mapping_controls, range(9)):
        control.setCurrentIndex(control.findData(index))
    assert page.isComplete()
    record("ux-csv-recovered", wizard, headers=page.headers, rows=page.preview_table.rowCount())
    window._handle_wizard_results(wizard.get_results())
    wizard.close()
    assert window.model.current_sheet.rows[0].label == "Alpha, München"
    assert window.model.current_sheet.rows[1].covariate_values[next(c["id"] for c in window.model.current_sheet.covariates if c["name"] == "Dose")] == 7.0
    assert window.model.get_current_raw_data_for_study(0) == [1, 10, 2, 12]
    from rc_metastudio.project.adapter import dataset_to_project
    mapped_project = dataset_to_project(window.model.dataset)
    assert window.save(destination=work / "mapped.rcms")
    assert window.open(window.workspace.path, raise_on_error=True)
    assert dataset_to_project(window.model.dataset) == mapped_project, "mapped project changed after reopening"
    analyze(app, window, "binary.random").close()
    for column, value in ((window.model.RAW_DATA[1], 10000), (window.model.RAW_DATA[3], 10000), (window.model.RAW_DATA[0], 1), (window.model.RAW_DATA[2], 5000)):
        assert window.model.setData(window.model.index(0, column), value)
    estimate = str(window.model.data(window.model.index(0, window.model.OUTCOMES[0])))
    assert estimate == "0.00010"
    stored_estimate = float(window.model.data(window.model.index(0, window.model.OUTCOMES[0]), QtCore.Qt.ItemDataRole.EditRole))
    assert 0 < stored_estimate < .001
    assert abs(stored_estimate - 1 / 9999) < 1e-6
    record("ux-small-ratio", window, raw=[1, 10000, 5000, 10000], displayed_estimate=estimate)

    form = add_new_dialogs.AddCovariateDialog(window, existing_names=[c["name"] for c in window.model.current_sheet.covariates])
    form.show()
    app.processEvents()
    button = required(form.buttonBox.button(QtWidgets.QDialogButtonBox.StandardButton.Ok))
    assert not button.isEnabled()
    form.covariate_name_le.setText("Dose")
    mouse_click(button, QtCore.Qt.MouseButton.LeftButton)
    assert form.isVisible()
    assert form.error_label.text()
    if app.platformName() in {"windows", "xcb", "cocoa"}:
        wait(250)
    assert form.rect().contains(button.mapTo(form, button.rect().bottomRight()))
    assert form.rect().contains(form.error_label.mapTo(form, form.error_label.rect().bottomRight()))
    record("ux-covariate-error", form, error=form.error_label.text())
    form.covariate_name_le.setText("Region")
    mouse_click(button, QtCore.Qt.MouseButton.LeftButton)
    assert form.result() == QtWidgets.QDialog.DialogCode.Accepted.value
    record("ux-mapped-reopened", window, project=str(window.workspace.path))

    import sys
    sys.path.insert(0, str(root / '.agents/skills/verify-rcms/scripts'))
    from tests.e2e.dialog_interaction import modal
    from analysis_matrix import run as matrix
    from rc_metastudio.results.plot_editor import EditPlotDialog
    window.workspace.mark_saved()
    assert window.open(str(root / 'tests/fixtures/desktop-projects/continuous.rcms'), raise_on_error=True)
    window.effect_direction_menu.aboutToShow.emit()
    window.effect_direction_menu.actions()[1].trigger()
    continuous = analyze(app, window, 'continuous.random')
    def forest_nodes(result):
        artifact = result._selected_plot()[0]
        return list(ElementTree.parse(artifact.display_path()).getroot().iter('{http://www.w3.org/2000/svg}text'))
    continuous_nodes = forest_nodes(continuous)
    direction_nodes = [n for n in continuous_nodes if 'Favours' in ''.join(n.itertext())]
    assert len(direction_nodes) == 2
    direction_lines = []
    for node, arm in zip(direction_nodes, window.model.arm_names, strict=True):
        expected = 'Favours ' + arm
        observed = ''.join(node.itertext())
        assert observed == expected, (observed, expected)
        direction_lines.append(observed)
    record('continuous-favours-whole-words', continuous, directions=direction_lines)
    close_result(continuous)
    window.workspace.mark_saved()
    assert window.open(str(root / 'tests/fixtures/desktop-projects/amino.rcms'), raise_on_error=True)
    bmj = analyze(app, window, 'binary.random')
    def bmj_style(dialog):
        dialog.style_cbo.setCurrentText('BMJ')
        mouse_click(required(dialog.buttonBox.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)), QtCore.Qt.MouseButton.LeftButton)
    modal(app, EditPlotDialog, bmj_style, bmj.edit_plot_action.trigger)
    bmj_nodes = forest_nodes(bmj)
    study_nodes = [n for n in bmj_nodes if any(row.label in ''.join(n.itertext()) for row in window.model.current_sheet.rows if row.label)]
    assert len(study_nodes) >= 19, len(study_nodes)
    left, right = min(box(n).left() for n in study_nodes), max(box(n).right() for n in study_nodes)
    top, bottom = min(box(n).top() for n in study_nodes), max(box(n).bottom() for n in study_nodes)
    column_nodes = [n for n in bmj_nodes if box(n).left() < right and box(n).right() > left and top <= box(n).top() <= bottom]
    for index, node in enumerate(column_nodes):
        for other in column_nodes[index + 1:]:
            assert not box(node).intersects(box(other)), (''.join(node.itertext()), ''.join(other.itertext()))
    record('bmj-study-column-no-overlap', bmj, labels=[''.join(n.itertext()) for n in column_nodes])
    close_result(bmj)
    window.workspace.mark_saved()
    subgroup = matrix(app, window, 'analysis-amino-binary-subgroup', record, keep_results=True)
    tables_item = next(item for item in subgroup.nav_tree.findItems('Data tables', QtCore.Qt.MatchFlag.MatchExactly | QtCore.Qt.MatchFlag.MatchRecursive))
    subgroup.nav_tree.setCurrentItem(tables_item)
    app.processEvents()
    for index in range(subgroup.table_selector.count()):
        subgroup.table_selector.setCurrentIndex(index)
        app.processEvents()
        table = subgroup.result_table
        header = table.horizontalHeader()
        for column in range(table.columnCount()):
            text = required(table.horizontalHeaderItem(column)).text()
            assert header.sectionSize(column) >= max(header.fontMetrics().horizontalAdvance(line) for line in text.splitlines()) + 8, (text, header.sectionSize(column))
        record('subgroup-table-headers-unclipped', subgroup, title=subgroup.table_selector.currentText(), widths=[header.sectionSize(c) for c in range(table.columnCount())])
    subgroup.showNormal()
    table = subgroup.result_table
    font = QtGui.QFont(table.font())
    font.setPointSizeF(font.pointSizeF() * 1.5)
    font.setStretch(140)
    table.setFont(font)
    for index in range(subgroup.table_selector.count()):
        subgroup.table_selector.setCurrentIndex(index)
        header = required(table.horizontalHeader())
        minimums = []
        for column in range(table.columnCount()):
            texts = [required(table.horizontalHeaderItem(column)).text()]
            widths = [header.fontMetrics().horizontalAdvance(line) + 8 for line in texts[0].splitlines()]
            for row in range(table.rowCount()):
                item = required(table.item(row, column))
                cell_font = item.data(QtCore.Qt.ItemDataRole.FontRole) or table.font()
                widths.extend(QtGui.QFontMetrics(cell_font).horizontalAdvance(line) + 8 for line in item.text().splitlines())
            minimums.append(max(widths))
        table.setFixedWidth(160)
        app.processEvents()
        for column, minimum in enumerate(minimums):
            assert header.sectionSize(column) >= minimum, (index, column, header.sectionSize(column), minimum)
        record('table-wide-font-narrow-viewport', subgroup, title=subgroup.table_selector.currentText(),
               font=font.toString(), minimums=minimums, widths=[header.sectionSize(c) for c in range(table.columnCount())])
        table.setMinimumWidth(0)
        table.setMaximumWidth(16777215)
        subgroup.resize(max(1280, sum(minimums) + 700), 800)
        app.processEvents()
        before = [header.sectionSize(c) for c in range(table.columnCount())]
        for size, minimum in zip(before, minimums):
            assert size >= minimum, (index, size, minimum)
        viewport_before = required(table.viewport()).width()
        subgroup.resize(subgroup.width() + table.columnCount() * 24, subgroup.height())
        app.processEvents()
        after = [header.sectionSize(c) for c in range(table.columnCount())]
        assert after == before, (before, after)
        record('table-wide-font-content-widths', subgroup, title=subgroup.table_selector.currentText(),
               font=font.toString(), minimums=minimums, before=before, after=after,
               viewport_before=viewport_before, viewport_after=required(table.viewport()).width())
    close_result(subgroup)


def workspace_safety_case(app, window, work, root, record, case):
    """Workspace-02 proofs use disposable projects and real Qt transactions."""
    import os
    from rc_metastudio import automation, main_window
    from rc_metastudio.importing.field_plan import ImportFieldPlan
    from rc_metastudio.importing.tabular import CsvImportResult

    csv_plan = ImportFieldPlan.for_sheet(0, "proportions", ("Group 1", "Group 2"), "OR", single_arm=False)
    from rc_metastudio.workspace.table_model import DatasetTableModel
    source = work / 'source.rcms'
    source.write_bytes((root / 'tests/fixtures/desktop-projects/amino.rcms').read_bytes())
    original = source.read_bytes()
    assert window.open(str(source), raise_on_error=True)
    model = window.model
    if case in ('duplicate', 'placeholder', 'notifications'):
        if case == 'duplicate':
            before = window.workspace.runtime_digest
            studies = model.current_sheet.rows
            rows = len(studies)
            existing = studies[0]
            same_year = next(index for index, study in enumerate(studies[1:], 1)
                             if study.year == existing.year)
            def acknowledge():
                for widget in app.topLevelWidgets():
                    if isinstance(widget, QtWidgets.QMessageBox):
                        widget.accept()
            QtCore.QTimer.singleShot(0, acknowledge)
            assert not model.setData(model.index(same_year, model.NAME), existing.label)
            assert len(model.current_sheet.rows) == rows
            assert window.workspace.runtime_digest == before
            assert not window.workspace.is_dirty and not window.workspace.can_undo
        elif case == 'placeholder':
            candidate = DatasetTableModel(copy.deepcopy(model.dataset), add_blank_study=True)
            later = len(candidate._display_studies) + 3
            assert candidate.setData(candidate.index(later, candidate.NAME), 'Auto-blank later row')
            row = len(model._display_studies) + 3
            assert model.setData(model.index(row, model.NAME), 'Later placeholder')
            assert model.data(model.index(row, model.NAME)) == 'Later placeholder'
            window.undo()
            assert all(r.label != 'Later placeholder' for r in window.model.current_sheet.rows)
            window.redo()
            assert any(r.label == 'Later placeholder' for r in window.model.current_sheet.rows)
        else:
            candidate = DatasetTableModel(copy.deepcopy(model.dataset), add_blank_study=True)
            observed = []
            candidate.rowsAboutToBeInserted.connect(lambda parent, first, last: observed.append(('before', candidate.rowCount(), first, last)))
            candidate.rowsInserted.connect(lambda parent, first, last: observed.append(('after', candidate.rowCount(), first, last)))
            from PyQt6.QtCore import QPersistentModelIndex
            persistent = QPersistentModelIndex(candidate.index(0, candidate.NAME))
            old_count = candidate.rowCount()
            assert candidate.setData(candidate.index(len(candidate.current_sheet.rows), candidate.NAME), 'New study')
            assert observed == [('before', old_count, old_count, old_count), ('after', old_count + 1, old_count, old_count)]
            assert persistent.data() == model.current_sheet.rows[0].label
    elif case == 'metric':
        old = model.current_effect
        metric_action(window.menuMetric, "RR").trigger()
        assert window.model.current_effect == 'RR'
        assert window.workspace.can_undo and window.workspace.is_dirty
        assert '*' in window.windowTitle()
        window.undo()
        assert window.model.current_effect == old and not window.workspace.is_dirty
        window.redo()
        assert window.model.current_effect == 'RR'
        destination = work / 'metric.rcms'
        assert window.save(destination=destination) is True
        assert window.open(str(destination), raise_on_error=True)
        assert window.model.current_effect == 'RR'
    elif case in ('csv', 'csv-failure'):
        payload = {'path': 'csv_import', 'outcome_info': {'arms': 'two', 'data_type': 'binary', 'sub_type': 'proportions', 'effect': 'OR', 'name': 'Imported'}, 'csv_plan': csv_plan, 'csv_data': CsvImportResult((), (('Imported study', '2020', '1', '10', '2', '20'),), (), (), ())}
        if case == 'csv-failure':
            from rc_metastudio.workspace.columns import RawCell
            from rc_metastudio.workspace.editing import WorkspaceEditingService
            before = window.workspace.runtime_digest
            write = WorkspaceEditingService.apply_edit
            def fail(self, dataset, row, field, context, value, **kwargs):
                if field == RawCell(0):
                    assert isinstance(app.activeModalWidget(), main_window.ImportProgressDialog)
                    raise OSError('controlled write failure after name/year')
                return write(self, dataset, row, field, context, value, **kwargs)
            with patch.object(WorkspaceEditingService, 'apply_edit', fail):
                try:
                    window._handle_wizard_results(payload)
                except OSError:
                    pass
                else:
                    raise AssertionError('write failure did not propagate')
            assert window.workspace.runtime_digest == before
            assert window.workspace.path == source
            assert not window.workspace.is_dirty and not window.workspace.can_undo
            assert app.activeModalWidget() is None
            assert window.model is model
        else:
            window._handle_wizard_results(payload)
            assert window.workspace.path is None
            window.undo()
            assert [r.label for r in window.model.current_sheet.rows] == [r.label for r in model.current_sheet.rows]
            assert window.workspace.path is None
            window.redo()
            assert window.model.current_sheet.rows[0].label == 'Imported study'
            with patch.object(main_window.QFileDialog, 'getSaveFileName', return_value=('', '')):
                assert window.save() is None
            assert window.workspace.is_dirty and source.read_bytes() == original
            destination = work / 'imported.rcms'
            with patch.object(main_window.QFileDialog, 'getSaveFileName', return_value=(str(destination), '')):
                assert window.save() is True
            assert window.open(str(destination), raise_on_error=True)
            assert window.model.current_sheet.rows[0].label == 'Imported study'
            assert window.model.current_sheet.rows[0].analysis_unit.get_raw_data_for_arms(window.model.arm_names) == [1.0, 10.0, 2.0, 20.0]
    elif case == 'progress':
        dialog = main_window.ImportProgressDialog(window)
        dialog.show()
        app.processEvents()
        assert dialog.isModal()
        key_click(dialog, QtCore.Qt.Key.Key_Escape)
        assert dialog.isVisible() and dialog.isModal()
        assert not dialog.close()
        assert dialog.isVisible()
        labels = ' '.join(label.text() for label in dialog.findChildren(QtWidgets.QLabel))
        assert 'Importing' in labels and 'Fitting' not in labels
        dialog.hide()
        during_writes = []
        def attempt_dismissal():
            active = app.activeModalWidget()
            assert isinstance(active, main_window.ImportProgressDialog)
            assert window.model is model
            key_click(active, QtCore.Qt.Key.Key_Escape)
            during_writes.append((active.close(), active.isVisible(), active.isModal()))
        QtCore.QTimer.singleShot(0, attempt_dismissal)
        window._handle_wizard_results({
            "path": "csv_import",
            "outcome_info": {"data_type": "binary", "sub_type": "proportions", "effect": "OR", "name": "Imported"},
            "csv_plan": csv_plan,
            "csv_data": CsvImportResult((), (("Progress study", "2022", "2", "10", "3", "20"),), (), (), ()),
        })
        assert during_writes == [(False, True, True)]
        assert window.model.current_sheet.rows[0].label == 'Progress study'
        assert window.model.current_sheet.rows[0].year == 2022
    elif case.startswith('alias-'):
        alias = work / 'alias.rcms'
        if case == 'alias-hardlink':
            os.link(source, alias)
        else:
            alias = source.parent / '.' / source.name
        destination = work / 'saved.rcms'
        destination.write_bytes(original)
        try:
            if case == 'alias-destination':
                automation.start_package_edit_save(str(destination), str(source), str(destination), 'name', 'Changed')
            else:
                automation.start_package_open_report(str(alias), str(source))
        except ValueError:
            pass
        else:
            raise AssertionError('aliased output was accepted')
        assert source.read_bytes() == original and destination.read_bytes() == original
    else:
        raise AssertionError(case)
    assert source.read_bytes() == original
    record('Workspace safety: ' + case, window)
