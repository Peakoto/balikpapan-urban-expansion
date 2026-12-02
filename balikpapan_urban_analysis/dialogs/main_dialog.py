
from qgis.PyQt.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QHBoxLayout
)


class BalikpapanUrbanAnalysisDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Balikpapan Urban Analysis")
        self.setMinimumWidth(400)

        # Main layout
        layout = QVBoxLayout()

        # Title
        title = QLabel("Balikpapan Urban Analysis")
        layout.addWidget(title)

        # Description
        description = QLabel(
            "Urban expansion and infrastructure analysis "
            "in Balikpapan, East Kalimantan."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        # Calculate button
        self.calculate_button = QPushButton(
            "Calculate Urban Expansion"
        )
        layout.addWidget(self.calculate_button)

        # Close button
        self.close_button = QPushButton("Close")
        layout.addWidget(self.close_button)

        self.close_button.clicked.connect(self.reject)

        self.setLayout(layout)
