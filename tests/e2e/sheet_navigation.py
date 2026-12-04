"""Sheet navigation must not create unsaved document edits."""

import copy
from unittest.mock import patch

from PyQt6 import QtCore, QtWidgets


def check_rejected_refresh(window, record):
    before = window.workspace.document
    assert before is not None and window.workspace.can_redo
    refresh = window.refresh_analysis_actions
    failure = RuntimeError("workspace refresh failed")

    def fail_once():
        window.refresh_analysis_actions = refresh
        refresh()
        raise failure

    def edit_title():
        window.model.dataset.title = "Rejected workspace edit"

    with patch.object(window, "refresh_analysis_actions", side_effect=fail_once):
        try:
            window._commit_model_operation(edit_title)
        except RuntimeError as error:
            assert error is failure
        else:
            raise AssertionError("Workspace accepted an edit after its view refresh failed")

    assert window.workspace.document == before, "Failed view refresh committed the document"
    assert window.model.dataset.title == before.project["title"]
    assert window.tableView.model() is window.model
    assert window.workspace.can_redo and not window.workspace.can_undo
    assert not window.workspace.is_dirty and " *" not in window.windowTitle()
    record("sheet-edit-rejected-after-refresh-failure", window,
           error=str(failure), project_restored=True, can_redo=window.workspace.can_redo)


