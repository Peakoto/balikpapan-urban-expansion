"""Infrastructure investment priority map.

Input : two GHSL epochs (e.g. 2000 and 2025) already loaded in QGIS as
        ``GHSL_Balikpapan_<year>``.
Output: a GeoTIFF on the same grid as GHSL, scored 0-100
        (low = yellow, high = red).

Idea
----
    Demand   = weighted mean of  expansion, density, non-residential share
    Gap      = weighted mean of  distance to road, bus stop/station, service
    Priority = Demand x Gap, rescaled to 0-100

A cell scores high only when many people/buildings are arriving there
(demand) AND the cell is poorly served (gap).  Cells without built-up
surface, and cells inside protected areas / water, are left as NoData.
"""
import math
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

import numpy as np
import processing
from osgeo import gdal
from qgis.core import (
    Qgis,
    QgsColorRampShader,
    QgsProject,
    QgsRasterLayer,
    QgsRasterRange,
    QgsRasterShader,
    QgsReferencedRectangle,
    QgsSingleBandPseudoColorRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QColor

NODATA = -9999.0
GHSL_PATTERN = re.compile(r"^GHSL_Balikpapan_(\d{4})$")

# Layers are found by the END of their name, so both
# "kalimantan — gis_osm_roads_free" and plain "gis_osm_roads_free" work.
ROADS_SUFFIX = "gis_osm_roads_free"
TRANSPORT_SUFFIX = "gis_osm_transport_free"
POIS_SUFFIX = "gis_osm_pois_free"
PROTECTED_SUFFIX = "gis_osm_protected_areas_a_free"
WATER_SUFFIX = "gis_osm_water_a_free"

# Edit these lists to change what counts as "access".
ROAD_CLASSES = (
    "motorway", "motorway_link", "trunk", "trunk_link",
    "primary", "primary_link", "secondary", "secondary_link",
    "tertiary", "tertiary_link", "unclassified", "residential",
    "living_street",
)
TRANSIT_CLASSES = ("bus_stop", "bus_station")
SERVICE_CLASSES = (
    "school", "kindergarten", "college", "university",
    "hospital", "clinic", "doctors", "pharmacy",
    "police", "fire_station",
)

# YlOrRd ramp: (fraction of the range, RGB).  Yellow = low, red = high.
COLOR_STOPS = (
    (0.00, (255, 255, 178)),
    (0.25, (254, 204, 92)),
    (0.50, (253, 141, 60)),
    (0.75, (240, 59, 32)),
    (1.00, (189, 0, 38)),
)

# Weight presets used by the dialog.  Demand weights and gap weights are
# relative; "emphasis" is how much the final score leans on demand (growth,
# density) versus the access gap: 50 = equal, 100 = demand only, 0 = gap only.
PRESETS = {
    "Balanced": dict(
        w_expansion=40, w_density=30, w_nonres=10,
        w_road=40, w_transit=30, w_service=30, emphasis=50,
    ),
    "Growth-driven": dict(
        w_expansion=70, w_density=20, w_nonres=10,
        w_road=40, w_transit=30, w_service=30, emphasis=75,
    ),
    "Access-equity-driven": dict(
        w_expansion=10, w_density=70, w_nonres=5,
        w_road=30, w_transit=35, w_service=35, emphasis=25,
    ),
}

COMPONENT_LABELS = {
    "expansion": "New built-up (expansion)",
    "density": "Built-up density",
    "nonres": "Non-residential built-up",
    "road_gap": "Distance to road",
    "transit_gap": "Distance to bus stop / station",
    "service_gap": "Distance to school / clinic / hospital",
    "demand": "Demand (combined)",
    "gap": "Access gap (combined)",
}
# the six inputs, in the order they are explained to the user
FACTOR_KEYS = ("expansion", "density", "nonres", "road_gap", "transit_gap", "service_gap")

CLASS_BINS = (
    (0, 25, "Low"),
    (25, 50, "Medium"),
    (50, 75, "High"),
    (75, 100.0001, "Very high"),
)


@dataclass
class PriorityParams:
    year_a: int
    year_b: int
    # demand weights (relative, any scale) - default = "Balanced" preset
    w_expansion: float = 40.0
    w_density: float = 30.0
    w_nonres: float = 10.0
    # access-gap weights (relative, any scale)
    w_road: float = 40.0
    w_transit: float = 30.0
    w_service: float = 30.0
    emphasis: float = 50.0          # 0 = gap only ... 50 = equal ... 100 = demand only
    window: int = 3                 # smoothing window in cells (1 = none, odd)
    min_builtup_m2: float = 500.0   # a cell needs at least this to be scored
    exclude_protected_water: bool = True
    save_components: bool = True


@dataclass
class PriorityContext:
    """The slow part of the analysis (distance rasters + exclusion mask).
    Built once, then re-used while the user changes weights."""
    key: tuple
    cell_m: float
    dists: Dict[str, Optional[np.ndarray]]
    exclude: Optional[np.ndarray]
    notes: List[str] = field(default_factory=list)


@dataclass
class ScoreBundle:
    score: np.ndarray
    components: Dict[str, np.ndarray]
    context: PriorityContext
    template: object                # the later-year QgsRasterLayer (defines the grid)
    notes: List[str] = field(default_factory=list)


@dataclass
class PriorityResult:
    output_path: str
    classes: List[tuple] = field(default_factory=list)   # (label, cells, km2)
    drivers: List[tuple] = field(default_factory=list)   # (factor, mean 0-1 in top cells)
    notes: List[str] = field(default_factory=list)
    component_paths: Dict[str, str] = field(default_factory=dict)
    context: Optional[PriorityContext] = None


# ----------------------------------------------------------------------
# Finding layers
# ----------------------------------------------------------------------
def available_ghsl_layers(project=None):
    """{year: QgsRasterLayer} for every GHSL_Balikpapan_<year> in the project."""
    project = project or QgsProject.instance()
    found = {}
    for lyr in project.mapLayers().values():
        if isinstance(lyr, QgsRasterLayer) and lyr.isValid():
            m = GHSL_PATTERN.match(lyr.name())
            if m:
                found[int(m.group(1))] = lyr
    return dict(sorted(found.items()))


def find_vector_layer(suffix, project=None):
    project = project or QgsProject.instance()
    for lyr in project.mapLayers().values():
        if (
            isinstance(lyr, QgsVectorLayer)
            and lyr.isValid()
            and lyr.name().endswith(suffix)
        ):
            return lyr
    return None


# ----------------------------------------------------------------------
# Pure numpy helpers (no QGIS needed)
# ----------------------------------------------------------------------
def box_mean(arr, k):
    """Moving-window mean, k x k cells (k odd). Edges are replicated."""
    if k <= 1:
        return arr.astype("float32")
    pad = k // 2
    p = np.pad(arr.astype("float64"), pad, mode="edge")
    c = np.cumsum(np.cumsum(p, axis=0), axis=1)
    c = np.pad(c, ((1, 0), (1, 0)))
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return (s / (k * k)).astype("float32")


def normalise(arr, valid, lo_pct=2, hi_pct=98):
    """Rescale to 0-1 using percentiles of the scored cells (robust to outliers)."""
    out = np.zeros(arr.shape, dtype="float32")
    vals = arr[valid]
    if vals.size == 0:
        return out
    lo, hi = np.percentile(vals, [lo_pct, hi_pct])
    if hi <= lo:
        hi = float(vals.max())
    if hi <= lo:
        return out
    out = np.clip((arr - lo) / (hi - lo), 0, 1).astype("float32")
    out[~valid] = 0
    return out


def _weighted_mean(parts):
    parts = [(w, a) for w, a in parts if w > 0 and a is not None]
    total = sum(w for w, _ in parts)
    if total <= 0:
        return None
    return sum(w * a for w, a in parts) / total


def compute_priority_scores(a, b, nres, dists, exclude, params, notes=None):
    """Pure-numpy scoring.

    a, b    : built-up m2 per cell, earlier / later year
    nres    : non-residential built-up m2 of the later year, or None
    dists   : {"road": metres, "transit": metres, "service": metres}; None = missing
    exclude : bool array (True = leave out), or None
    Returns (score, components); score is float32 in 0-100, NaN = not scored.
    """
    notes = notes if notes is not None else []
    valid = b >= params.min_builtup_m2
    if exclude is not None:
        valid &= ~exclude
    if not valid.any():
        raise ValueError(
            "No cells have enough built-up surface to be scored. "
            "Lower the minimum built-up value."
        )

    k = params.window
    comp = {}
    comp["expansion"] = normalise(box_mean(np.clip(b - a, 0, None), k), valid)
    comp["density"] = normalise(box_mean(b, k), valid)
    if nres is not None:
        comp["nonres"] = normalise(box_mean(nres, k), valid)

    demand = _weighted_mean([
        (params.w_expansion, comp["expansion"]),
        (params.w_density, comp["density"]),
        (params.w_nonres, comp.get("nonres")),
    ])
    if demand is None:
        raise ValueError("Set at least one demand weight above 0.")

    gap_parts = []
    for key, weight in (
        ("road", params.w_road),
        ("transit", params.w_transit),
        ("service", params.w_service),
    ):
        d = dists.get(key)
        if d is not None and weight > 0:
            comp[key + "_gap"] = normalise(d, valid)
            gap_parts.append((weight, comp[key + "_gap"]))
    gap = _weighted_mean(gap_parts)
    if gap is None:
        notes.append(
            "No accessibility layer was used, so the score shows demand only."
        )
        gap = np.ones_like(demand)

    # emphasis 50 -> demand x gap (equal); higher leans on demand, lower on gap
    alpha = min(max(params.emphasis, 0.0), 100.0) / 100.0
    raw = np.power(demand, 2 * alpha) * np.power(gap, 2 * (1 - alpha))
    raw[~valid] = np.nan
    positive = raw[valid & (raw > 0)]
    scale = np.percentile(positive, 98) if positive.size else 0
    if scale <= 0:
        raise ValueError("All scores are zero - check the weights and the input years.")
    score = (np.clip(raw / scale, 0, 1) * 100).astype("float32")
    score[~valid] = np.nan

    comp["demand"] = demand.astype("float32")
    comp["gap"] = gap.astype("float32")
    for arr in comp.values():
        arr[~valid] = np.nan
    return score, comp


def summarise_classes(score, cell_m):
    valid = ~np.isnan(score)
    cell_km2 = (cell_m * cell_m) / 1_000_000.0
    rows = []
    for lo, hi, label in CLASS_BINS:
        n = int((valid & (score >= lo) & (score < hi)).sum())
        rows.append((label, n, n * cell_km2))
    return rows


def explain_top_class(score, components, min_score=75.0):
    """Average normalised value (0-1) of each factor inside the top cells.
    High numbers show what pushes those cells to red."""
    valid = ~np.isnan(score)
    top = valid & (score >= min_score)
    if not top.any() and valid.any():
        top = valid & (score >= np.nanpercentile(score, 90))
    rows = []
    for key in FACTOR_KEYS:
        if key in components and top.any():
            rows.append((COMPONENT_LABELS[key], float(np.nanmean(components[key][top]))))
    return rows


# ----------------------------------------------------------------------
# QGIS / GDAL helpers
# ----------------------------------------------------------------------
def _as_layer(value, name="tmp"):
    if isinstance(value, QgsVectorLayer):
        return value
    layer = QgsProject.instance().mapLayer(value)
    return layer if layer else QgsVectorLayer(value, name, "ogr")


def cell_size_m(raster):
    px, py = raster.rasterUnitsPerPixelX(), raster.rasterUnitsPerPixelY()
    crs = raster.crs()
    if crs.isGeographic():
        lat = raster.extent().center().y()
        return (px * 111320.0 * math.cos(math.radians(lat)) + py * 110574.0) / 2
    if crs.mapUnits() == Qgis.DistanceUnit.Meters:
        return (px + py) / 2
    raise ValueError("The GHSL rasters must use a CRS measured in metres or degrees.")


def _read_band(layer, band):
    ds = gdal.Open(layer.source())
    if ds is None:
        raise ValueError(f"Cannot open raster '{layer.name()}' with GDAL.")
    b = ds.GetRasterBand(band)
    arr = b.ReadAsArray().astype("float32")
    nodata = b.GetNoDataValue()
    if nodata is not None:
        arr[arr == nodata] = 0
    arr[~np.isfinite(arr)] = 0
    ds = None
    return arr


def _check_same_grid(first, second):
    same = (
        first.crs() == second.crs()
        and first.width() == second.width()
        and first.height() == second.height()
        and first.extent() == second.extent()
    )
    if not same:
        raise ValueError(
            f"{first.name()} and {second.name()} must have the same CRS, "
            "extent and size."
        )


def _rasterize(layer, template, path, all_touched):
    processing.run(
        "gdal:rasterize",
        {
            "INPUT": layer,
            "FIELD": None,
            "BURN": 1,
            "USE_Z": False,
            "UNITS": 0,                       # 0 = width/height in pixels
            "WIDTH": template.width(),
            "HEIGHT": template.height(),
            "EXTENT": QgsReferencedRectangle(template.extent(), template.crs()),
            "NODATA": 0,
            "OPTIONS": "",
            "INIT": 0,
            "INVERT": False,
            "EXTRA": "-at" if all_touched else "",
            "OUTPUT": path,
        },
    )
    return path


def _prepare_features(layer, template, expression=None):
    """Clip a (Kalimantan-wide) layer to the raster extent, filter, reproject."""
    out = processing.run(
        "native:extractbyextent",
        {
            "INPUT": layer,
            "EXTENT": QgsReferencedRectangle(template.extent(), template.crs()),
            "CLIP": False,
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
    )["OUTPUT"]
    if expression:
        out = processing.run(
            "native:extractbyexpression",
            {"INPUT": out, "EXPRESSION": expression, "OUTPUT": "TEMPORARY_OUTPUT"},
        )["OUTPUT"]
    out = processing.run(
        "native:reprojectlayer",
        {"INPUT": out, "TARGET_CRS": template.crs(), "OUTPUT": "TEMPORARY_OUTPUT"},
    )["OUTPUT"]
    out = _as_layer(out)
    return out if out.featureCount() > 0 else None


def _in_list(field_name, values):
    quoted = ", ".join("'" + v + "'" for v in values)
    return f'"{field_name}" IN ({quoted})'


def distance_to_features(layer, template, workdir, tag, cell_m, expression=None,
                         all_touched=True):
    """Distance (metres) from every cell to the nearest feature, or None if no
    feature falls inside the raster extent."""
    features = _prepare_features(layer, template, expression)
    if features is None:
        return None
    burn = _rasterize(features, template, os.path.join(workdir, tag + "_burn.tif"),
                      all_touched)
    prox_path = os.path.join(workdir, tag + "_prox.tif")
    processing.run(
        "gdal:proximity",
        {
            "INPUT": burn,
            "BAND": 1,
            "VALUES": "1",
            "UNITS": 1,                      # 1 = distance in pixels
            "MAX_DISTANCE": 0,
            "REPLACE": 0,
            "NODATA": NODATA,
            "OPTIONS": "",
            "EXTRA": "",
            "OUTPUT": prox_path,
        },
    )
    ds = gdal.Open(prox_path)
    arr = ds.GetRasterBand(1).ReadAsArray().astype("float32")
    ds = None
    arr[arr < 0] = np.nan
    if np.isnan(arr).all():
        return None
    arr = np.where(np.isnan(arr), np.nanmax(arr), arr)
    return arr * cell_m


def exclusion_mask(project, template, workdir):
    """True where a cell lies inside a protected area or water body."""
    mask = None
    for suffix, tag in ((PROTECTED_SUFFIX, "protected"), (WATER_SUFFIX, "water")):
        layer = find_vector_layer(suffix, project)
        if layer is None:
            continue
        features = _prepare_features(layer, template)
        if features is None:
            continue
        path = _rasterize(features, template, os.path.join(workdir, tag + "_mask.tif"),
                          all_touched=False)
        ds = gdal.Open(path)
        burnt = ds.GetRasterBand(1).ReadAsArray() > 0
        ds = None
        mask = burnt if mask is None else (mask | burnt)
    return mask


def write_raster(path, array, template):
    """Write a Float32 GeoTIFF on the same grid as ``template``."""
    src = gdal.Open(template.source())
    out = np.where(np.isnan(array), NODATA, array).astype("float32")
    ds = gdal.GetDriverByName("GTiff").Create(
        path, src.RasterXSize, src.RasterYSize, 1, gdal.GDT_Float32,
        options=["COMPRESS=LZW"],
    )
    if ds is None:
        raise RuntimeError(
            f"Cannot write '{path}'. The file may be open in another program "
            "or the folder is read-only - choose a different file name."
        )
    ds.SetGeoTransform(src.GetGeoTransform())
    ds.SetProjection(src.GetProjection())
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.WriteArray(out)
    band.FlushCache()
    ds = None
    src = None
    return path


def _norm_path(path):
    return os.path.normcase(os.path.abspath(path.split("|")[0]))


def release_output_file(path, project, protected):
    """Remove any layer in the project that still has ``path`` open, so the
    file can be overwritten (QGIS keeps GeoTIFFs locked while they are loaded).
    ``protected`` holds input files that must never be overwritten."""
    target = _norm_path(path)
    if target in protected:
        raise ValueError(
            "The output file is one of the input GHSL rasters. "
            "Choose a different file name."
        )
    for lyr in list(project.mapLayers().values()):
        if _norm_path(lyr.source()) == target:
            project.removeMapLayer(lyr.id())


def style_priority_layer(layer, vmax=100.0):
    """Yellow (low) -> red (high). vmax = 100 for the priority map, 1 for components."""
    last = len(COLOR_STOPS) - 1
    items = []
    for i, (fraction, rgb) in enumerate(COLOR_STOPS):
        value = fraction * vmax
        label = f"{value:g}"
        if i == 0:
            label += " – Lowest"
        elif i == last:
            label += " – Highest"
        items.append(QgsColorRampShader.ColorRampItem(value, QColor(*rgb), label))
    fn = QgsColorRampShader(0, vmax)
    fn.setColorRampType(Qgis.ShaderInterpolationMethod.Linear)
    fn.setColorRampItemList(items)
    # Anything outside 0..vmax (i.e. the -9999 NoData cells) must NOT be drawn.
    # Without this QGIS paints them with the lowest colour (yellow).
    fn.setClip(True)

    provider = layer.dataProvider()
    provider.setUseSourceNoDataValue(1, True)
    provider.setUserNoDataValue(1, [QgsRasterRange(NODATA, NODATA)])

    shader = QgsRasterShader()
    shader.setRasterShaderFunction(fn)

    renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
    renderer.setClassificationMin(0)
    renderer.setClassificationMax(vmax)
    layer.setRenderer(renderer)

    # Show the real 100 m cells instead of a smoothed (blurry) picture.
    try:
        resampler = layer.resampleFilter()
        if resampler is not None:
            resampler.setZoomedInResampler(None)
            resampler.setZoomedOutResampler(None)
    except Exception:
        pass
    layer.triggerRepaint()


# ----------------------------------------------------------------------
# Main entry points
# ----------------------------------------------------------------------
def grid_key(layer):
    return (layer.width(), layer.height(), layer.extent().toString(), layer.crs().authid())


def build_context(template, project=None, progress=None) -> PriorityContext:
    """Compute the three distance rasters and the exclusion mask (the slow part).

    All three distances are always computed, so the weights can be changed
    afterwards without touching the OSM layers again."""
    project = project or QgsProject.instance()
    say = progress or (lambda msg: None)
    notes: List[str] = []
    cell_m = cell_size_m(template)

    workdir = tempfile.mkdtemp(prefix="bua_priority_")
    try:
        dists = {}
        jobs = (
            ("road", ROADS_SUFFIX, ROAD_CLASSES, "Roads"),
            ("transit", TRANSPORT_SUFFIX, TRANSIT_CLASSES, "Bus stops / stations"),
            ("service", POIS_SUFFIX, SERVICE_CLASSES, "Schools / clinics / hospitals"),
        )
        for key, suffix, classes, label in jobs:
            layer = find_vector_layer(suffix, project)
            if layer is None:
                notes.append(f"{label}: layer '{suffix}' not found, skipped.")
                dists[key] = None
                continue
            say(f"Measuring distance to {label.lower()}…")
            dists[key] = distance_to_features(
                layer, template, workdir, key, cell_m,
                expression=_in_list("fclass", classes),
                all_touched=(key == "road"),
            )
            if dists[key] is None:
                notes.append(f"{label}: no features inside the raster extent, skipped.")

        say("Building exclusion mask…")
        exclude = exclusion_mask(project, template, workdir)
        if exclude is None:
            notes.append("Protected-area / water layers not found, nothing excluded.")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    return PriorityContext(grid_key(template), cell_m, dists, exclude, notes)


def prepare_scores(
    params: PriorityParams,
    project=None,
    context: Optional[PriorityContext] = None,
    progress: Optional[Callable[[str], None]] = None,
) -> ScoreBundle:
    """Read the two years, build (or re-use) the context, and score every cell.

    With a ready ``context`` this takes a fraction of a second, which is what
    makes the live preview possible."""
    project = project or QgsProject.instance()
    say = progress or (lambda msg: None)

    if params.year_a >= params.year_b:
        raise ValueError("The earlier year must be before the later year.")
    if params.window < 1 or params.window % 2 == 0:
        raise ValueError("The smoothing window must be an odd number of cells.")

    ghsl = available_ghsl_layers(project)
    for year in (params.year_a, params.year_b):
        if year not in ghsl:
            raise ValueError(f"GHSL_Balikpapan_{year} is not loaded in the project.")
    layer_a, layer_b = ghsl[params.year_a], ghsl[params.year_b]
    _check_same_grid(layer_a, layer_b)

    notes: List[str] = []
    say("Reading GHSL rasters…")
    a = _read_band(layer_a, 1)
    b = _read_band(layer_b, 1)
    nres = _read_band(layer_b, 2) if layer_b.bandCount() >= 2 else None
    if nres is None:
        notes.append("Raster has no band 2, so non-residential built-up was skipped.")

    if context is None or context.key != grid_key(layer_b):
        context = build_context(layer_b, project, say)
    notes.extend(context.notes)

    exclude = context.exclude if params.exclude_protected_water else None
    say("Scoring cells…")
    score, comps = compute_priority_scores(a, b, nres, context.dists, exclude, params, notes)
    return ScoreBundle(score, comps, context, layer_b, notes)


def compute_priority(
    params: PriorityParams,
    output_path: str,
    project=None,
    progress: Optional[Callable[[str], None]] = None,
    context: Optional[PriorityContext] = None,
) -> PriorityResult:
    """Score, then save the priority GeoTIFF (and the component rasters)."""
    project = project or QgsProject.instance()
    say = progress or (lambda msg: None)

    bundle = prepare_scores(params, project, context, progress)
    ghsl = available_ghsl_layers(project)
    layer_a, layer_b = ghsl[params.year_a], bundle.template

    say("Writing raster…")
    base, _ = os.path.splitext(output_path)
    targets = [output_path]
    if params.save_components:
        targets += [f"{base}_{name}.tif" for name in bundle.components]
    inputs = {_norm_path(layer_a.source()), _norm_path(layer_b.source())}
    for target in targets:
        release_output_file(target, project, inputs)

    write_raster(output_path, bundle.score, layer_b)
    result = PriorityResult(
        output_path=output_path,
        classes=summarise_classes(bundle.score, bundle.context.cell_m),
        drivers=explain_top_class(bundle.score, bundle.components),
        notes=bundle.notes,
        context=bundle.context,
    )
    if params.save_components:
        for name, arr in bundle.components.items():
            path = f"{base}_{name}.tif"
            write_raster(path, arr, layer_b)
            result.component_paths[name] = path
    return result
