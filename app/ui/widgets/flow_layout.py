"""Responsive wrapping layouts for Qt widgets (FlowLayout, SplitFlowLayout, inline groups)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLayout, QLayoutItem, QWidget


def make_inline_group(*widgets: QWidget, spacing: int = 6) -> QWidget:
    """Group related controls (e.g., segmented tab buttons) into one indivisible transparent strip."""
    box = QWidget()
    box.setProperty("transparent", True)
    box.setMinimumWidth(0)
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for w in widgets:
        layout.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
    return box


def make_flow_group(
    *widgets: QWidget,
    h_spacing: int = 6,
    v_spacing: int = 5,
    fill_single_row: bool = False,
) -> QWidget:
    """Wrap widgets in a transparent QWidget managed by FlowLayout (shrinkable inside SplitFlowLayout)."""
    box = QWidget()
    box.setProperty("transparent", True)
    box.setMinimumWidth(0)
    fl = FlowLayout(
        box,
        margin=0,
        h_spacing=h_spacing,
        v_spacing=v_spacing,
        fill_single_row=fill_single_row,
    )
    for w in widgets:
        fl.addWidget(w)
    return box


class FlowLayout(QLayout):
    """Horizontal wrapping layout with vertical row centering and optional single-row full-width fill."""

    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = 0,
        h_spacing: int = 6,
        v_spacing: int = 6,
        fill_single_row: bool = False,
        push_last_right: bool = False,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_space = h_spacing
        self._v_space = v_spacing
        self._fill_single_row = fill_single_row
        self._push_last_right = push_last_right
        if margin >= 0:
            self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self) -> None:
        item = self.takeAt(0)
        while item is not None:
            item = self.takeAt(0)

    def addItem(self, item: QLayoutItem) -> None:  # type: ignore[override]
        self._items.append(item)

    def count(self) -> int:  # type: ignore[override]
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:  # type: ignore[override]
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # type: ignore[override]
        return True

    def heightForWidth(self, width: int) -> int:  # type: ignore[override]
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # type: ignore[override]
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        visible = self._visible_items()
        if not visible:
            return QSize(0, 0)
        total_w = sum(it.sizeHint().width() for it in visible) + self._h_space * max(0, len(visible) - 1)
        max_h = max(it.sizeHint().height() for it in visible)
        m = self.contentsMargins()
        return QSize(total_w + m.left() + m.right(), max_h + m.top() + m.bottom())

    def minimumSize(self) -> QSize:  # type: ignore[override]
        size = QSize()
        for item in self._visible_items():
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _visible_items(self) -> list[QLayoutItem]:
        out: list[QLayoutItem] = []
        for item in self._items:
            w = item.widget()
            if w is not None and w.isHidden():
                continue
            out.append(item)
        return out

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        avail_w = max(0, effective.width())
        visible = self._visible_items()
        if not visible:
            return m.top() + m.bottom()

        # Group items into wrapped rows so every row can be cleanly vertically centered
        rows: list[list[tuple[QLayoutItem, QSize]]] = []
        cur_row: list[tuple[QLayoutItem, QSize]] = []
        cur_x = 0

        for item in visible:
            sz = item.sizeHint()
            w_need = sz.width()
            if cur_row and cur_x + self._h_space + w_need > avail_w:
                rows.append(cur_row)
                cur_row = [(item, sz)]
                cur_x = w_need
            else:
                if cur_row:
                    cur_x += self._h_space
                cur_row.append((item, sz))
                cur_x += w_need
        if cur_row:
            rows.append(cur_row)

        y = effective.y()
        for row_idx, row in enumerate(rows):
            row_h = max(sz.height() for _, sz in row)
            if not test_only:
                # Single-row full-width fill for segmented tab bars (Handover | Escalation | Ticket Details)
                if self._fill_single_row and len(rows) == 1 and avail_w > 0:
                    gaps = self._h_space * max(0, len(row) - 1)
                    total_pref = sum(sz.width() for _, sz in row)
                    extra = max(0, avail_w - gaps - total_pref)
                    base_add = extra // len(row)
                    rem = extra % len(row)
                    x = effective.x()
                    for idx, (item, sz) in enumerate(row):
                        draw_w = sz.width() + base_add + (1 if idx < rem else 0)
                        item_y = y + (row_h - sz.height()) // 2
                        item.setGeometry(QRect(QPoint(x, item_y), QSize(draw_w, sz.height())))
                        x += draw_w + self._h_space
                else:
                    x = effective.x()
                    for idx, (item, sz) in enumerate(row):
                        rem_w = max(0, effective.right() - x + 1)
                        draw_w = min(sz.width(), rem_w) if rem_w > 0 else sz.width()
                        if (
                            self._push_last_right
                            and len(rows) == 1
                            and len(row) > 1
                            and idx == len(row) - 1
                            and effective.right() - draw_w + 1 >= x
                        ):
                            draw_x = effective.right() - draw_w + 1
                        else:
                            draw_x = x
                        item_y = y + (row_h - sz.height()) // 2
                        item.setGeometry(QRect(QPoint(draw_x, item_y), QSize(draw_w, sz.height())))
                        x = draw_x + draw_w + self._h_space
            y += row_h
            if row_idx < len(rows) - 1:
                y += self._v_space

        return y - rect.y() + m.bottom()


class SplitFlowLayout(QLayout):
    """Space-between header layout (left + right): flush left/right on 1 row when wide, wraps intact when narrow."""

    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = 0,
        h_spacing: int = 10,
        v_spacing: int = 6,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_space = h_spacing
        self._v_space = v_spacing
        if margin >= 0:
            self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self) -> None:
        item = self.takeAt(0)
        while item is not None:
            item = self.takeAt(0)

    def addItem(self, item: QLayoutItem) -> None:  # type: ignore[override]
        self._items.append(item)

    def count(self) -> int:  # type: ignore[override]
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:  # type: ignore[override]
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # type: ignore[override]
        return True

    def heightForWidth(self, width: int) -> int:  # type: ignore[override]
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # type: ignore[override]
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def _visible_items(self) -> list[QLayoutItem]:
        out: list[QLayoutItem] = []
        for item in self._items:
            w = item.widget()
            if w is not None and w.isHidden():
                continue
            out.append(item)
        return out

    @staticmethod
    def _pref_size(item: QLayoutItem) -> QSize:
        """Return natural preferred size even for QLabel widgets with horizontal QSizePolicy.Ignored."""
        w = item.widget()
        if w is not None:
            sh = w.sizeHint()
            if sh.isValid() and sh.width() > 0:
                return sh
        return item.sizeHint()

    @staticmethod
    def _item_height_for_width(item: QLayoutItem, width: int) -> int:
        w = item.widget()
        if width > 0:
            if w is not None and w.hasHeightForWidth():
                h = w.heightForWidth(width)
                if h > 0:
                    return h
            if item.hasHeightForWidth():
                h = item.heightForWidth(width)
                if h > 0:
                    return h
        return SplitFlowLayout._pref_size(item).height()

    def sizeHint(self) -> QSize:  # type: ignore[override]
        vis = self._visible_items()
        if not vis:
            return QSize(0, 0)
        total_w = sum(self._pref_size(it).width() for it in vis) + self._h_space * max(0, len(vis) - 1)
        max_h = max(self._pref_size(it).height() for it in vis)
        m = self.contentsMargins()
        return QSize(total_w + m.left() + m.right(), max_h + m.top() + m.bottom())

    def minimumSize(self) -> QSize:  # type: ignore[override]
        size = QSize()
        for it in self._visible_items():
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        avail_w = max(0, eff.width())
        vis = self._visible_items()
        if not vis:
            return m.top() + m.bottom()

        if len(vis) == 1:
            it = vis[0]
            h = self._item_height_for_width(it, avail_w)
            if not test_only:
                it.setGeometry(QRect(eff.x(), eff.y(), avail_w, h))
            return m.top() + h + m.bottom()

        left_it, right_it = vis[0], vis[1]
        l_sz = self._pref_size(left_it)
        r_sz = self._pref_size(right_it)

        if avail_w > 0 and l_sz.width() + self._h_space + r_sz.width() <= avail_w:
            # Wide enough: flush LEFT and flush RIGHT on one clean vertically-centered row
            left_draw_w = max(l_sz.width(), avail_w - r_sz.width() - self._h_space)
            l_h = l_sz.height()
            row_h = max(l_h, r_sz.height())
            if not test_only:
                ly = eff.y() + (row_h - l_h) // 2
                ry = eff.y() + (row_h - r_sz.height()) // 2
                left_it.setGeometry(QRect(eff.x(), ly, left_draw_w, l_h))
                rx = eff.right() - r_sz.width() + 1
                right_it.setGeometry(QRect(rx, ry, r_sz.width(), r_sz.height()))
            return m.top() + row_h + m.bottom()

        # Compact: stack left full-width on row 1, right intact (or wrapping internally) on row 2
        l_w = avail_w if avail_w > 0 else l_sz.width()
        l_h = self._item_height_for_width(left_it, l_w)
        r_w = min(r_sz.width(), avail_w) if avail_w > 0 else r_sz.width()
        if avail_w > 0 and r_sz.width() > avail_w:
            r_w = avail_w
        r_h = self._item_height_for_width(right_it, r_w)

        if not test_only:
            left_it.setGeometry(QRect(eff.x(), eff.y(), l_w, l_h))
            right_it.setGeometry(QRect(eff.x(), eff.y() + l_h + self._v_space, r_w, r_h))

        return m.top() + l_h + self._v_space + r_h + m.bottom()