def check(app, window, root, work, record):
    from rc_metastudio.project.adapter import dataset_to_project
    from rc_metastudio.project import archive as project_format

    assert window.open(str(root / 'tests/fixtures/desktop-projects/amino.rcms'), raise_on_error=True)
    tabs = window.sheet_strip.tabs
    assert tabs.count() >= 2
    tabs.setCurrentIndex(1)
    path = work / 'sheet-navigation.rcms'
    assert window.save(destination=path) and window.open(str(path), raise_on_error=True)
    expected = copy.deepcopy(dataset_to_project(window.model.dataset))
    for index in (0, 1, 0):
        tabs.setCurrentIndex(index)
        app.processEvents()
        record('sheet-navigation-clean-state', window, index=index,
               dirty=window.workspace.is_dirty, title=window.windowTitle())
        assert dataset_to_project(window.model.dataset) == expected
        assert not window.workspace.is_dirty, 'Selecting a sheet is navigation, not an unsaved data edit'
        assert ' *' not in window.windowTitle() and not window.workspace.can_undo
    with patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=(str(path), '')), \
         patch.object(window, 'prompt_to_save_unsaved_data', side_effect=AssertionError('Navigation asked to save')):
        window.action_open.trigger()
    assert window.model.current_sheet_id == window.model.dataset.sheets[1].id
    index = window.model.index(0, window.model.NAME)
    assert window.model.setData(index, 'Deliberate study edit', QtCore.Qt.ItemDataRole.EditRole)
    tabs.setCurrentIndex(0)
    assert window.workspace.is_dirty and ' *' in window.windowTitle()
    edited_document = window.workspace.document
    model_before_undo = window.model
    table = window.tableView
    current_cell = model_before_undo.index(0, model_before_undo.NAME)
    table.setCurrentIndex(current_cell)
    with patch.object(table, 'setModel', side_effect=RuntimeError('workspace projection failed')):
        try:
            window.undo()
        except RuntimeError as error:
            assert str(error) == 'workspace projection failed'
        else:
            raise AssertionError('Undo accepted a workspace that could not be displayed')
    assert window.workspace.document == edited_document
    assert window.workspace.path == path and window.workspace.is_dirty
    assert window.workspace.can_undo and not window.workspace.can_redo
    assert window.model is table.model() is model_before_undo
    assert table.currentIndex() == current_cell
    record('sheet-undo-rejected-after-projection-failure', window,
           failed_projection='workspace projection failed', dirty=window.workspace.is_dirty)
    window.action_undo.trigger()
    assert not window.workspace.is_dirty and ' *' not in window.windowTitle()
    check_rejected_refresh(window, record)
    window.action_redo.trigger()
    assert window.workspace.is_dirty and ' *' in window.windowTitle()
    window.action_undo.trigger()
    tabs.setCurrentIndex(0)
    assert window.save() and window.open(str(path), raise_on_error=True)
    assert window.model.current_sheet_id == window.model.dataset.sheets[0].id
    assert dataset_to_project(window.model.dataset) == expected
    record('sheet-navigation-edit-undo-redo-and-reopened', window,
           saved_sheet_id=window.model.current_sheet_id, project_unchanged=True)

    missing_selection = work / 'missing-sheet-selection.rcms'
    project_format.save_project(missing_selection, expected, dict(schema_version=3, current_sheet_id=None))
    assert window.open(str(missing_selection), raise_on_error=True)
    first_sheet = tabs.tabData(0)
    document = window.workspace.document
    assert document is not None
    record('sheet-navigation-missing-selection', window, visible_sheet=window.model.current_sheet_id,
           document_sheet=document.state['current_sheet_id'], dirty=window.workspace.is_dirty)
    assert tabs.currentIndex() == 0 and window.model.current_sheet_id == first_sheet
    assert document.state['current_sheet_id'] == first_sheet
    assert not window.workspace.is_dirty and not window.workspace.can_undo
    selected_project = work / 'default-sheet-selection-saved.rcms'
    assert window.save(destination=selected_project)
    assert window.open(str(selected_project), raise_on_error=True)
    assert project_format.load_project(selected_project).state['current_sheet_id'] == first_sheet

    populated_index = 1
    tabs.setCurrentIndex(0)
    sheet = window.model.current_sheet
    assert sheet is not None
    window._commit_model_operation(lambda: (sheet.rows.clear(), window.data_dirtied()))
    window.model_updated()
    assert not window.action_go.isEnabled(), 'Empty active sheet enables analysis'
    tabs.setCurrentIndex(populated_index)
    assert window.action_go.isEnabled(), 'Populated active sheet disables analysis'
    tabs.setCurrentIndex(0)
    assert not window.action_go.isEnabled()
    window.action_undo.trigger()
    assert window.action_go.isEnabled(), 'Undo restored rows but not analysis availability'
    for row in window.model.current_sheet.rows:
        row.include = False
    window.data_dirtied()
    window.model_updated()
    assert not window.action_go.isEnabled(), 'Excluded rows enable analysis'
    record('sheet-analysis-availability-edit-switch-undo-exclusion', window,
           included=len(window.model.get_studies()), analysis_enabled=window.action_go.isEnabled())
    window.action_undo.trigger()
    assert window.action_go.isEnabled() and not window.workspace.is_dirty

    project = dataset_to_project(window.model.dataset)
    project["sheets"][0]["rows"][0]["raw_data"] = {}
    omitted = work / "omitted-raw-arms.rcms"
    project_format.save_project(omitted, project, dict(schema_version=3, current_sheet_id=window.model.current_sheet_id))
    assert window.open(str(omitted), raise_on_error=True)
    window.sheet_strip.tabs.setCurrentIndex(0)
    before_raw = list(window.model.get_current_raw_data_for_study(0))
    assert before_raw == ["", "", "", ""]
    def fill_missing_raw():
        for column, value in zip(window.model.RAW_DATA, (1, 10, 2, 20), strict=True):
            assert window.model.setData(window.model.index(0, column), str(value))
    window._commit_model_operation(fill_missing_raw)
    assert window.workspace.is_dirty
    window.action_undo.trigger()
    assert window.model.get_current_raw_data_for_study(0) == before_raw
    window.action_redo.trigger()
    assert window.save() and window.open(str(omitted), raise_on_error=True)
    assert window.model.get_current_raw_data_for_study(0) == [1, 10, 2, 20]
    record('omitted-raw-arms-edit-undo-redo-save-reopened', window,
           raw=window.model.get_current_raw_data_for_study(0), dirty=window.workspace.is_dirty)
