from qgis.PyQt.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QGroupBox,
    QHBoxLayout,
    QFrame
)


class BalikpapanUrbanAnalysisDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Balikpapan Urban Analysis")
        self.setMinimumWidth(450)
        self.setMinimumHeight(300)

        # Main layout
        main_layout = QVBoxLayout()

        # --------------------------------
        # Title
        # --------------------------------

        title = QLabel("Balikpapan Urban Analysis")
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold;"
        )
        main_layout.addWidget(title)

        description = QLabel(
            "Spatial analysis of urban development "
            "and infrastructure in Balikpapan, "
            "East Kalimantan."
        )
        description.setWordWrap(True)
        main_layout.addWidget(description)

        # Separator
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        main_layout.addWidget(separator)

        # --------------------------------
        # Historical Built-up Development
        # --------------------------------

        historical_group = QGroupBox(
            "Historical Built-up Development"
        )
        historical_layout = QVBoxLayout()

        historical_description = QLabel(
            "Compare GHSL built-up surface from 2000 to 2025."
        )
        historical_description.setWordWrap(True)
        historical_layout.addWidget(historical_description)

        self.historical_button = QPushButton(
            "Open Historical Built-up Development"
        )
        self.historical_button.setAutoDefault(False)
        historical_layout.addWidget(self.historical_button)

        historical_group.setLayout(historical_layout)
        main_layout.addWidget(historical_group)

        # --------------------------------
        # Urban Expansion Detection
        # --------------------------------

        expansion_group = QGroupBox(
            "Urban Expansion Detection"
        )
        expansion_layout = QVBoxLayout()

        expansion_description = QLabel(
            "Calculate changes in GHSL built-up surface "
            "between 2000 and 2025."
        )
        expansion_description.setWordWrap(True)
        expansion_layout.addWidget(expansion_description)

        self.calculate_button = QPushButton(
            "Calculate Urban Expansion"
        )
        self.calculate_button.setAutoDefault(False)
        expansion_layout.addWidget(self.calculate_button)

        expansion_group.setLayout(expansion_layout)
        main_layout.addWidget(expansion_group)

        # --------------------------------
        # Infrastructure Display
        # --------------------------------

        # Infrastructure Distribution
        infrastructure_group = QGroupBox("Infrastructure Distribution")
        infrastructure_layout = QVBoxLayout()

        infrastructure_description = QLabel(
            "Display roads, railways, buildings, "
            "transport infrastructure, and facilities."
        )
        infrastructure_description.setWordWrap(True)
        infrastructure_layout.addWidget(infrastructure_description)

        self.infrastructure_button = QPushButton(
            "Show Infrastructure Distribution"
        )
        self.infrastructure_button.setAutoDefault(False)

        infrastructure_layout.addWidget(self.infrastructure_button)

        infrastructure_group.setLayout(infrastructure_layout)
        main_layout.addWidget(infrastructure_group)


        # --------------------------------
        # Land-use Distribution
        # --------------------------------

        landuse_group = QGroupBox(
            "Land-use Distribution"
        )
        landuse_layout = QVBoxLayout()

        landuse_description = QLabel(
            "Classify current land-use categories "
            "and display their spatial distribution."
        )
        landuse_description.setWordWrap(True)
        landuse_layout.addWidget(landuse_description)

        self.landuse_button = QPushButton(
            "Show Land-use Distribution"
        )
        self.landuse_button.setAutoDefault(False)

        landuse_layout.addWidget(self.landuse_button)

        landuse_group.setLayout(landuse_layout)
        main_layout.addWidget(landuse_group)
        
        # --------------------------------
        # Infrastructure Investment Priority
        # --------------------------------
        priority_group = QGroupBox("Infrastructure Investment Priority")
        priority_layout = QVBoxLayout()

        priority_description = QLabel(
            "Rank areas for infrastructure investment (yellow = low, red = high)."
        )
        priority_description.setWordWrap(True)
        priority_layout.addWidget(priority_description)

        self.priority_button = QPushButton("Create Investment Priority Map")
        self.priority_button.setAutoDefault(False)
        priority_layout.addWidget(self.priority_button)

        priority_group.setLayout(priority_layout)
        main_layout.addWidget(priority_group)

        # --------------------------------
        # Status information
        # --------------------------------

        self.status_label = QLabel(
            "Ready to perform analysis."
        )
        main_layout.addWidget(self.status_label)

        # --------------------------------
        # Close button
        # --------------------------------

        button_layout = QHBoxLayout()
        button_layout.addStretch()

        self.close_button = QPushButton("Close")
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        button_layout.addWidget(self.close_button)

        main_layout.addLayout(button_layout)

        self.setLayout(main_layout)
    