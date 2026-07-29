from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from pptx import Presentation
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import (
    QAccessible,
    QAccessibleActionInterface,
    QFileOpenEvent,
    QFont,
    QIcon,
)
from PySide6.QtWidgets import QBoxLayout, QLabel

import rastrio_app.gui as gui_module
from rastrio_app.gui import (
    ChevronComboBox,
    DropArea,
    MainWindow,
    RastrioApplication,
    legal_resource_path,
    read_legal_document,
    resource_path,
    show_in_folder,
)


@pytest.fixture(scope="module")
def application() -> RastrioApplication:
    existing = RastrioApplication.instance()
    if existing is not None:
        assert isinstance(existing, RastrioApplication)
        return existing
    return RastrioApplication(["pytest"])


@pytest.fixture
def captured_critical_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[str, str]]:
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(
        gui_module.QMessageBox,
        "critical",
        lambda _parent, title, message: messages.append((title, message)),
    )
    return messages


def make_pdf(path: Path) -> None:
    document = pymupdf.open()
    for page_number in range(1, 4):
        page = document.new_page(width=160, height=90)
        page.insert_text((16, 28), f"Slide {page_number}", fontsize=12)
    document.save(path)
    document.close()


def test_rastrio_brand_is_consistent(
    application: RastrioApplication,
) -> None:
    assert application.applicationName() == "Rastrio"
    assert application.applicationDisplayName() == "Rastrio"

    window = MainWindow()
    assert window.windowTitle() == "Rastrio"
    assert window.quit_action.text() == "Quit Rastrio"
    assert window.about_action.text() == "About Rastrio"
    assert window.notices_action.text() == "Open Source Notices…"
    assert window.privacy_action.text() == "Privacy…"
    assert window.reveal_action.text() == "Show in Folder"
    assert window.about_action.menuRole() == window.about_action.MenuRole.AboutRole
    hero_title = window.findChild(QLabel, "heroTitle")
    assert hero_title is not None
    assert hero_title.text() == "Rastrio"
    window.close()
    application.processEvents()


@pytest.mark.parametrize(
    ("platform_name", "expected_modifier"),
    [
        ("darwin", Qt.KeyboardModifier.MetaModifier),
        ("win32", Qt.KeyboardModifier.ControlModifier),
        ("linux", Qt.KeyboardModifier.ControlModifier),
    ],
)
def test_conversion_shortcut_uses_platform_primary_modifier(
    application: RastrioApplication,
    monkeypatch: pytest.MonkeyPatch,
    platform_name: str,
    expected_modifier: Qt.KeyboardModifier,
) -> None:
    monkeypatch.setattr(gui_module.sys, "platform", platform_name)
    window = MainWindow()

    combination = window.convert_action.shortcut()[0]
    assert combination.keyboardModifiers() == expected_modifier
    assert combination.key() == Qt.Key.Key_Return

    window.close()
    application.processEvents()


def test_windows_onedir_resources_are_resolved_from_internal_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    distribution = tmp_path / "Rastrio portable"
    internal = distribution / "_internal"
    asset = internal / "assets" / "windows-test.png"
    legal_document = internal / "legal" / "WINDOWS_TEST.md"
    asset.parent.mkdir(parents=True)
    legal_document.parent.mkdir(parents=True)
    asset.write_bytes(b"asset")
    legal_document.write_text("legal", encoding="utf-8")

    monkeypatch.delattr(gui_module.sys, "_MEIPASS", raising=False)
    monkeypatch.setattr(gui_module.sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        gui_module.sys,
        "executable",
        str(distribution / "Rastrio.exe"),
    )
    monkeypatch.setattr(gui_module.sys, "platform", "win32")

    assert resource_path("windows-test.png") == asset
    assert legal_resource_path("WINDOWS_TEST.md") == legal_document


@pytest.mark.skipif(
    gui_module.sys.platform != "win32",
    reason="Windows Qt icon integration is unavailable",
)
def test_windows_application_icon_is_loadable_by_qt(
    application: RastrioApplication,
) -> None:
    assert gui_module.APP_ICON_NAME == "Rastrio.ico"
    icon_path = resource_path(gui_module.APP_ICON_NAME)
    assert icon_path.is_file()
    icon = QIcon(str(icon_path))
    assert not icon.isNull()
    assert not icon.pixmap(32, 32).isNull()


