"""Read-only, side-by-side duplicate group comparison."""
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget)
from PIL.ImageQt import ImageQt

from image_quality import display_path, rank_sort_key, read_preview


def _plain(label):
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class ComparisonPane(QWidget):
    def __init__(self, rows, title, index, parent=None):
        super().__init__(parent)
        self.rows = rows
        self.current_path = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(title))
        self.choice = QComboBox()
        self.choice.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.choice.setMinimumContentsLength(24)
        for row in rows:
            path = Path(row["source"])
            rank = row.get("quality_rank")
            prefix = f"#{rank} · " if rank else ""
            self.choice.addItem(f"{prefix}{path.name} — {path.parent.name}")
            self.choice.setItemData(self.choice.count() - 1, str(path), Qt.ItemDataRole.ToolTipRole)
        layout.addWidget(self.choice)
        self.image = _plain(QLabel("Preview"))
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumHeight(310)
        layout.addWidget(self.image, 1)
        self.details = _plain(QLabel())
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.details)
        self.open_file = QPushButton("Open full image")
        self.open_file.clicked.connect(self.open_current)
        layout.addWidget(self.open_file)
        self.choice.setCurrentIndex(index)
        self.choice.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        row = self.rows[self.choice.currentIndex()]
        self.current_path = display_path(row["source"], row.get("destination"), row["status"])
        self.open_file.setEnabled(self.current_path.is_file())
        self.image.clear()
        try:
            image, info = read_preview(self.current_path, max_edge=1000)
            pixmap = QPixmap.fromImage(ImageQt(image))
            self.image.setPixmap(pixmap.scaled(440, 310, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
            current = f"{info.width} × {info.height} · {info.image_format} · {info.file_bytes / 1024:,.1f} KiB"
        except Exception as exc:
            self.image.setText("Preview unavailable")
            current = f"Preview unavailable: {exc}"
        lines = [str(self.current_path), current]
        if row.get("quality_rank"):
            lines.append(f"Scan-time rank {row['quality_rank']} · score {row['quality_score']}/100")
            lines.append(f"Sharpness proxy: {row['quality_sharpness']} · extreme luminance: {row['quality_clipped_pct']}%")
        if row.get("quality_note"):
            lines.append(row["quality_note"])
        self.details.setText("\n".join(lines))

    def open_current(self):
        if self.current_path and self.current_path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.current_path)))


class ComparisonDialog(QDialog):
    def __init__(self, rows, selected, parent=None):
        super().__init__(parent)
        if len(rows) < 2:
            raise ValueError("Comparison requires at least two images")
        self.setWindowTitle(f"Compare {selected['group']}")
        self.resize(1050, 620)
        layout = QVBoxLayout(self)
        note = _plain(QLabel("Compare the images before organizing. Ranks are scan-time estimates; open a full image to inspect detail."))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.rows = sorted(rows, key=rank_sort_key)
        # Start with the top-ranked (or first) image and the selected candidate.
        left_index = 0
        right_index = next((i for i, row in enumerate(self.rows) if row is selected), 1)
        if right_index == left_index:
            right_index = 1
        panels = QHBoxLayout()
        self.left = ComparisonPane(self.rows, "Reference image", left_index, self)
        self.right = ComparisonPane(self.rows, "Compare against", right_index, self)
        panels.addWidget(self.left, 1)
        panels.addWidget(self.right, 1)
        layout.addLayout(panels, 1)
        if not any(row.get("quality_rank") for row in rows):
            hint = _plain(QLabel("No quality ranks in this group. Enable Rank duplicate groups before the next scan to calculate them."))
            hint.setWordWrap(True)
            layout.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
