"""Infrastructure distribution using layers already loaded in QGIS."""

from qgis.core import QgsProject, QgsMapLayer


INFRASTRUCTURE_LAYERS = {
    "Roads": "kalimantan — gis_osm_roads_free",
    "Railways": "kalimantan — gis_osm_railways_free",
    "Buildings": "kalimantan — gis_osm_buildings_a_free",
    "Transport": "kalimantan — gis_osm_transport_free",
    "Facilities / POIs": "kalimantan — gis_osm_pois_free",
}


def find_infrastructure_layers(project=None):
    """
    Find the required infrastructure layers in the current QGIS project.

    Returns:
        found: Dictionary containing the available valid layers.
        missing: List of required layer names that were not found.
    """
    project = project or QgsProject.instance()

    found = {}
    missing = []

    for category, layer_name in INFRASTRUCTURE_LAYERS.items():
        matching_layers = project.mapLayersByName(layer_name)

        valid_layers = [
            layer for layer in matching_layers
            if isinstance(layer, QgsMapLayer) and layer.isValid()
        ]

        if valid_layers:
            found[category] = valid_layers[0]
        else:
            missing.append(layer_name)

    return found, missing


def show_infrastructure_layers(project=None):
    project = project or QgsProject.instance()

    found, missing = find_infrastructure_layers(project)

    for layer in found.values():
        tree_layer = project.layerTreeRoot().findLayer(layer.id())

        if tree_layer is not None:
            tree_layer.setItemVisibilityChecked(True)

    return found, missing