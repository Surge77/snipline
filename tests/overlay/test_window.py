"""Overlay painting geometry.

The offscreen platform reports one screen, so what the overlay *looks like* is a manual
check. What is asserted here is the arithmetic behind it, which is where the mistakes
actually are: a dim band drawn one pixel too far in covers the edge of the selection, so the
user lines their crop up against pixels the app is lying about.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QRegion
from PySide6.QtWidgets import QApplication

from snipline.capture.fake_backend import FakeBackend
from snipline.overlay.controller import OverlayController
from snipline.overlay.window import OverlayWindow
from snipline.platform.geometry import MonitorInfo, PhysicalRect

DESKTOP = PhysicalRect(0, 0, 800, 600)
MONITORS = [MonitorInfo(0, DESKTOP, DESKTOP, 1.0, True)]


def _window(qapp: QApplication) -> tuple[OverlayController, OverlayWindow]:
    controller = OverlayController(frozen=FakeBackend().grab(DESKTOP), monitors=MONITORS)
    windows = controller.build_windows()
    assert windows
    return controller, windows[0]


def test_the_dim_bands_never_cover_the_selection(qapp: QApplication) -> None:
    controller, window = _window(qapp)
    try:
        selection = QRect(100, 80, 240, 160)

        for band in window.surrounding_bands(selection):
            assert not band.intersects(selection), band
    finally:
        controller.close()


def test_the_dim_bands_cover_everything_outside_the_selection(qapp: QApplication) -> None:
    # The complement matters as much as the overlap: a gap is an undimmed strip that reads
    # as part of the selection.
    controller, window = _window(qapp)
    try:
        full = window.rect()
        selection = QRect(100, 80, 240, 160)

        # QRegion, not QRect.united(): a bounding rectangle would hide a gap between bands.
        covered = QRegion()
        for band in window.surrounding_bands(selection):
            covered = covered.united(QRegion(band))

        assert covered == QRegion(full).subtracted(QRegion(selection))
    finally:
        controller.close()


def test_a_selection_flush_against_an_edge_produces_no_negative_band(
    qapp: QApplication,
) -> None:
    controller, window = _window(qapp)
    try:
        full = window.rect()
        selection = QRect(0, 0, full.width(), full.height())

        for band in window.surrounding_bands(selection):
            assert band.width() >= 0
            assert band.height() >= 0
            assert band.isEmpty()
    finally:
        controller.close()


def test_a_partial_repaint_covers_the_size_label_beside_a_narrow_selection(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The label is as wide as its text. Beside a narrow selection it reaches past the fixed
    # chrome margin, and a repaint that only widened the selection by that margin left the
    # previous label's pixels on screen.
    controller, window = _window(qapp)
    try:
        font = window.font()
        font.setPointSize(48)  # make the label far wider than the chrome margin
        window.setFont(font)

        model = controller.model
        model.begin(300, 300)
        model.update(302, 500)
        window.refresh()  # first paint of a selection: full-window update
        previous = window.label_box(QRect(300, 300, 2, 200))

        regions: list[QRect] = []
        monkeypatch.setattr(window, "update", regions.append)
        model.update(303, 520)
        window.refresh()
        current = window.label_box(QRect(300, 300, 3, 220))

        assert previous is not None and current is not None
        # The label must overflow the margin, or this test exercises nothing.
        assert current.right() > 303 + 64
        assert len(regions) == 1
        assert regions[0].contains(previous)
        assert regions[0].contains(current)
    finally:
        controller.close()
