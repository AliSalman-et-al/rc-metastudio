# SPDX-FileCopyrightText: 2026 Ali Salman and RC MetaStudio contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Outcome tabs and their shared workspace scroll strip."""

from collections.abc import Sequence

from PyQt6 import QtCore, QtGui, QtWidgets, sip
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeyEvent, QMouseEvent, QResizeEvent
from PyQt6.QtWidgets import QApplication

from rc_metastudio.domain_ids import SheetId
from rc_metastudio.qt_object_guard import required


class SheetNameEditor(QtWidgets.QLineEdit):
    cancelled = QtCore.pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent | None) -> None:
        if event is not None and event.key() == Qt.Key.Key_Escape:
            event.accept()
            self.cancelled.emit()
            return
        super().keyPressEvent(event)


class SheetTabBar(QtWidgets.QTabBar):
    stripPaletteChanged = QtCore.pyqtSignal(QtGui.QPalette, str)
    resized = QtCore.pyqtSignal()
    orderChanged = QtCore.pyqtSignal()
    _updating_palette: bool = False
    _tab_width_limit: int = 0

    def __init__(self, parent):
        super().__init__(parent)
        self._drag_order_changed = False
        self.tabMoved.connect(self._tab_moved)

    def changeEvent(self, a0: QtCore.QEvent | None) -> None:
        super().changeEvent(a0)
        event = a0
        if event is None:
            return
        if event.type() not in (QtCore.QEvent.Type.ApplicationPaletteChange, QtCore.QEvent.Type.PaletteChange) or self._updating_palette:
            return
        self._updating_palette = True
        try:
            palette = QtWidgets.QApplication.palette()
            self.apply_tab_palette(palette)
        finally:
            self._updating_palette = False

    def apply_tab_palette(self, palette: QtGui.QPalette) -> None:
        window_color = palette.color(QtGui.QPalette.ColorRole.Window)
        text = palette.color(QtGui.QPalette.ColorRole.WindowText)
        base = palette.color(QtGui.QPalette.ColorRole.Base).name()
        highlight = palette.color(QtGui.QPalette.ColorRole.Highlight).name()

        def blend(opacity):
            return QtGui.QColor(*(round(fg * opacity + bg * (1 - opacity))
                                 for fg, bg in zip(text.getRgb()[:3], window_color.getRgb()[:3]))).name()

        rule, muted, hover = blend(.20), blend(.70), blend(.08)
        self.setStyleSheet(f"""
            QTabBar {{ background: {window_color.name()}; border: 0; }}
            QTabBar::tab {{ background: {window_color.name()}; color: {muted};
                font-weight: normal; padding: 4px 12px;
                max-width: {(self._tab_width_limit or self.fontMetrics().height() * 28)}px;
                border: 0; border-top: 1px solid {rule};
                border-left: 1px solid transparent; border-right: 1px solid {rule};
                border-bottom: 2px solid transparent; }}
            QTabBar::tab:hover {{ background: {hover}; color: {text.name()}; }}
            QTabBar::tab:selected {{ background: {base}; color: {text.name()};
                border-top-color: {base}; border-left-color: {rule};
                border-bottom-left-radius: 3px; border-bottom-right-radius: 3px; }}
            QTabBar::tab:selected:focus {{ border-bottom-color: {highlight}; }}
        """)
        self.stripPaletteChanged.emit(palette, f"""
            QToolButton {{ background: transparent; color: {text.name()};
                border: 0; border-top: 1px solid {rule}; padding: 0; }}
            QToolButton:hover {{ background: {hover}; }}
            QToolButton:focus {{ border: 1px solid {highlight}; }}
        """)

    def eventFilter(self, a0: QtCore.QObject | None, a1: QtCore.QEvent | None) -> bool:
        if a0 is not None and sip.isdeleted(a0):
            return True
        if a1 is not None and a1.type() == QtCore.QEvent.Type.ApplicationPaletteChange:
            self.changeEvent(a1)
        return super().eventFilter(a0, a1)

    def allocate_width(self, strip_width: int, reserve_grid_scrollbar: bool) -> int:
        metrics = self.fontMetrics()
        em = metrics.height()
        add_extent = max(em + 10, self.sizeHint().height())
        natural_width = sum(
            min(28 * em, metrics.horizontalAdvance(self.tabText(index)) + 24)
            for index in range(self.count())
        )
        reserved = add_extent + (16 * em if reserve_grid_scrollbar else 0)
        limit = (28 if natural_width <= strip_width - reserved else 12) * em
        if self._tab_width_limit != limit:
            self._tab_width_limit = limit
            self.apply_tab_palette(QtWidgets.QApplication.palette())
        self.setMinimumSize(self.sizeHint())
        return add_extent

    def tabSizeHint(self, index):
        size = super().tabSizeHint(index)
        size.setWidth(min((self._tab_width_limit or self.fontMetrics().height() * 28),
                          max(self.fontMetrics().height() * 4, size.width())))
        return size

    def resizeEvent(self, a0: QResizeEvent | None) -> None:
        super().resizeEvent(a0)
        self.resized.emit()

    def _tab_moved(self, _source: int, _destination: int) -> None:
        if QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
            self._drag_order_changed = True
        else:
            self.orderChanged.emit()

    def mouseReleaseEvent(self, a0: QMouseEvent | None) -> None:
        super().mouseReleaseEvent(a0)
        if self._drag_order_changed:
            self._drag_order_changed = False
            self.orderChanged.emit()


