"""Start-page, menu, palette and report-navigation workflows."""

import traceback
from unittest.mock import patch
from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtTest import QTest
from tests.python.gui.qt_test_support import mouse_click, mouse_release, key_click, required, wait
from tests.e2e.keyboard_navigation import keyboard_dialog_pages, keyboard_traversal


def run(app, window, work, root, record, analyze):
    from rc_metastudio import main_wizard, settings
    from tests.e2e.dialog_interaction import modal

    window.start()
    app.processEvents()
    original_size = window.size()
    card_heights = []
    for height in (480, 700):
        window.resize(800, height)
        app.processEvents()
        cards = window.start_page.findChildren(QtWidgets.QGroupBox)
        for card in cards:
            for label in card.findChildren(QtWidgets.QLabel):
                assert label.height() >= label.heightForWidth(label.width()), ("clipped start description", label.text(), label.size(), label.heightForWidth(label.width()), card.hasHeightForWidth())
        card_heights.append([card.height() for card in cards])
        record('review1-start-height-' + str(height), window)
    assert card_heights[0] == card_heights[1], ("start cards stretched vertically", card_heights)
    window.resize(original_size)
    app.processEvents()
    record('review1-start-before-check', window)
    assert window.start_page.isVisible() and not window.tableView.isVisible()
    assert not app.activeModalWidget()
    assert not window.workspace.is_dirty
    missing = work / 'missing project.rcms'
    present = work / 'projects' / ('a long path for evidence ' * 3).rstrip() / 'amino.rcms'
    present.parent.mkdir(parents=True)
    present.write_bytes((root / 'tests/fixtures/desktop-projects/amino.rcms').read_bytes())
    settings.add_file_to_recent_files(str(missing))
    settings.add_file_to_recent_files(str(present))
    window.populate_open_recent_menu()
    app.processEvents()
    entries = window.start_page.recent_projects.findChildren(QtWidgets.QPushButton)
    assert len(entries) == 4
    assert any(not button.isEnabled() and 'Missing file' in button.toolTip() for button in entries)
    paths = [label for label in window.start_page.recent_projects.findChildren(QtWidgets.QLabel) if label.toolTip() == str(present)]
    assert len(paths) == 1 and paths[0].accessibleName() == str(present)
    assert "…" in paths[0].text(), (paths[0].text(), paths[0].width(), paths[0].font().toString())
    name_button = next(button for button in entries if button.text() == present.name)
    assert abs(name_button.geometry().center().y() - paths[0].geometry().center().y()) <= 2
    remove = next(button for button in entries if button.text() == "Remove from list")
    window.start_page.ensureWidgetVisible(remove)
    record('round5-recent-missing', window, missing=str(missing))
    mouse_click(remove, QtCore.Qt.MouseButton.LeftButton)
    assert str(missing) not in settings.get_recent_files()
    settings.add_file_to_recent_files(str(missing))
    window.populate_open_recent_menu()
    locate = next(button for button in window.start_page.recent_projects.findChildren(QtWidgets.QPushButton) if button.text() == "Locate…")
    with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=('', '')):
        mouse_click(locate, QtCore.Qt.MouseButton.LeftButton)
    assert str(missing) in settings.get_recent_files()
    relocated = work / 'relocated.rcms'
    relocated.write_bytes(present.read_bytes())
    with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(relocated), '')):
        mouse_click(locate, QtCore.Qt.MouseButton.LeftButton)
    assert str(missing) not in settings.get_recent_files()
    assert str(relocated) in settings.get_recent_files()
    restored = work / 'restored-in-place.rcms'
    settings.add_file_to_recent_files(str(restored))
    window.populate_open_recent_menu()
    locate_restored = next(button for button in window.start_page.recent_projects.findChildren(QtWidgets.QPushButton) if button.text() == "Locate…")
    restored.write_bytes(present.read_bytes())
    window.start_page.ensureWidgetVisible(locate_restored)
    with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(restored), '')):
        mouse_click(locate_restored, QtCore.Qt.MouseButton.LeftButton)
    assert str(restored) in settings.get_recent_files(), "restoring a recent project in place removed its entry"
    window.start_page.verticalScrollBar().setValue(0)
    record('round5-recent-recovered', window, recent=settings.get_recent_files())
    entries = window.start_page.recent_projects.findChildren(QtWidgets.QPushButton)
    window.showNormal()
    window.resize(1000, 720)
    app.processEvents()
    record('review1-start-recents', window, present=str(present), missing=str(missing))
    original_palette = app.palette()
    for name, background, text, base in [('light', '#efefef', '#202020', '#ffffff'), ('dark', '#303238', '#f0f0f0', '#25272b')]:
        palette = QtGui.QPalette(original_palette)
        for role in (QtGui.QPalette.ColorRole.Window, QtGui.QPalette.ColorRole.Button):
            palette.setColor(role, QtGui.QColor(background))
        for role in (QtGui.QPalette.ColorRole.WindowText, QtGui.QPalette.ColorRole.Text, QtGui.QPalette.ColorRole.ButtonText):
            palette.setColor(role, QtGui.QColor(text))
        palette.setColor(QtGui.QPalette.ColorRole.Base, QtGui.QColor(base))
        palette.setColor(QtGui.QPalette.ColorRole.AlternateBase, QtGui.QColor(background))
        app.setPalette(palette)
        app.processEvents()
        record('review1-start-' + name, window)
    app.setPalette(original_palette)
    for button, expected in [(window.start_page.create_button, 'new_dataset'), (window.start_page.import_button, 'csv_import')]:
        def cancel(wizard):
            assert wizard.get_wizard_path() == expected
            if app.platformName() in {'windows', 'xcb', 'cocoa'}:
                wait(250)
            record('review1-start-wizard-' + expected, wizard)
            wizard.reject()
        import_file = work / "review-import.csv"
        import_file.write_text("Study Name,Year,Intervention events,Intervention total,Control events,Control total\nStudy,2020,5,20,8,20\n")
        with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(import_file), '')):
            modal(app, main_wizard.MainWizard, cancel, lambda: mouse_click(button, QtCore.Qt.MouseButton.LeftButton))
        assert window.start_page.isVisible() and not window.workspace.is_dirty
    with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=('', '')):
        mouse_click(window.start_page.open_button, QtCore.Qt.MouseButton.LeftButton)
    assert window.start_page.isVisible()
    present_button = next(button for button in entries if button.text() == present.name)
    mouse_click(present_button, QtCore.Qt.MouseButton.LeftButton)
    app.processEvents()
    assert window.tableView.isVisible() and not window.start_page.isVisible()
    assert window.workspace.path == present
    assert window.confidence_button.text() == '95% CI…'
    assert window.confidence_button.isVisible()
    from rc_metastudio.confidence_level_dialog import ConfidenceLevelDialog
    def change_confidence(dialog):
        dialog.confidence_level_spinbox.setValue(90)
        record('polish-confidence-dialog', dialog)
        mouse_click(dialog.button_box.button(QtWidgets.QDialogButtonBox.StandardButton.Ok), QtCore.Qt.MouseButton.LeftButton)
    modal(app, ConfidenceLevelDialog, change_confidence, lambda: mouse_click(window.confidence_button, QtCore.Qt.MouseButton.LeftButton))
    assert window.model.get_confidence_level() == 90
    assert window.confidence_button.text() == '90% CI…'
    window.action_undo.trigger()
    assert window.confidence_button.text() == '95% CI…'
    assert window.sheet_strip.tabs.count() == len(window.model.dataset.sheets)
    for index, sheet in enumerate(window.model.dataset.sheets):
        window.sheet_strip.tabs.setCurrentIndex(index)
        app.processEvents()
        assert window.model.current_sheet.id == sheet.id
    window.sheet_strip.tabs.setCurrentIndex(0)
    include = window.model.index(0, window.model.INCLUDE_STUDY)
    table = window.tableView
    table.setCurrentIndex(include)
    table.setFocus()
    checked = window.model.data(include, QtCore.Qt.ItemDataRole.CheckStateRole)
    key_click(table, QtCore.Qt.Key.Key_Space)
    assert window.model.data(include, QtCore.Qt.ItemDataRole.CheckStateRole) != checked
    window.action_undo.trigger()
    include = window.model.index(0, window.model.INCLUDE_STUDY)
    assert window.model.data(include, QtCore.Qt.ItemDataRole.CheckStateRole) == checked
    mouse_click(table.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=table.visualRect(include).center())
    assert window.model.data(window.model.index(0, window.model.INCLUDE_STUDY), QtCore.Qt.ItemDataRole.CheckStateRole) != checked
    window.action_undo.trigger()
    window.showMaximized()
    for name, scheme in [('light', QtCore.Qt.ColorScheme.Light), ('dark', QtCore.Qt.ColorScheme.Dark)]:
        app.styleHints().setColorScheme(scheme)
        palette = QtGui.QPalette(original_palette)
        for role in (QtGui.QPalette.ColorRole.Window, QtGui.QPalette.ColorRole.Button):
            palette.setColor(role, QtGui.QColor('#efefef' if name == 'light' else '#303238'))
        for role in (QtGui.QPalette.ColorRole.WindowText, QtGui.QPalette.ColorRole.Text, QtGui.QPalette.ColorRole.ButtonText):
            palette.setColor(role, QtGui.QColor('#202020' if name == 'light' else '#f0f0f0'))
        palette.setColor(QtGui.QPalette.ColorRole.Base, QtGui.QColor('#ffffff' if name == 'light' else '#25272b'))
        palette.setColor(QtGui.QPalette.ColorRole.AlternateBase, QtGui.QColor('#efefef' if name == 'light' else '#303238'))
        app.setPalette(palette)
        app.processEvents()
        header = table.horizontalHeader()
        expected_light = name == 'light'
        assert (header.palette().color(QtGui.QPalette.ColorRole.Button).lightness() > 128) == expected_light
        for control in (window.menu_bar, window.analysis_button, window.confidence_button, header):
            palette = control.palette()
            foreground = palette.color(QtGui.QPalette.ColorRole.ButtonText if isinstance(control, QtWidgets.QAbstractButton) else QtGui.QPalette.ColorRole.WindowText)
            background = palette.color(QtGui.QPalette.ColorRole.Window)
            assert abs(foreground.lightness() - background.lightness()) > 100, (name, control.objectName(), foreground.name(), background.name())
        table.clearSelection()
        table.setFocus()
        window.raise_()
        window.activateWindow()
        wait(200)
        QTest.mouseMove(window.sheet_strip.tabs, window.sheet_strip.tabs.tabRect(1).center())
        wait(150)
        tabs = window.sheet_strip.tabs
        tab_right = tabs.mapTo(window.sheet_strip, tabs.tabRect(tabs.count() - 1).topRight()).x()
        add_left = window.sheet_strip.add_button.mapTo(window.sheet_strip, QtCore.QPoint()).x()
        gap = add_left - tab_right - 1
        record('polish-table-' + name, window, hovered_tab=1, include_keyboard_toggle=True, tab_add_gap=gap)
        assert gap == 0, ("gutter between outcome tabs and Add outcome", gap)
        widths = [tabs.tabRect(i).width() for i in range(tabs.count())]
        mouse_click(tabs, QtCore.Qt.MouseButton.LeftButton, pos=tabs.tabRect(1).center())
        assert window.model.current_sheet_id == tabs.tabData(1)
        assert [tabs.tabRect(i).width() for i in range(tabs.count())] == widths
        mouse_click(tabs, QtCore.Qt.MouseButton.LeftButton, pos=tabs.tabRect(0).center())
        assert window.model.current_sheet_id == tabs.tabData(0)
        record('polish-tabs-focus-' + name, window)
        assert abs(window.sheet_strip.add_button.height() - tabs.tabRect(0).height()) <= 1
        table.setFocus()
        QTest.mouseMove(window.sheet_strip.add_button, window.sheet_strip.add_button.rect().center())
        wait(150)
        record('polish-add-outcome-hover-' + name, window)
        from rc_metastudio.analysis.setup_dialog import AnalysisSetupDialog
        with patch.dict(window.model.current_sheet.settings, {}, clear=True):
            setup = AnalysisSetupDialog(window.model, parent=window, confidence_level=95)
        setup.show()
        app.processEvents()
        assert setup.style_cbo.currentText() == 'Default'
        if setup.advanced_toggle.isChecked():
            setup.advanced_toggle.click()
        record('polish-advanced-collapsed-' + name, setup)
        mouse_click(setup.advanced_toggle, QtCore.Qt.MouseButton.LeftButton)
        app.processEvents()
        assert setup.advanced_toggle.isChecked() and setup.advanced_panel.isVisible()
        record('polish-advanced-' + name, setup)
        setup.reject()
    app.styleHints().unsetColorScheme()
    app.setPalette(original_palette)
    app.processEvents()
    def luminance(color):
        values = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
                  for value in (color.redF(), color.greenF(), color.blueF())]
        return sum(value * coefficient for value, coefficient in zip(values, (.2126, .7152, .0722)))
    cell = window.model.index(0, window.model.OUTCOMES[0])
    font = window.model.data(cell, QtCore.Qt.ItemDataRole.FontRole)
    assert font is None or not font.italic()
    assert window.model.data(cell, QtCore.Qt.ItemDataRole.AccessibleTextRole)
    assert window.model.data(cell, QtCore.Qt.ItemDataRole.AccessibleDescriptionRole)
    palette = window.tableView.palette()
    foreground = window.model.data(cell, QtCore.Qt.ItemDataRole.ForegroundRole) or palette.color(QtGui.QPalette.ColorRole.Text)
    tint = window.model.data(cell, QtCore.Qt.ItemDataRole.BackgroundRole)
    base = palette.color(QtGui.QPalette.ColorRole.Base)
    alpha = tint.alphaF()
    background = QtGui.QColor.fromRgbF(*(tint.getRgbF()[i] * alpha + base.getRgbF()[i] * (1 - alpha) for i in range(3)))
    pairs = [(foreground, background),
             (palette.color(QtGui.QPalette.ColorRole.HighlightedText), palette.color(QtGui.QPalette.ColorRole.Highlight))]
    cues = []
    for foreground, background in pairs:
        light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
        ratio = (light + .05) / (dark + .05)
        assert ratio >= 4.5, (foreground.name(), background.name(), ratio)
        cues.append(dict(foreground=foreground.name(), background=background.name(), contrast=ratio))
    record('round5-grid-cues', window, italic_effect_cells=False, colors=cues)
    record('review1-workspace-navigation', window)
    keyboard_traversal(app, window, [window.analysis_button, window.sheet_strip.tabs, window.tableView], record, "workspace")
    window.tableView.setFocus()
    key_click(window.tableView, QtCore.Qt.Key.Key_Tab, QtCore.Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    assert app.focusWidget() is not window.tableView, "Ctrl+Tab cannot leave the study grid"
    record("round5-grid-keyboard-exit", window)

    from rc_metastudio.analysis.setup_dialog import AnalysisSetupDialog
    button = window.analysis_button
    menu = required(button.menu(), "analysis button menu")
    menu_errors = []
    menu_observed = False

    def choose_analysis():
        nonlocal menu_observed
        try:
            assert menu.isVisible(), "Analysis menu closed before it could be inspected"
            menu_observed = True
            assert all(action in menu.actions() for action in (window.action_go, window.action_cum_ma, window.action_loo_ma,
                       window.action_subgroup_ma, window.action_meta_regression, window.action_publication_bias))
            assert all(action.toolTip() for action in menu.actions() if not action.isSeparator())
            assert menu.toolTipsVisible(), "Analysis menu prerequisite tooltips are hidden"
            if app.platformName() == "xcb":
                prerequisite = window.action_subgroup_ma
                assert not prerequisite.isEnabled()
                mouse_release(menu, QtCore.Qt.MouseButton.LeftButton, pos=menu.actionGeometry(prerequisite).center())
                QTest.mouseMove(menu, menu.actionGeometry(window.action_go).center())
                QTest.mouseMove(menu, menu.actionGeometry(prerequisite).center())
                wait(1200)
                assert QtWidgets.QToolTip.isVisible() and QtWidgets.QToolTip.text() == prerequisite.toolTip(), QtWidgets.QToolTip.text()
                record('round5-analysis-prerequisite-tooltip', window, tooltip=QtWidgets.QToolTip.text(), capture_surface="desktop-composite")
                QtWidgets.QToolTip.hideText()
            record('round5-analysis-menu', menu, actions=[dict(text=action.text(), enabled=action.isEnabled(), tooltip=action.toolTip()) for action in menu.actions()])
            mouse_click(menu, QtCore.Qt.MouseButton.LeftButton, pos=menu.actionGeometry(window.action_go).center())
        except Exception:
            menu_errors.append(traceback.format_exc())
            menu.close()

    def inspect_popup():
        QtCore.QTimer.singleShot(0, choose_analysis)

    option = QtWidgets.QStyleOptionToolButton()
    button.initStyleOption(option)
    arrow = required(button.style(), "analysis button style").subControlRect(
        QtWidgets.QStyle.ComplexControl.CC_ToolButton,
        option,
        QtWidgets.QStyle.SubControl.SC_ToolButtonMenu,
        button,
    )
    assert arrow.isValid(), "Analysis split button has no menu control"
    menu.aboutToShow.connect(inspect_popup)
    try:
        mouse_click(button, QtCore.Qt.MouseButton.LeftButton, pos=arrow.center())
    finally:
        menu.aboutToShow.disconnect(inspect_popup)
    deadline = QtCore.QDeadlineTimer(5000)
    while not menu_errors and not deadline.hasExpired():
        if any(isinstance(widget, AnalysisSetupDialog) and widget.isVisible()
               for widget in app.topLevelWidgets()):
            break
        wait(10)
    assert not menu_errors, '\n'.join(menu_errors)
    assert menu_observed, 'Clicking the split-button arrow did not open the analysis menu'
    app.processEvents()
    setup = next(widget for widget in app.topLevelWidgets() if isinstance(widget, AnalysisSetupDialog) and widget.isVisible())
    keyboard_dialog_pages(app, setup, record)
    setup.reject()
    app.processEvents()

    view = analyze(app, window, 'binary.random')
    from rc_metastudio.settings import save_plot_export_format, load_plot_export_format
    save_plot_export_format('svg')
    view.report_action.trigger()
    assert view.nav_tree.currentItem().text(0) == 'Text report'
    report = view.manuscript_text.toPlainText()
    from tests.e2e.report_retention import assert_report
    assert_report(view)
    assert report.index('Pooled effect') < report.index('Model fit') < report.index('Study results') < report.index('Model configuration')
    assert 'Inference Method' not in report
    assert 'Confidence level: 95%' in report and '95.0%' not in report
    assert 'Test for overall effect (H' not in report
    assert 'Normal approximation' in report
    record('review1-report-top', view, text=report)
    config = next(item for item in view.nav_tree.findItems('Model configuration', QtCore.Qt.MatchFlag.MatchExactly | QtCore.Qt.MatchFlag.MatchRecursive))
    view.nav_tree.setCurrentItem(config)
    assert view.manuscript_text.isVisible()
    record('review1-report-configuration', view)
    text_entry = next(item for item in view.nav_tree.findItems('Text report', QtCore.Qt.MatchFlag.MatchExactly))
    view.nav_tree.setCurrentItem(text_entry)
    view.manuscript_text.selectAll()
    view.manuscript_text.copy()
    copied = app.clipboard().text()
    assert copied.index('Methods') < copied.index('Results')
    assert view.manuscript.results in copied
    output = work / 'review1-report.pdf'
    with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=(str(output), '')):
        view.export_report_action.trigger()
    assert output.read_bytes().startswith(b"%PDF")
    tables_entry = next(item for item in view.nav_tree.findItems('Data tables', QtCore.Qt.MatchFlag.MatchExactly))
    view.tables_action.trigger()
    assert view.nav_tree.currentItem() is tables_entry
    assert view.result_table.isVisible()
    assert not view.export_plot_action.isEnabled() and not view.edit_plot_action.isEnabled()
    record('review1-report-tables', view)
    keyboard_traversal(app, view, [view.table_selector, view.result_table, view.nav_tree, view.zoom_control], record, "results")
    plot = next(item for item in view.nav_tree.findItems('Forest plot', QtCore.Qt.MatchFlag.MatchExactly))
    view.nav_tree.setCurrentItem(plot)
    assert load_plot_export_format() == 'svg'
    view.report_action.trigger()
    assert view.nav_tree.currentItem() is text_entry
    view.report_action.trigger()
    assert view.nav_tree.currentItem() is plot and view.export_plot_action.isEnabled()
    view.close()
    app.processEvents()
    rerun = analyze(app, window, 'binary.random')
    assert load_plot_export_format() == 'svg'
    record('review1-export-format-remembered', rerun, selected='svg')
    rerun.close()
