from __future__ import annotations

import ctypes
import sys
import threading
from pathlib import Path

from PySide6.QtCore import (
    QDir,
    QEvent,
    QObject,
    QPointF,
    QProcess,
    QRectF,
    Qt,
    QThread,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFileOpenEvent,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QPaintEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .converter import (
    ConversionCancelled,
    ConversionError,
    ConversionOptions,
    PdfInfo,
    ProgressEvent,
    convert_pdf_to_pptx,
    default_output_path,
    inspect_pdf,
)


APP_ICON_NAME = "Rastrio.ico" if sys.platform == "win32" else "Rastrio-1024.png"
BRAND_ARTWORK_NAME = "Rastrio-artwork-1024.png"
LEGAL_DIRECTORY_NAME = "legal"


def _frozen_runtime_roots() -> list[Path]:
    """Return data roots used by PyInstaller one-dir and macOS app bundles."""
    roots: list[Path] = []
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        roots.append(Path(bundle_root))
    if getattr(sys, "frozen", False):
        executable_directory = Path(sys.executable).resolve().parent
        roots.extend(
            [
                executable_directory / "_internal",
                executable_directory,
            ]
        )
        if sys.platform == "darwin":
            roots.append(executable_directory.parent / "Resources")
    return list(dict.fromkeys(roots))


def resource_path(filename: str) -> Path:
    candidates = [
        root / "assets" / filename
        for root in _frozen_runtime_roots()
    ]
    candidates.append(Path(__file__).resolve().parent.parent / "assets" / filename)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[-1]


def legal_resource_path(filename: str) -> Path:
    candidates = [
        root / LEGAL_DIRECTORY_NAME / filename
        for root in _frozen_runtime_roots()
    ]
    candidates.append(Path(__file__).resolve().parent.parent / filename)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[-1]


def read_legal_document(filename: str) -> str:
    path = legal_resource_path(filename)
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return "The bundled legal document could not be loaded."


def _detached_process_started(result: object) -> bool:
    """Normalize Qt's bool and ``(bool, pid)`` startDetached overloads."""
    if isinstance(result, tuple):
        return bool(result[0]) if result else False
    return bool(result)


def _windows_explorer_path() -> Path | None:
    """Locate Explorer from the Windows directory without executable searching."""
    if sys.platform != "win32":
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_windows_directory = kernel32.GetWindowsDirectoryW
        get_windows_directory.argtypes = [
            ctypes.POINTER(ctypes.c_wchar),
            ctypes.c_uint,
        ]
        get_windows_directory.restype = ctypes.c_uint
        buffer = ctypes.create_unicode_buffer(32768)
        length = int(get_windows_directory(buffer, len(buffer)))
    except (AttributeError, OSError, TypeError, ValueError):
        return None
    if length == 0 or length >= len(buffer):
        return None
    explorer = Path(buffer.value) / "explorer.exe"
    return explorer if explorer.is_file() else None


def show_in_folder(path: Path) -> bool:
    """Reveal a file in Finder/Explorer, or open its folder elsewhere."""
    resolved = path.expanduser().resolve()
    if sys.platform == "darwin":
        return _detached_process_started(
            QProcess.startDetached("/usr/bin/open", ["-R", str(resolved)])
        )
    if sys.platform == "win32":
        explorer = _windows_explorer_path()
        if explorer is None:
            return False
        native_path = QDir.toNativeSeparators(str(resolved))
        return _detached_process_started(
            QProcess.startDetached(
                str(explorer),
                [f"/select,{native_path}"],
            )
        )
    return bool(
        QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(resolved.parent))
        )
    )


class BrandIcon(QWidget):
    def __init__(self, size: int = 72) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._pixmap = QPixmap(str(resource_path(BRAND_ARTWORK_NAME)))

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._pixmap.isNull():
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        target = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(
            target,
            self.width() * 0.22,
            self.height() * 0.22,
        )
        painter.setClipPath(path)
        painter.drawPixmap(self.rect(), self._pixmap)
        painter.end()