class SheetStrip(QtWidgets.QWidget):
    def __init__(self, table: QtWidgets.QTableView, parent: QtWidgets.QWidget):
        super().__init__(parent)
        self.tabs: SheetTabBar = SheetTabBar(self)
        required(QtWidgets.QApplication.instance(), "application").installEventFilter(self.tabs)
        self.tabs.setObjectName("sheet_tabs")
        self.tabs.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.tabs.setExpanding(False)
        self.tabs.setMovable(True)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabs.setAutoHide(False)
        self.tabs.setDrawBase(False)
        self.tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.add_button = QtWidgets.QToolButton(self)
        self.add_button.setText("+")
        self.add_button.setToolTip("Add outcome")
        self.add_button.setAccessibleName("Add outcome")
        add_font = self.tabs.font()
        add_font.setPointSizeF(add_font.pointSizeF() + 2)
        self.add_button.setFont(add_font)
        content = QtWidgets.QWidget(self)
        self.tab_content = content
        row = QtWidgets.QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.tabs)
        self.tab_scroll = QtWidgets.QScrollArea(self)
        self.tab_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        required(self.tab_scroll.viewport(), "sheet viewport").setBackgroundRole(QtGui.QPalette.ColorRole.Window)
        self.tab_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tab_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tab_scroll.setWidget(content)
        self.tab_scrollbar = required(self.tab_scroll.horizontalScrollBar(), "sheet scrollbar")
        self.tab_scroll.setMinimumWidth(100)
        strip = QtWidgets.QHBoxLayout(self)
        strip.setContentsMargins(0, 0, 0, 0)
        strip.setSpacing(0)
        self.scroll_left = QtWidgets.QToolButton(self)
        self.scroll_right = QtWidgets.QToolButton(self)
        for button, arrow, delta in ((self.scroll_left, Qt.ArrowType.LeftArrow, -160), (self.scroll_right, Qt.ArrowType.RightArrow, 160)):
            button.setArrowType(arrow)
            button.setAccessibleName("Scroll outcomes left" if delta < 0 else "Scroll outcomes right")
            button.clicked.connect(lambda checked=False, delta=delta: self.tab_scrollbar.setValue(self.tab_scrollbar.value() + delta))
            button.hide()
            strip.addWidget(button)
        strip.addWidget(self.tab_scroll, 3)
        strip.addWidget(self.add_button)
        strip.addStretch(0)
        self.grid_scrollbar = QtWidgets.QScrollBar(Qt.Orientation.Horizontal, self)
        strip.addWidget(self.grid_scrollbar, 2)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        grid = required(table.horizontalScrollBar(), "grid scrollbar")
        self.grid_scrollbar.valueChanged.connect(grid.setValue)
        grid.valueChanged.connect(self.grid_scrollbar.setValue)
        def sync_grid_scrollbar(*_args):
            self.grid_scrollbar.setRange(grid.minimum(), grid.maximum())
            self.grid_scrollbar.setPageStep(grid.pageStep())
            self.grid_scrollbar.setSingleStep(grid.singleStep())
            self.grid_scrollbar.setVisible(grid.maximum() > grid.minimum())
        grid.rangeChanged.connect(sync_grid_scrollbar)
        sync_grid_scrollbar()
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        scroll = self.tab_scrollbar
        self._layout_timer = QtCore.QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.timeout.connect(self._update_sheet_strip)
        self.tabs.stripPaletteChanged.connect(self._apply_sheet_strip_palette)
        self.tabs.resized.connect(lambda: QtCore.QTimer.singleShot(0, self.reveal_current))
        self.tabs.apply_tab_palette(QtWidgets.QApplication.palette())
        scroll.rangeChanged.connect(self._schedule_sheet_strip_update)
        scroll.valueChanged.connect(self._sheet_scroll_changed)
        self._schedule_sheet_strip_update()

    def _apply_sheet_strip_palette(self, palette: QtGui.QPalette, add_button_style: str) -> None:
        self.tab_content.setPalette(palette)
        self.add_button.setStyleSheet(add_button_style)
        self._schedule_sheet_strip_update()

    def _schedule_sheet_strip_update(self, *_args):
        self._layout_timer.start(0)

    def _update_sheet_strip(self):
        extent = self.tabs.allocate_width(
            self.width(), self.grid_scrollbar.isVisible(),
        )
        self.add_button.setFixedSize(extent, extent)
        self.tab_content.resize(self.tab_content.sizeHint())
        self.tab_scroll.setFixedHeight(self.tab_content.sizeHint().height())
        self.tab_scroll.setMaximumWidth(self.tab_content.sizeHint().width())
        required(self.layout(), "sheet strip layout").activate()
        overflow = self.tab_scrollbar.maximum() > 0
        self.scroll_left.setVisible(overflow)
        self.scroll_right.setVisible(overflow)
        self._sheet_scroll_changed()
        self.reveal_current()

    def _sheet_scroll_changed(self, *_args):
        scroll = self.tab_scrollbar
        self.scroll_left.setEnabled(scroll.value() > 0)
        self.scroll_right.setEnabled(scroll.value() < scroll.maximum())

    def reveal_current(self):
        index = self.tabs.currentIndex()
        if index >= 0:
            rect = self.tabs.tabRect(index)
            self.tab_scroll.ensureVisible(rect.center().x(), rect.center().y(), rect.width() // 2 + 2, 0)

    def show_sheets(self, entries: Sequence[tuple[SheetId, str]], selected: SheetId | None) -> None:
        tabs = self.tabs
        ids = [sheet_id for sheet_id, _ in entries]
        displayed = [tabs.tabData(index) for index in range(tabs.count())]
        with QtCore.QSignalBlocker(tabs):
            if displayed != ids:
                while tabs.count():
                    tabs.removeTab(tabs.count() - 1)
                for sheet_id, name in entries:
                    tabs.setTabData(tabs.addTab(name), sheet_id)
            for index, (_, name) in enumerate(entries):
                if tabs.tabText(index) != name:
                    tabs.setTabText(index, name)
                tabs.setTabToolTip(index, name)
            tabs.setCurrentIndex(ids.index(selected) if selected is not None and selected in ids else -1)
        self.setVisible(bool(entries))
        self._schedule_sheet_strip_update()
