
"""Land-use distribution analysis for Balikpapan."""

from collections import Counter

from qgis.core import (
    QgsProject,
    QgsVectorLayer,
    QgsCategorizedSymbolRenderer,
    QgsRendererCategory,
    QgsFillSymbol,
)
from qgis.PyQt.QtGui import QColor


LANDUSE_LAYER_NAME = "kalimantan — gis_osm_landuse_a_free"

# Colors used to distinguish land-use categories.
LANDUSE_COLORS = [
    "#4CAF50",
    "#8BC34A",
    "#CDDC39",
    "#FFC107",
    "#FF9800",
    "#795548",
    "#009688",
    "#2196F3",
    "#9C27B0",
    "#607D8B",
    "#E91E63",
    "#3F51B5",
    "#FF5722",
    "#00BCD4",
    "#8D6E63",
]


def find_landuse_layer():
    """Find the land-use layer in the current QGIS project."""

    project = QgsProject.instance()

    layers = project.mapLayersByName(LANDUSE_LAYER_NAME)

    for layer in layers:
        if isinstance(layer, QgsVectorLayer) and layer.isValid():
            return layer

    raise ValueError(
        f"Could not find a valid layer named '{LANDUSE_LAYER_NAME}'. "
        "Please load the land-use layer into QGIS first."
    )


def get_landuse_categories(layer):
    """Count the number of features in each land-use category."""

    if layer is None or not layer.isValid():
        raise ValueError("Invalid land-use layer.")

    field_name = "fclass"

    if layer.fields().indexFromName(field_name) == -1:
        raise ValueError(
            f"The field '{field_name}' was not found in the land-use layer."
        )

    counts = Counter()

    for feature in layer.getFeatures():
        category = feature[field_name]

        if category is not None and str(category).strip():
            counts[str(category)] += 1
        else:
            counts["Unclassified"] += 1

    return dict(sorted(counts.items()))


def apply_landuse_style(layer, categories):
    """Apply categorized styling based on the fclass attribute."""

    renderer_categories = []

    for index, category_name in enumerate(categories):
        color = LANDUSE_COLORS[index % len(LANDUSE_COLORS)]

        symbol = QgsFillSymbol.createSimple({
            "color": color,
            "outline_color": "#404040",
            "outline_width": "0.15",
        })

        renderer_category = QgsRendererCategory(
            category_name,
            symbol,
            category_name.replace("_", " ").title()
        )

        renderer_categories.append(renderer_category)

    renderer = QgsCategorizedSymbolRenderer(
        "fclass",
        renderer_categories
    )

    layer.setRenderer(renderer)
    layer.triggerRepaint()

    return layer