class ChevronComboBox(QComboBox):
    """A combo box with a quiet, platform-consistent disclosure chevron."""

    def __init__(self) -> None:
        super().__init__()
        self._dark_mode = False

    def set_dark_mode(self, dark_mode: bool) -> None:
        if self._dark_mode == dark_mode:
            return
        self._dark_mode = dark_mode
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)

        if not self.isEnabled():
            color = QColor("#6f7d91" if self._dark_mode else "#9aa5b4")
        elif self.hasFocus():
            color = QColor("#8fb4ff" if self._dark_mode else "#356ed8")
        else:
            color = QColor("#aeb9ca" if self._dark_mode else "#53637a")

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(color, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        center_x = float(self.rect().right() - 19)
        center_y = float(self.rect().center().y()) - 0.5
        chevron = QPainterPath()
        chevron.moveTo(QPointF(center_x - 4.5, center_y - 2.0))
        chevron.lineTo(QPointF(center_x, center_y + 2.5))
        chevron.lineTo(QPointF(center_x + 4.5, center_y - 2.0))
        painter.drawPath(chevron)
        painter.end()


class RastrioApplication(QApplication):
    file_open_requested = Signal(str)

    def __init__(self, arguments: list[str]) -> None:
        super().__init__(arguments)
        self.setApplicationName("Rastrio")
        self.setApplicationDisplayName("Rastrio")
        self.pending_files: list[str] = []
        self.file_delivery_enabled = False

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FileOpen and isinstance(event, QFileOpenEvent):
            path = event.file()
            if path and Path(path).suffix.lower() == ".pdf":
                if self.file_delivery_enabled:
                    self.file_open_requested.emit(path)
                else:
                    self.pending_files.append(path)
                return True
        return super().event(event)


class DropArea(QPushButton):
    pdf_dropped = Signal(str)
    browse_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(176)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setObjectName("dropArea")
        self.setAccessibleName("PDF drop area")
        self.setAccessibleDescription(
            "Drop one PDF here, or press Space or Return to choose a file."
        )
        self.setProperty("dragActive", False)
        self.clicked.connect(lambda _checked=False: self.browse_requested.emit())

        self._badge = QLabel("PDF")
        self._badge.setObjectName("dropBadge")
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge.setFixedSize(54, 54)
        self._badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self._title = QLabel("Drop your PDF here")
        self._title.setObjectName("dropTitle")
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setWordWrap(True)
        self._title.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self._subtitle = QLabel("or click to choose a file")
        self._subtitle.setObjectName("dropSubtitle")
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle.setWordWrap(True)
        self._subtitle.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        self._subtitle.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(8)
        layout.addStretch(1)
        layout.addWidget(self._badge, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self._title)
        layout.addWidget(self._subtitle)
        layout.addStretch(1)

    def set_selected_file(self, path: Path | None, metadata: str = "") -> None:
        if path is None:
            self._title.setText("Drop your PDF here")
            self._subtitle.setText("or click to choose a file")
        else:
            self._title.setText(path.name)
            self._subtitle.setText(metadata or "PDF selected")

    def _set_drag_active(self, active: bool) -> None:
        if bool(self.property("dragActive")) == active:
            return
        self.setProperty("dragActive", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        paths = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        if len(paths) == 1 and paths[0].suffix.lower() == ".pdf":
            self._set_drag_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_active(False)
        paths = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        if len(paths) == 1 and paths[0].suffix.lower() == ".pdf":
            self.pdf_dropped.emit(str(paths[0]))
            event.acceptProposedAction()
        else:
            event.ignore()


class ConversionWorker(QObject):
    progress = Signal(str, int, int, str)
    finished = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        source: Path,
        destination: Path,
        dpi: int,
        overwrite: bool,
        cancel_event: threading.Event,
    ):
        super().__init__()
        self.source = source
        self.destination = destination
        self.dpi = dpi
        self.overwrite = overwrite
        self.cancel_event = cancel_event

    @Slot()
    def run(self) -> None:
        def report(event: ProgressEvent) -> None:
            self.progress.emit(
                event.phase,
                event.completed,
                event.total,
                event.message,
            )

        try:
            result = convert_pdf_to_pptx(
                self.source,
                self.destination,
                options=ConversionOptions(dpi=self.dpi, overwrite=self.overwrite),
                progress=report,
                cancel_event=self.cancel_event,
            )
        except ConversionCancelled:
            self.cancelled.emit()
        except ConversionError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # pragma: no cover - final GUI safety net
            self.failed.emit(f"An unexpected error occurred:\n{exc}")
        else:
            self.finished.emit(str(result.destination))


class MainWindow(QMainWindow):
    COMPACT_ACTION_WINDOW_WIDTH = 600

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Rastrio")
        self.setMinimumSize(500, 400)
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(760, 680)
        else:
            available = screen.availableGeometry()
            self.resize(
                max(self.minimumWidth(), min(760, available.width() - 24)),
                max(self.minimumHeight(), min(680, available.height() - 24)),
            )

        self.source_path: Path | None = None
        self._source_info: PdfInfo | None = None
        self.output_path: Path | None = None
        self.last_result: Path | None = None
        self._thread: QThread | None = None
        self._worker: ConversionWorker | None = None
        self._cancel_event: threading.Event | None = None
        self._close_when_done = False
        self._queued_source: str | None = None
        self._is_dark = False

        self._build_actions()
        self._build_interface()
        self._set_status("Ready", "ready")
        self._sync_action_state()

    def _build_actions(self) -> None:
        self.open_action = QAction("Open PDF…", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.choose_pdf)

        self.convert_action = QAction("Convert to PPTX", self)
        primary_modifier = (
            Qt.KeyboardModifier.MetaModifier
            if sys.platform == "darwin"
            else Qt.KeyboardModifier.ControlModifier
        )
        self.convert_action.setShortcut(
            QKeySequence(primary_modifier | Qt.Key.Key_Return)
        )
        self.convert_action.triggered.connect(self.start_conversion)

        self.reveal_action = QAction("Show in Folder", self)
        self.reveal_action.triggered.connect(self.reveal_result)

        self.quit_action = QAction("Quit Rastrio", self)
        self.quit_action.setMenuRole(QAction.MenuRole.QuitRole)
        self.quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.quit_action.triggered.connect(self.close)

        self.about_action = QAction("About Rastrio", self)
        self.about_action.setMenuRole(QAction.MenuRole.AboutRole)
        self.about_action.triggered.connect(self.show_about)

        self.notices_action = QAction("Open Source Notices…", self)
        self.notices_action.setMenuRole(QAction.MenuRole.ApplicationSpecificRole)
        self.notices_action.triggered.connect(
            lambda: self.show_legal_document(
                "Open Source Notices",
                "THIRD_PARTY_NOTICES.md",
                "Rastrio includes open-source software. The complete notices are shown below.",
            )
        )

        self.privacy_action = QAction("Privacy…", self)
        self.privacy_action.setMenuRole(QAction.MenuRole.ApplicationSpecificRole)
        self.privacy_action.triggered.connect(
            lambda: self.show_legal_document(
                "Rastrio Privacy",
                "PRIVACY.md",
                "Rastrio processes PDFs locally and does not upload presentation data.",
            )
        )

        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction(self.open_action)
        file_menu.addAction(self.convert_action)
        file_menu.addSeparator()
        file_menu.addAction(self.reveal_action)
        file_menu.addSeparator()
        file_menu.addAction(self.quit_action)

        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction(self.about_action)
        help_menu.addAction(self.notices_action)
        help_menu.addAction(self.privacy_action)

    @Slot()
    def show_about(self) -> None:
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setWindowTitle("About Rastrio")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(f"Rastrio {__version__}")
        dialog.setInformativeText(
            "Convert PDF presentation pages into image-based PowerPoint slides.\n\n"
            "Licensed under GNU AGPL version 3 or later.\n"
            "PDF processing stays on this computer."
        )
        dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
        dialog.exec()

    def show_legal_document(
        self,
        title: str,
        filename: str,
        summary: str,
    ) -> None:
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setWindowTitle(title)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(summary)
        dialog.setDetailedText(read_legal_document(filename))
        dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
        dialog.exec()

    def _build_interface(self) -> None:
        self.drop_area = DropArea()
        self.drop_area.pdf_dropped.connect(self.load_pdf)
        self.drop_area.browse_requested.connect(self.choose_pdf)

        self.quality_combo = ChevronComboBox()
        self.quality_combo.setObjectName("qualityCombo")
        self.quality_combo.addItem("Compact — 150 DPI", 150)
        self.quality_combo.addItem("Recommended — 220 DPI", 220)
        self.quality_combo.addItem("High Quality — 300 DPI", 300)
        self.quality_combo.addItem("Maximum Quality — 450 DPI", 450)
        self.quality_combo.setCurrentIndex(1)
        self.quality_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.quality_combo.setMinimumContentsLength(12)
        self.quality_combo.setMinimumWidth(0)
        self.quality_combo.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        self.quality_combo.setAccessibleName("Rendering quality")
        self.quality_combo.currentIndexChanged.connect(self.update_estimate)

        self.estimate_label = QLabel("Estimated first page: —")
        self.estimate_label.setObjectName("helperText")
        self.estimate_label.setWordWrap(True)
        self.estimate_label.setMinimumWidth(0)
        self.estimate_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )

        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Output .pptx path")
        self.output_edit.setAccessibleName("Output PowerPoint path")
        self.output_edit.setMinimumWidth(0)
        self.output_edit.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        self.output_edit.textChanged.connect(self._output_text_changed)

        self.output_button = QPushButton("Choose…")
        self.output_button.setObjectName("secondaryButton")
        self.output_button.setAccessibleName("Choose output location")
        self.output_button.clicked.connect(self.choose_output)

        self.convert_button = QPushButton("Convert to PPTX")
        self.convert_button.setObjectName("primaryButton")
        self.convert_button.setEnabled(False)
        self.convert_button.setDefault(True)
        self.convert_button.clicked.connect(self.start_conversion)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("secondaryButton")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_conversion)

        self.reveal_button = QPushButton("Show in Folder")
        self.reveal_button.setObjectName("ghostButton")
        self.reveal_button.setVisible(False)
        self.reveal_button.clicked.connect(self.reveal_result)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("conversionProgress")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        self.progress_bar.setAccessibleName("Conversion progress")

        self.status_dot = QLabel()
        self.status_dot.setObjectName("statusDot")
        self.status_dot.setFixedSize(8, 8)
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("statusText")
        self.status_label.setWordWrap(True)
        self.status_label.setMinimumWidth(0)
        self.status_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )

        hero = QFrame()
        hero.setObjectName("hero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(24, 20, 24, 20)
        hero_layout.setSpacing(16)

        self.brand_icon = BrandIcon()
        self.brand_icon.setObjectName("brandIcon")

        hero_copy = QVBoxLayout()
        hero_copy.setSpacing(4)
        hero_title = QLabel("Rastrio")
        hero_title.setObjectName("heroTitle")
        hero_subtitle = QLabel(
            "Turn PDFs into crisp, image-based PowerPoint slides."
        )
        hero_subtitle.setObjectName("heroSubtitle")
        hero_subtitle.setWordWrap(True)
        hero_subtitle.setMinimumWidth(0)
        hero_subtitle.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        hero_copy.addWidget(hero_title)
        hero_copy.addWidget(hero_subtitle)

        hero_layout.addWidget(self.brand_icon)
        hero_layout.addLayout(hero_copy, 1)

        content = QFrame()
        content.setObjectName("contentCard")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(22, 22, 22, 20)
        content_layout.setSpacing(16)
        content_layout.addWidget(self.drop_area)

        separator_one = QFrame()
        separator_one.setFrameShape(QFrame.Shape.HLine)
        separator_one.setObjectName("separator")
        content_layout.addWidget(separator_one)

        settings_title = QLabel("Export Settings")
        settings_title.setObjectName("sectionTitle")
        content_layout.addWidget(settings_title)

        settings = QGridLayout()
        settings.setHorizontalSpacing(12)
        settings.setVerticalSpacing(8)
        settings.setColumnStretch(1, 1)

        quality_label = QLabel("Quality")
        quality_label.setObjectName("fieldLabel")
        quality_label.setBuddy(self.quality_combo)
        save_label = QLabel("Save As")
        save_label.setObjectName("fieldLabel")
        save_label.setBuddy(self.output_edit)

        settings.addWidget(quality_label, 0, 0)
        settings.addWidget(self.quality_combo, 0, 1, 1, 2)
        settings.addWidget(self.estimate_label, 1, 1, 1, 2)
        settings.addWidget(save_label, 2, 0)
        settings.addWidget(self.output_edit, 2, 1)
        settings.addWidget(self.output_button, 2, 2)
        content_layout.addLayout(settings)

        separator_two = QFrame()
        separator_two.setFrameShape(QFrame.Shape.HLine)
        separator_two.setObjectName("separator")
        content_layout.addWidget(separator_two)
        content_layout.addWidget(self.progress_bar)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        status_row.addWidget(self.status_dot)
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.reveal_button)
        content_layout.addLayout(status_row)

        self.action_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.action_layout.setSpacing(10)
        self.action_layout.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.action_layout.addWidget(self.cancel_button)
        self.action_layout.addWidget(self.convert_button)
        content_layout.addLayout(self.action_layout)

        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(24, 22, 24, 24)
        main_layout.setSpacing(16)
        main_layout.addWidget(hero)
        main_layout.addWidget(content)

        central = QWidget()
        central.setObjectName("centralSurface")
        central.setLayout(main_layout)

        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("mainScrollArea")
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll_area.setWidget(central)
        self.setCentralWidget(self.scroll_area)

        self.setTabOrder(self.drop_area, self.quality_combo)
        self.setTabOrder(self.quality_combo, self.output_edit)
        self.setTabOrder(self.output_edit, self.output_button)
        self.setTabOrder(self.output_button, self.reveal_button)
        self.setTabOrder(self.reveal_button, self.cancel_button)
        self.setTabOrder(self.cancel_button, self.convert_button)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._sync_action_layout(event.size().width())

    def _sync_action_layout(self, window_width: int | None = None) -> None:
        if not hasattr(self, "action_layout"):
            return
        responsive_width = self.width() if window_width is None else window_width
        scrollbar_width = self.style().pixelMetric(
            QStyle.PixelMetric.PM_ScrollBarExtent
        )
        available_width = max(
            0,
            responsive_width - 24 * 2 - 22 * 2 - scrollbar_width,
        )
        horizontal_minimum = (
            self.cancel_button.minimumSizeHint().width()
            + self.action_layout.spacing()
            + self.convert_button.minimumSizeHint().width()
        )
        should_stack = (
            responsive_width < self.COMPACT_ACTION_WINDOW_WIDTH
            or horizontal_minimum > available_width
        )
        direction = (
            QBoxLayout.Direction.TopToBottom
            if should_stack
            else QBoxLayout.Direction.LeftToRight
        )
        if self.action_layout.direction() != direction:
            self.action_layout.setDirection(direction)
            self.action_layout.invalidate()

    @Slot(object)
    def apply_color_scheme(self, scheme: object) -> None:
        self._is_dark = scheme == Qt.ColorScheme.Dark
        if scheme == Qt.ColorScheme.Unknown:
            self._is_dark = QApplication.palette().window().color().lightness() < 128
        self.setStyleSheet(self._dark_stylesheet() if self._is_dark else self._light_stylesheet())
        self.quality_combo.set_dark_mode(self._is_dark)
        self._sync_action_layout()
        self.brand_icon.update()

    @staticmethod
    def _light_stylesheet() -> str:
        return """
            QScrollArea#mainScrollArea,
            QScrollArea#mainScrollArea QWidget#qt_scrollarea_viewport {
                border: none;
                background: #f2f5fa;
            }
            QWidget#centralSurface { background: #f2f5fa; color: #172033; }
            QFrame#hero {
                border: 1px solid #203867;
                border-radius: 20px;
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #101a35, stop:0.58 #1b2f61, stop:1 #294b9b);
            }
            QLabel#heroTitle { color: #ffffff; font-size: 25px; font-weight: 700; }
            QLabel#heroSubtitle { color: #cbd8f2; font-size: 13px; }
            QFrame#contentCard {
                background: #ffffff;
                border: 1px solid #dbe2ec;
                border-radius: 18px;
            }
            QPushButton#dropArea {
                background: #f7f9fd;
                border: 1px solid #cdd7e6;
                border-radius: 14px;
                padding: 0;
                font-weight: normal;
            }
            QPushButton#dropArea:hover, QPushButton#dropArea:focus {
                background: #f0f5ff;
                border: 1px solid #7fa7f5;
            }
            QPushButton#dropArea[dragActive="true"] {
                background: #eaf2ff;
                border: 2px solid #3478f6;
            }
            QPushButton#dropArea:disabled {
                background: #f2f4f7;
                border-color: #dce2ea;
            }
            QLabel#dropBadge {
                background: #e6efff;
                color: #2868df;
                border: 1px solid #c9dbff;
                border-radius: 13px;
                font-size: 13px;
                font-weight: 750;
            }
            QLabel#dropTitle { color: #15223b; font-size: 16px; font-weight: 650; }
            QLabel#dropSubtitle, QLabel#helperText { color: #69768b; font-size: 12px; }
            QLabel#sectionTitle { color: #172033; font-size: 15px; font-weight: 700; }
            QLabel#fieldLabel { color: #46546a; font-size: 12px; font-weight: 650; }
            QFrame#separator { background: #e6ebf2; border: none; max-height: 1px; }
            QComboBox, QLineEdit {
                min-height: 36px;
                background: #f9fbfd;
                color: #182236;
                border: 1px solid #cfd8e5;
                border-radius: 8px;
                padding: 0 10px;
                selection-background-color: #3478f6;
            }
            QComboBox#qualityCombo { padding: 0 40px 0 10px; }
            QComboBox#qualityCombo::drop-down {
                subcontrol-origin: border;
                subcontrol-position: top right;
                width: 38px;
                background: transparent;
                border: none;
            }
            QComboBox#qualityCombo::down-arrow {
                image: none;
                width: 0;
                height: 0;
                border: none;
            }
            QComboBox:focus, QLineEdit:focus { border: 2px solid #4f86ed; }
            QComboBox:disabled, QLineEdit:disabled {
                background: #f2f4f7;
                color: #929eae;
                border-color: #dce2ea;
            }
            QLabel#dropBadge:disabled {
                background: #edf1f6;
                color: #9ba7b7;
                border-color: #dfe5ed;
            }
            QLabel#dropTitle:disabled { color: #8d99aa; }
            QLabel#dropSubtitle:disabled { color: #a0aab8; }
            QPushButton#primaryButton,
            QPushButton#secondaryButton,
            QPushButton#ghostButton {
                min-height: 36px;
                padding: 0 15px;
                border-radius: 8px;
                font-weight: 600;
            }
            QPushButton#primaryButton {
                color: #ffffff;
                background: #2f6fe4;
                border: 1px solid #285fc4;
            }
            QPushButton#primaryButton:hover { background: #3d7bf0; }
            QPushButton#primaryButton:pressed { background: #285fc4; }
            QPushButton#primaryButton:disabled {
                color: #eef2f8;
                background: #a8b9d7;
                border-color: #a8b9d7;
            }
            QPushButton#secondaryButton {
                color: #26354d;
                background: #ffffff;
                border: 1px solid #c8d2df;
            }
            QPushButton#secondaryButton:hover { background: #f3f6fa; }
            QPushButton#secondaryButton:disabled {
                color: #9ca8b8;
                background: #f5f7fa;
                border-color: #d9e0e9;
            }
            QPushButton#ghostButton {
                color: #2f6fe4;
                background: transparent;
                border: 1px solid transparent;
                padding-left: 4px;
            }
            QPushButton#ghostButton:hover { background: #eef4ff; }
            QProgressBar#conversionProgress {
                min-height: 6px;
                max-height: 6px;
                background: #e6ebf2;
                border: none;
                border-radius: 3px;
            }
            QProgressBar#conversionProgress::chunk {
                background: #3478f6;
                border-radius: 3px;
            }
            QLabel#statusText { color: #5e6b7f; font-size: 12px; }
            QLabel#statusDot { background: #8d99aa; border-radius: 4px; }
            QLabel#statusDot[state="working"] { background: #3478f6; }
            QLabel#statusDot[state="success"] { background: #2fa36b; }
            QLabel#statusDot[state="error"] { background: #d34d4d; }
        """

    @staticmethod
    def _dark_stylesheet() -> str:
        return """
            QScrollArea#mainScrollArea,
            QScrollArea#mainScrollArea QWidget#qt_scrollarea_viewport {
                border: none;
                background: #0b1018;
            }
            QWidget#centralSurface { background: #0b1018; color: #eef3fb; }
            QFrame#hero {
                border: 1px solid #2f4d86;
                border-radius: 20px;
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #0b1227, stop:0.58 #142850, stop:1 #244784);
            }
            QLabel#heroTitle { color: #ffffff; font-size: 25px; font-weight: 700; }
            QLabel#heroSubtitle { color: #c5d4ee; font-size: 13px; }
            QFrame#contentCard {
                background: #141b26;
                border: 1px solid #273244;
                border-radius: 18px;
            }
            QPushButton#dropArea {
                background: #101722;
                border: 1px solid #354156;
                border-radius: 14px;
                padding: 0;
                font-weight: normal;
            }
            QPushButton#dropArea:hover, QPushButton#dropArea:focus {
                background: #162238;
                border: 1px solid #628fe5;
            }
            QPushButton#dropArea[dragActive="true"] {
                background: #172b4b;
                border: 2px solid #5a93ff;
            }
            QPushButton#dropArea:disabled {
                background: #111720;
                border-color: #252f3e;
            }
            QLabel#dropBadge {
                background: #1c3562;
                color: #8db6ff;
                border: 1px solid #31568f;
                border-radius: 13px;
                font-size: 13px;
                font-weight: 750;
            }
            QLabel#dropTitle { color: #f1f5fb; font-size: 16px; font-weight: 650; }
            QLabel#dropSubtitle, QLabel#helperText { color: #94a2b7; font-size: 12px; }
            QLabel#sectionTitle { color: #f1f5fb; font-size: 15px; font-weight: 700; }
            QLabel#fieldLabel { color: #acb8ca; font-size: 12px; font-weight: 650; }
            QFrame#separator { background: #283344; border: none; max-height: 1px; }
            QComboBox, QLineEdit {
                min-height: 36px;
                background: #0f1621;
                color: #edf2f8;
                border: 1px solid #344155;
                border-radius: 8px;
                padding: 0 10px;
                selection-background-color: #4c86f4;
            }
            QComboBox#qualityCombo { padding: 0 40px 0 10px; }
            QComboBox#qualityCombo::drop-down {
                subcontrol-origin: border;
                subcontrol-position: top right;
                width: 38px;
                background: transparent;
                border: none;
            }
            QComboBox#qualityCombo::down-arrow {
                image: none;
                width: 0;
                height: 0;
                border: none;
            }
            QComboBox:focus, QLineEdit:focus { border: 2px solid #5d96ff; }
            QComboBox:disabled, QLineEdit:disabled {
                background: #111720;
                color: #6f7d91;
                border-color: #293445;
            }
            QLabel#dropBadge:disabled {
                background: #172238;
                color: #687a96;
                border-color: #263852;
            }
            QLabel#dropTitle:disabled { color: #778499; }
            QLabel#dropSubtitle:disabled { color: #667387; }
            QPushButton#primaryButton,
            QPushButton#secondaryButton,
            QPushButton#ghostButton {
                min-height: 36px;
                padding: 0 15px;
                border-radius: 8px;
                font-weight: 600;
            }
            QPushButton#primaryButton {
                color: #ffffff;
                background: #3f7aec;
                border: 1px solid #5a8ff2;
            }
            QPushButton#primaryButton:hover { background: #4d86f4; }
            QPushButton#primaryButton:pressed { background: #3266ca; }
            QPushButton#primaryButton:disabled {
                color: #8591a4;
                background: #283447;
                border-color: #334156;
            }
            QPushButton#secondaryButton {
                color: #dfe7f2;
                background: #1a2331;
                border: 1px solid #3a475b;
            }
            QPushButton#secondaryButton:hover { background: #222e40; }
            QPushButton#secondaryButton:disabled {
                color: #718095;
                background: #151d29;
                border-color: #2d394b;
            }
            QPushButton#ghostButton {
                color: #78a7ff;
                background: transparent;
                border: 1px solid transparent;
                padding-left: 4px;
            }
            QPushButton#ghostButton:hover { background: #182947; }
            QProgressBar#conversionProgress {
                min-height: 6px;
                max-height: 6px;
                background: #283344;
                border: none;
                border-radius: 3px;
            }
            QProgressBar#conversionProgress::chunk {
                background: #5a93ff;
                border-radius: 3px;
            }
            QLabel#statusText { color: #9ca9bc; font-size: 12px; }
            QLabel#statusDot { background: #788599; border-radius: 4px; }
            QLabel#statusDot[state="working"] { background: #5a93ff; }
            QLabel#statusDot[state="success"] { background: #45bc7c; }
            QLabel#statusDot[state="error"] { background: #ef6a6a; }
        """

    def _set_status(self, message: str, state: str) -> None:
        self.status_label.setText(message)
        self.status_dot.setProperty("state", state)
        self.status_dot.style().unpolish(self.status_dot)
        self.status_dot.style().polish(self.status_dot)
        self.status_dot.update()

    def _sync_action_state(self) -> None:
        busy = self._thread is not None
        has_source = self.source_path is not None
        output_controls_enabled = has_source and not busy
        self.output_edit.setEnabled(output_controls_enabled)
        self.output_button.setEnabled(output_controls_enabled)
        ready = has_source and self.output_path is not None and not busy
        self.convert_button.setEnabled(ready)
        self.convert_action.setEnabled(ready)
        can_reveal = self.last_result is not None and self.last_result.exists()
        self.reveal_action.setEnabled(can_reveal)
        self.reveal_button.setEnabled(can_reveal)

    @Slot()
    def choose_pdf(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Choose a PDF",
            "",
            "PDF Files (*.pdf)",
        )
        if filename:
            self.load_pdf(filename)

    @Slot(str)
    def load_pdf(self, filename: str) -> None:
        if self._thread is not None:
            self._queued_source = filename
            return
        try:
            info = inspect_pdf(filename)
        except ConversionError as exc:
            QMessageBox.warning(self, "Unable to Open PDF", str(exc))
            return

        self.source_path = info.path
        self._source_info = info
        self.output_path = default_output_path(info.path)
        self.last_result = None
        page_word = "page" if info.page_count == 1 else "pages"
        mixed_text = " · mixed ratios, fitted with margins" if info.has_mixed_page_ratios else ""
        metadata = (
            f"{info.page_count} {page_word} · {info.aspect_label} aspect ratio"
            f"{mixed_text}"
        )
        self.drop_area.set_selected_file(info.path, metadata)
        self.output_edit.setText(str(self.output_path))
        self.reveal_button.setVisible(False)
        self.progress_bar.setVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._set_status("Ready to convert", "ready")
        self.update_estimate()
        self._sync_action_state()

    @Slot()
    def choose_output(self) -> None:
        if self.output_path is None:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save PowerPoint Presentation",
            str(self.output_path),
            "PowerPoint Presentation (*.pptx)",
        )
        if filename:
            path = Path(filename)
            if path.suffix.lower() != ".pptx":
                path = path.with_suffix(".pptx")
            self.output_edit.setText(str(path))

    @Slot(str)
    def _output_text_changed(self, text: str) -> None:
        self.output_path = Path(text).expanduser() if text.strip() else None
        self._sync_action_state()

    @Slot()
    def update_estimate(self) -> None:
        if self._source_info is None:
            self.estimate_label.setText("Estimated first page: —")
            return
        dpi = int(self.quality_combo.currentData())
        width, height = self._source_info.pixel_size_at(dpi)
        self.estimate_label.setText(
            f"Estimated first page: {width:,} × {height:,} px"
        )

    def _confirm_replace(self, destination: Path) -> bool:
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Question)
        dialog.setWindowTitle("Replace Existing File?")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(
            f"A file named “{destination.name}” already exists. "
            "Do you want to replace it?"
        )
        cancel_button = dialog.addButton(QMessageBox.StandardButton.Cancel)
        replace_button = dialog.addButton("Replace", QMessageBox.ButtonRole.AcceptRole)
        dialog.setDefaultButton(cancel_button)
        dialog.exec()
        return dialog.clickedButton() is replace_button

    @Slot()
    def start_conversion(self) -> None:
        if self.source_path is None or self.output_path is None:
            return
        destination = self.output_path.expanduser().resolve()
        if destination.suffix.lower() != ".pptx":
            QMessageBox.warning(
                self,
                "Invalid Output Path",
                "The output file must use the .pptx extension.",
            )
            return
        if not destination.parent.is_dir():
            QMessageBox.warning(
                self,
                "Invalid Output Path",
                "The output folder could not be found.",
            )
            return
        if destination.exists() and destination.is_dir():
            QMessageBox.warning(
                self,
                "Invalid Output Path",
                "The output path points to a folder. Choose a PowerPoint file name.",
            )
            return
        overwrite = False
        if destination.exists():
            if not self._confirm_replace(destination):
                return
            overwrite = True

        self._cancel_event = threading.Event()
        self._thread = QThread(self)
        self._worker = ConversionWorker(
            self.source_path,
            destination,
            int(self.quality_combo.currentData()),
            overwrite,
            self._cancel_event,
        )
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.cancelled.connect(self._on_cancelled)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._worker.cancelled.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread_finished)

        self._set_busy(True)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(True)
        self._set_status("Starting conversion…", "working")
        self._thread.start()

    @Slot(str, int, int, str)
    def _on_progress(self, phase: str, completed: int, total: int, message: str) -> None:
        if phase in {"opening", "finalizing"}:
            self.progress_bar.setRange(0, 0)
        elif total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(completed)
        self._set_status(message, "working")

    @Slot(str)
    def _on_finished(self, output: str) -> None:
        self.last_result = Path(output)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self._set_status(f"Done — {self.last_result.name}", "success")
        self.reveal_button.setVisible(True)
        self._sync_action_state()

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self.progress_bar.setVisible(False)
        self._set_status("Conversion failed", "error")
        QMessageBox.critical(self, "Conversion Failed", message)

    @Slot()
    def _on_cancelled(self) -> None:
        self.progress_bar.setVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._set_status("Conversion canceled", "ready")

    @Slot()
    def _thread_finished(self) -> None:
        thread = self._thread
        self._thread = None
        self._worker = None
        self._cancel_event = None
        if thread is not None:
            thread.deleteLater()
        self._set_busy(False)
        if self._close_when_done:
            self._close_when_done = False
            self.close()
            return
        queued_source = self._queued_source
        self._queued_source = None
        if queued_source is not None:
            self.load_pdf(queued_source)

    def _set_busy(self, busy: bool) -> None:
        self.drop_area.setEnabled(not busy)
        self.quality_combo.setEnabled(not busy)
        self.open_action.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        self._sync_action_state()

    @Slot()
    def cancel_conversion(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
            self.cancel_button.setEnabled(False)
            self._set_status("Finishing the current page, then canceling…", "working")

    @Slot()
    def reveal_result(self) -> None:
        if self.last_result is None:
            self._sync_action_state()
            return
        if not self.last_result.exists():
            self.last_result = None
            self.reveal_button.setVisible(False)
            self._set_status("The converted file is no longer available.", "error")
            self._sync_action_state()
            return
        if not show_in_folder(self.last_result):
            self._set_status("Could not open the output folder.", "error")

    def _confirm_cancel_and_quit(self) -> bool:
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Question)
        dialog.setWindowTitle("Cancel Conversion?")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText("Do you want to cancel the current conversion and quit the app?")
        keep_button = dialog.addButton(
            "Keep Converting",
            QMessageBox.ButtonRole.RejectRole,
        )
        quit_button = dialog.addButton(
            "Cancel Conversion and Quit",
            QMessageBox.ButtonRole.DestructiveRole,
        )
        dialog.setDefaultButton(keep_button)
        dialog.exec()
        return dialog.clickedButton() is quit_button

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._thread is not None:
            if self._confirm_cancel_and_quit():
                self._close_when_done = True
                self.cancel_conversion()
            event.ignore()
            return
        event.accept()


def main() -> int:
    application = RastrioApplication(sys.argv)
    application.setOrganizationName("sangwonlee")

    app_icon = QIcon(str(resource_path(APP_ICON_NAME)))
    if not app_icon.isNull():
        application.setWindowIcon(app_icon)

    window = MainWindow()
    window.setWindowIcon(app_icon)
    application.file_open_requested.connect(window.load_pdf)

    pending_paths = [Path(path) for path in application.pending_files]
    application.pending_files.clear()
    application.file_delivery_enabled = True

    style_hints = application.styleHints()
    window.apply_color_scheme(style_hints.colorScheme())
    style_hints.colorSchemeChanged.connect(window.apply_color_scheme)

    window.show()
    if window.windowHandle() is not None and not app_icon.isNull():
        window.windowHandle().setIcon(app_icon)

    initial_paths = [
        Path(argument)
        for argument in sys.argv[1:]
        if not argument.startswith("-") and Path(argument).suffix.lower() == ".pdf"
    ]
    for path in [*initial_paths, *pending_paths]:
        if path.is_file():
            window.load_pdf(str(path))
            break

    return application.exec()