@pytest.mark.parametrize(
    ("start_result", "expected"),
    [
        (True, True),
        (False, False),
        ((True, 1234), True),
        ((False, 0), False),
    ],
)
def test_show_in_folder_normalizes_qprocess_result_and_preserves_windows_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    start_result: object,
    expected: bool,
) -> None:
    result = tmp_path / "한글 folder, with spaces" / "slides, final.pptx"
    result.parent.mkdir()
    result.write_bytes(b"pptx")
    explorer = tmp_path / "Windows" / "explorer.exe"
    explorer.parent.mkdir()
    explorer.write_bytes(b"fixture")
    calls: list[tuple[str, list[str]]] = []

    class FakeProcess:
        @staticmethod
        def startDetached(program: str, arguments: list[str]) -> object:
            calls.append((program, arguments))
            return start_result

    monkeypatch.setattr(gui_module.sys, "platform", "win32")
    monkeypatch.setattr(gui_module, "QProcess", FakeProcess)
    monkeypatch.setattr(gui_module, "_windows_explorer_path", lambda: explorer)

    assert show_in_folder(result) is expected
    assert len(calls) == 1
    program, arguments = calls[0]
    assert Path(program).resolve() == explorer.resolve()
    assert len(arguments) == 1
    selector, selected_path = arguments[0].split(",", 1)
    assert selector == "/select"
    assert Path(gui_module.QDir.fromNativeSeparators(selected_path)).resolve() == (
        result.resolve()
    )


def test_show_in_folder_fails_without_a_trusted_windows_explorer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = tmp_path / "slides.pptx"
    result.write_bytes(b"pptx")
    calls: list[bool] = []

    class FakeProcess:
        @staticmethod
        def startDetached(_program: str, _arguments: list[str]) -> bool:
            calls.append(True)
            return True

    monkeypatch.setattr(gui_module.sys, "platform", "win32")
    monkeypatch.setattr(gui_module, "QProcess", FakeProcess)
    monkeypatch.setattr(gui_module, "_windows_explorer_path", lambda: None)

    assert not show_in_folder(result)
    assert calls == []


@pytest.mark.skipif(
    gui_module.sys.platform != "win32",
    reason="Windows directory API is unavailable",
)
def test_windows_explorer_path_is_absolute_and_exists() -> None:
    explorer = gui_module._windows_explorer_path()

    assert explorer is not None
    assert explorer.is_absolute()
    assert explorer.is_file()
    assert explorer.name.casefold() == "explorer.exe"


