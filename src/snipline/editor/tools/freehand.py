"""Freehand drawing.

Points are accumulated during the drag and appended to the path. Mouse move events already
arrive coalesced by Qt, so no additional smoothing is applied -- a hand-drawn circle should
look hand-drawn rather than be silently corrected into something the user did not draw.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPathItem,
    QStyleOptionGraphicsItem,
    QWidget,
)

from snipline.editor.style import DEFAULT_STYLE, ToolStyle

__all__ = ["FreehandItem", "FreehandTool"]

# Total path length below this was a click, not a stroke.
MIN_STROKE_LENGTH_PX = 4.0

# Points closer together than this add nothing visible but do add to the path's element
# count, which costs on every repaint of a long stroke.
MIN_POINT_SPACING_PX = 1.0


class FreehandItem(QGraphicsPathItem):
    """One continuous stroke.

    While the stroke is being drawn it is *live*: the item paints its private path itself
    and grows its bounds one point at a time. Publishing the path with ``setPath()`` on
    every move would recompute the bounds from every element, and because ``QPainterPath``
    is implicitly shared, the next ``lineTo()`` would then copy the whole path. A long
    stroke would get slower the longer it grew, which is exactly when drawing has to stay
    responsive. ``finish()`` publishes the path once, at the end.
    """

    def __init__(self, start: QPointF, style: ToolStyle) -> None:
        super().__init__()
        self._last = start
        self._count = 1
        self._length = 0.0
        # Extended by one segment per move rather than rebuilt from the full point list.
        self._path = QPainterPath(start)
        self._live = True
        self._extent = QRectF(start, start)

        pen = QPen(QColor(style.colour), style.width)
        pen.setCapStyle(pen.capStyle().RoundCap)
        pen.setJoinStyle(pen.joinStyle().RoundJoin)
        self.setPen(pen)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setPath(self._path)

    @property
    def point_count(self) -> int:
        return self._count

    @property
    def length(self) -> float:
        return self._length

    def add_point(self, point: QPointF) -> bool:
        """Extend the stroke. False when the point was too close to be worth keeping."""
        step = (point - self._last).manhattanLength()
        if step < MIN_POINT_SPACING_PX:
            return False

        self._path.lineTo(point)
        self._last = point
        self._count += 1
        self._length += step
        if self._live:
            grown = self._extent.united(QRectF(point, point))
            if grown != self._extent:
                self.prepareGeometryChange()
                self._extent = grown
            self.update()
        else:
            self.setPath(self._path)
        return True

    @property
    def is_live(self) -> bool:
        return self._live

    def finish(self) -> None:
        """End the stroke: publish the path once so hit-testing and selection see it."""
        if self._live:
            self._live = False
            self.setPath(self._path)

    def boundingRect(self) -> QRectF:  # noqa: N802 - Qt override
        if not self._live:
            return super().boundingRect()
        # Grown by half the pen (plus a pixel for antialiasing) so round caps are not clipped.
        half = self.pen().widthF() / 2 + 1
        return self._extent.adjusted(-half, -half, half, half)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        if not self._live:
            super().paint(painter, option, widget)
            return
        painter.setPen(self.pen())
        painter.drawPath(self._path)


class FreehandTool:
    name = "freehand"
    label = "Draw freehand"

    def __init__(self, style: ToolStyle = DEFAULT_STYLE) -> None:
        self._style = style
        self._item: FreehandItem | None = None

    @property
    def style(self) -> ToolStyle:
        return self._style

    def press(self, position: QPointF) -> QGraphicsItem | None:
        self._item = FreehandItem(position, self._style)
        return self._item

    def move(self, position: QPointF) -> None:
        if self._item is not None:
            self._item.add_point(position)

    def release(self, position: QPointF) -> QGraphicsItem | None:
        item = self._item
        self._item = None
        if item is None:
            return None

        item.add_point(position)
        item.finish()
        return item if item.length >= MIN_STROKE_LENGTH_PX else None