def test_show_in_folder_uses_finder_on_macos(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = tmp_path / "slides.pptx"
    result.write_bytes(b"pptx")
    calls: list[tuple[str, list[str]]] = []

    class FakeProcess:
        @staticmethod
        def startDetached(program: str, arguments: list[str]) -> tuple[bool, int]:
            calls.append((program, arguments))
            return True, 99

    monkeypatch.setattr(gui_module.sys, "platform", "darwin")
    monkeypatch.setattr(gui_module, "QProcess", FakeProcess)

    assert show_in_folder(result)
    assert len(calls) == 1
    program, arguments = calls[0]
    assert program == "/usr/bin/open"
    assert len(arguments) == 2
    assert arguments[0] == "-R"
    assert Path(arguments[1]).resolve() == result.resolve()


def test_show_in_folder_opens_parent_on_other_platforms(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = tmp_path / "slides.pptx"
    result.write_bytes(b"pptx")
    opened_urls = []

    class FakeDesktopServices:
        @staticmethod
        def openUrl(url):  # type: ignore[no-untyped-def]
            opened_urls.append(url)
            return True

    monkeypatch.setattr(gui_module.sys, "platform", "linux")
    monkeypatch.setattr(gui_module, "QDesktopServices", FakeDesktopServices)

    assert show_in_folder(result)
    assert len(opened_urls) == 1
    assert opened_urls[0].isLocalFile()
    assert Path(opened_urls[0].toLocalFile()).resolve() == tmp_path.resolve()


@pytest.mark.parametrize("size", [(500, 400), (760, 680)])
@pytest.mark.parametrize("scheme", [Qt.ColorScheme.Light, Qt.ColorScheme.Dark])
def test_window_content_remains_accessible_at_supported_sizes(
    application: RastrioApplication,
    size: tuple[int, int],
    scheme: Qt.ColorScheme,
) -> None:
    original_font = QFont(application.font())
    window: MainWindow | None = None
    try:
        if size == (500, 400):
            large_font = QFont(original_font)
            large_font.setPointSize(17)
            application.setFont(large_font)

        window = MainWindow()
        window.apply_color_scheme(scheme)
        if size == (500, 400):
            window.quality_combo.setCurrentIndex(window.quality_combo.count() - 1)
            window.estimate_label.setText(
                "Estimated first page: 123,456 × 123,456 px"
            )
            window.output_edit.setText(
                str(
                    Path.home()
                    / "Presentations with a deliberately long folder name"
                    / "A deliberately long presentation filename.pptx"
                )
            )
            window.status_label.setText(
                "Finishing the current page, then preparing the PowerPoint file…"
            )
            window.reveal_button.setVisible(True)
        window.resize(*size)
        window.show()
        application.processEvents()

        assert not window.grab().isNull()
        assert window.scroll_area.frameWidth() == 0
        assert window.scroll_area.widget().width() <= (
            window.scroll_area.viewport().width()
        )
        assert window.scroll_area.horizontalScrollBar().maximum() == 0
        if size == (500, 400):
            assert window.scroll_area.verticalScrollBar().maximum() > 0
            assert (
                window.action_layout.direction()
                == QBoxLayout.Direction.TopToBottom
            )
            buttons = (
                window.reveal_button,
                window.cancel_button,
                window.convert_button,
            )
        else:
            assert (
                window.action_layout.direction()
                == QBoxLayout.Direction.LeftToRight
            )
            buttons = (window.convert_button,)
        for button in buttons:
            window.scroll_area.ensureWidgetVisible(button)
            application.processEvents()
            viewport = window.scroll_area.viewport()
            assert button.isVisibleTo(viewport)
            assert button.width() >= button.minimumSizeHint().width()
            top_left = button.mapTo(viewport, QPoint(0, 0))
            assert top_left.x() >= 0
            assert top_left.x() + button.width() <= viewport.width()
    finally:
        if window is not None:
            window.close()
        application.setFont(original_font)
        application.processEvents()


def test_action_layout_reflows_with_the_viewport(
    application: RastrioApplication,
) -> None:
    window = MainWindow()
    window.show()
    try:
        window.resize(760, 680)
        application.processEvents()
        assert (
            window.action_layout.direction()
            == QBoxLayout.Direction.LeftToRight
        )

        window.resize(500, 400)
        application.processEvents()
        assert (
            window.action_layout.direction()
            == QBoxLayout.Direction.TopToBottom
        )

        window.resize(760, 680)
        application.processEvents()
        assert (
            window.action_layout.direction()
            == QBoxLayout.Direction.LeftToRight
        )
    finally:
        window.close()
        application.processEvents()


def test_legal_documents_are_available_from_source_tree() -> None:
    notices = read_legal_document("THIRD_PARTY_NOTICES.md")
    privacy = read_legal_document("PRIVACY.md")

    assert "PyMuPDF" in notices
    assert "Qt" in notices
    assert "upload documents" in " ".join(privacy.split())


def test_window_switches_light_and_dark_styles(
    application: RastrioApplication,
) -> None:
    window = MainWindow()
    window.apply_color_scheme(Qt.ColorScheme.Light)
    assert "#f2f5fa" in window.styleSheet()
    window.apply_color_scheme(Qt.ColorScheme.Dark)
    assert "#0b1018" in window.styleSheet()
    window.close()
    application.processEvents()


def test_output_controls_require_a_source_pdf(
    application: RastrioApplication,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source-required.pdf"
    make_pdf(source)
    window = MainWindow()

    assert window.source_path is None
    assert not window.output_edit.isEnabled()
    assert not window.output_button.isEnabled()
    assert not window.convert_button.isEnabled()

    window.load_pdf(str(source))
    assert window.source_path == source
    assert window.output_edit.isEnabled()
    assert window.output_button.isEnabled()
    assert window.convert_button.isEnabled()

    window.close()
    application.processEvents()


@pytest.mark.parametrize("scheme", [Qt.ColorScheme.Light, Qt.ColorScheme.Dark])
def test_quality_selector_has_a_seamless_custom_chevron(
    application: RastrioApplication,
    scheme: Qt.ColorScheme,
) -> None:
    window = MainWindow()
    window.apply_color_scheme(scheme)
    window.show()
    application.processEvents()

    combo = window.quality_combo
    assert isinstance(combo, ChevronComboBox)
    assert "QComboBox#qualityCombo::drop-down" in window.styleSheet()
    assert "QComboBox#qualityCombo::down-arrow" in window.styleSheet()

    image = combo.grab().toImage()
    center_y = image.height() // 2
    field_color = image.pixelColor(image.width() // 2, center_y)
    drop_area_color = image.pixelColor(image.width() - 30, center_y)
    channel_delta = max(
        abs(field_color.red() - drop_area_color.red()),
        abs(field_color.green() - drop_area_color.green()),
        abs(field_color.blue() - drop_area_color.blue()),
    )
    assert channel_delta <= 2

    chevron_pixels = 0
    for y in range(center_y - 7, center_y + 8):
        for x in range(image.width() - 30, image.width() - 7):
            color = image.pixelColor(x, y)
            if max(
                abs(color.red() - field_color.red()),
                abs(color.green() - field_color.green()),
                abs(color.blue() - field_color.blue()),
            ) > 25:
                chevron_pixels += 1
    assert chevron_pixels >= 16

    window.close()
    application.processEvents()


@pytest.mark.parametrize("scheme", [Qt.ColorScheme.Light, Qt.ColorScheme.Dark])
def test_brand_icon_renders_in_each_startup_scheme(
    application: RastrioApplication,
    scheme: Qt.ColorScheme,
) -> None:
    window = MainWindow()
    window.apply_color_scheme(scheme)
    window.show()
    application.processEvents()
    brand_image = window.brand_icon.grab().toImage()
    bright_pixels = sum(
        1
        for y in range(brand_image.height())
        for x in range(brand_image.width())
        if min(brand_image.pixelColor(x, y).getRgb()[:3]) > 180
    )
    assert bright_pixels > 300
    window.close()
    application.processEvents()


def test_drop_area_exposes_button_role_and_press_action(
    application: RastrioApplication,
) -> None:
    drop_area = DropArea()
    drop_area.show()
    application.processEvents()
    requested: list[bool] = []
    drop_area.browse_requested.connect(lambda: requested.append(True))

    interface = QAccessible.queryAccessibleInterface(drop_area)
    assert interface is not None
    assert interface.role() == QAccessible.Role.Button
    action_interface = interface.actionInterface()
    assert action_interface is not None
    press_action = QAccessibleActionInterface.pressAction()
    assert press_action in action_interface.actionNames()
    action_interface.doAction(press_action)
    deadline = time.monotonic() + 0.5
    while not requested and time.monotonic() < deadline:
        application.processEvents()
        time.sleep(0.01)
    assert requested == [True]

    drop_area.close()
    application.processEvents()


@pytest.mark.parametrize("scheme", [Qt.ColorScheme.Light, Qt.ColorScheme.Dark])
def test_busy_controls_are_disabled_and_visually_distinct(
    application: RastrioApplication,
    scheme: Qt.ColorScheme,
    tmp_path: Path,
) -> None:
    source = tmp_path / f"busy-{scheme.name}.pdf"
    make_pdf(source)
    window = MainWindow()
    window.apply_color_scheme(scheme)
    window.show()
    window.load_pdf(str(source))
    application.processEvents()
    assert window.output_edit.isEnabled()
    assert window.output_button.isEnabled()

    combo_active = window.quality_combo.grab().toImage().pixelColor(
        window.quality_combo.width() // 2,
        window.quality_combo.height() // 2,
    )
    output_active = window.output_edit.grab().toImage().pixelColor(
        window.output_edit.width() // 2,
        window.output_edit.height() // 2,
    )
    drop_active = window.drop_area.grab().toImage().pixelColor(10, 10)

    window._thread = object()  # type: ignore[assignment]
    window._set_busy(True)
    application.processEvents()
    assert not window.drop_area.isEnabled()
    assert not window.quality_combo.isEnabled()
    assert not window.output_edit.isEnabled()
    assert not window.output_button.isEnabled()
    assert window.cancel_button.isEnabled()

    combo_disabled = window.quality_combo.grab().toImage().pixelColor(
        window.quality_combo.width() // 2,
        window.quality_combo.height() // 2,
    )
    output_disabled = window.output_edit.grab().toImage().pixelColor(
        window.output_edit.width() // 2,
        window.output_edit.height() // 2,
    )
    drop_disabled = window.drop_area.grab().toImage().pixelColor(10, 10)
    assert combo_disabled != combo_active
    assert output_disabled != output_active
    assert drop_disabled != drop_active

    window._thread = None
    window._set_busy(False)
    assert window.output_edit.isEnabled()
    assert window.output_button.isEnabled()
    window.close()
    application.processEvents()


def test_focus_chain_includes_dynamic_reveal_button(
    application: RastrioApplication,
    tmp_path: Path,
) -> None:
    source = tmp_path / "focus-chain.pdf"
    result = tmp_path / "focus-chain.pptx"
    make_pdf(source)
    result.write_bytes(b"pptx")
    window = MainWindow()
    window.load_pdf(str(source))
    window.last_result = result
    window.reveal_button.setVisible(True)
    window._sync_action_state()
    window.cancel_button.setEnabled(True)
    window.show()
    application.processEvents()

    window.output_button.setFocus()
    assert window.focusWidget() is window.output_button
    assert window.focusNextChild()
    assert window.focusWidget() is window.reveal_button
    assert window.focusNextChild()
    assert window.focusWidget() is window.cancel_button
    assert window.focusNextChild()
    assert window.focusWidget() is window.convert_button

    window.close()
    application.processEvents()


def test_loading_pdf_resets_progress_and_reuses_cached_inspection(
    application: RastrioApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "cached-info.pdf"
    make_pdf(source)
    real_inspect_pdf = gui_module.inspect_pdf
    inspected: list[Path] = []

    def counting_inspect_pdf(path: str | Path):  # type: ignore[no-untyped-def]
        inspected.append(Path(path))
        return real_inspect_pdf(path)

    monkeypatch.setattr(gui_module, "inspect_pdf", counting_inspect_pdf)
    window = MainWindow()
    window.show()
    window.progress_bar.setRange(0, 100)
    window.progress_bar.setValue(100)
    window.progress_bar.setVisible(True)
    application.processEvents()

    window.load_pdf(str(source))
    assert inspected == [source]
    assert window._source_info is not None
    assert window._source_info.path == source
    assert window.progress_bar.isHidden()
    assert window.progress_bar.minimum() == 0
    assert window.progress_bar.maximum() == 100
    assert window.progress_bar.value() == 0

    initial_estimate = window.estimate_label.text()
    window.quality_combo.setCurrentIndex(2)
    window.update_estimate()
    assert window.estimate_label.text() != initial_estimate
    assert inspected == [source]

    window.close()
    application.processEvents()


def test_failure_and_cancel_handlers_clear_progress(
    application: RastrioApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow()
    window.show()
    messages: list[str] = []
    monkeypatch.setattr(
        gui_module.QMessageBox,
        "critical",
        lambda _parent, _title, message: messages.append(message),
    )

    window.progress_bar.setVisible(True)
    window._on_failed("rendering failed")
    assert window.progress_bar.isHidden()
    assert window.status_label.text() == "Conversion failed"
    assert messages == ["rendering failed"]

    window.progress_bar.setRange(0, 3)
    window.progress_bar.setValue(2)
    window.progress_bar.setVisible(True)
    window._on_cancelled()
    assert window.progress_bar.isHidden()
    assert window.progress_bar.minimum() == 0
    assert window.progress_bar.maximum() == 100
    assert window.progress_bar.value() == 0
    assert window.status_label.text() == "Conversion canceled"

    window.close()
    application.processEvents()


def test_reveal_controls_clear_a_result_deleted_outside_the_app(
    application: RastrioApplication,
    tmp_path: Path,
) -> None:
    result = tmp_path / "converted.pptx"
    result.write_bytes(b"pptx")
    window = MainWindow()
    window.last_result = result
    window.reveal_button.setVisible(True)
    window._sync_action_state()

    assert window.reveal_action.isEnabled()
    assert window.reveal_button.isEnabled()

    result.unlink()
    window.reveal_result()

    assert window.last_result is None
    assert not window.reveal_action.isEnabled()
    assert not window.reveal_button.isEnabled()
    assert window.reveal_button.isHidden()
    assert window.status_label.text() == "The converted file is no longer available."
    assert window.status_dot.property("state") == "error"

    window.close()
    application.processEvents()


@pytest.mark.parametrize(
    ("opened", "expected_status"),
    [
        (True, "Ready"),
        (False, "Could not open the output folder."),
    ],
)
def test_reveal_result_uses_platform_folder_helper(
    application: RastrioApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    opened: bool,
    expected_status: str,
) -> None:
    result = tmp_path / "converted.pptx"
    result.write_bytes(b"pptx")
    revealed: list[Path] = []
    monkeypatch.setattr(
        gui_module,
        "show_in_folder",
        lambda path: revealed.append(path) or opened,
    )
    window = MainWindow()
    window.last_result = result

    window.reveal_result()

    assert revealed == [result]
    assert window.status_label.text() == expected_status

    window.close()
    application.processEvents()


def test_directory_output_is_rejected_before_replace_prompt(
    application: RastrioApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "folder.pptx"
    make_pdf(source)
    destination.mkdir()

    window = MainWindow()
    window.load_pdf(str(source))
    window.output_edit.setText(str(destination))
    warnings: list[tuple[str, str]] = []
    replace_prompts: list[Path] = []
    monkeypatch.setattr(
        gui_module.QMessageBox,
        "warning",
        lambda _parent, title, message: warnings.append((title, message)),
    )
    monkeypatch.setattr(
        window,
        "_confirm_replace",
        lambda path: replace_prompts.append(path) or True,
    )

    window.start_conversion()

    assert warnings == [
        (
            "Invalid Output Path",
            "The output path points to a folder. Choose a PowerPoint file name.",
        )
    ]
    assert replace_prompts == []
    assert window._thread is None
    assert destination.is_dir()

    window.close()
    application.processEvents()


def test_macos_file_open_events_are_buffered_then_delivered(
    application: RastrioApplication,
    tmp_path: Path,
) -> None:
    source = tmp_path / "finder-open.pdf"
    make_pdf(source)
    received: list[str] = []

    application.pending_files.clear()
    application.file_delivery_enabled = False
    assert application.event(QFileOpenEvent(str(source)))
    assert application.pending_files == [str(source)]

    def receive(path: str) -> None:
        received.append(path)

    application.file_open_requested.connect(receive)
    try:
        application.pending_files.clear()
        application.file_delivery_enabled = True
        assert application.event(QFileOpenEvent(str(source)))
        assert received == [str(source)]
        assert application.pending_files == []
    finally:
        application.file_open_requested.disconnect(receive)
        application.file_delivery_enabled = False
        application.pending_files.clear()


def test_gui_conversion_worker_completes(
    application: RastrioApplication,
    tmp_path: Path,
    captured_critical_messages: list[tuple[str, str]],
) -> None:
    source = tmp_path / "slides.pdf"
    destination = tmp_path / "slides.pptx"
    make_pdf(source)

    window = MainWindow()
    window.apply_color_scheme(Qt.ColorScheme.Light)
    window.show()
    application.processEvents()
    window.load_pdf(str(source))
    window.start_conversion()

    deadline = time.monotonic() + 15
    while window._thread is not None and time.monotonic() < deadline:
        application.processEvents()
        time.sleep(0.01)

    assert not captured_critical_messages, (
        "Conversion worker reported an error:\n"
        + "\n\n".join(
            f"{title}: {message}"
            for title, message in captured_critical_messages
        )
    )
    assert window._thread is None
    assert window.last_result == destination
    assert destination.is_file()
    assert window.status_label.text() == "Done — slides.pptx"
    assert window.reveal_button.isVisibleTo(window)
    assert len(Presentation(destination).slides) == 3

    window.close()
    application.processEvents()


def test_pdf_open_is_queued_while_conversion_is_running(
    application: RastrioApplication,
    tmp_path: Path,
    captured_critical_messages: list[tuple[str, str]],
) -> None:
    first_source = tmp_path / "first.pdf"
    second_source = tmp_path / "second.pdf"
    first_destination = tmp_path / "first.pptx"
    make_pdf(first_source)
    make_pdf(second_source)

    window = MainWindow()
    window.show()
    application.processEvents()
    window.load_pdf(str(first_source))
    window.start_conversion()
    window.load_pdf(str(second_source))

    deadline = time.monotonic() + 15
    while window._thread is not None and time.monotonic() < deadline:
        application.processEvents()
        time.sleep(0.01)

    assert not captured_critical_messages, (
        "Conversion worker reported an error:\n"
        + "\n\n".join(
            f"{title}: {message}"
            for title, message in captured_critical_messages
        )
    )
    assert window._thread is None
    assert first_destination.is_file()
    assert len(Presentation(first_destination).slides) == 3
    assert window.source_path == second_source
    assert window.output_path == second_source.with_suffix(".pptx")
    assert window.status_label.text() == "Ready to convert"
    assert window.progress_bar.isHidden()
    assert window.progress_bar.value() == 0

    window.close()
    application.processEvents()
