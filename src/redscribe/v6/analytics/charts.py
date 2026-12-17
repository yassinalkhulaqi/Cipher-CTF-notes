"""Deterministic chart geometry as pure data.

Each renderer converts a list of numeric values into primitives that an SVG
layer can draw directly: rectangles, polyline points, ring arcs and path
strings. Numbers are formatted through :func:`format_number` so path strings are
byte-stable across runs and platforms. There is no DOM, no canvas and no
external asset involved.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from redscribe.v6.analytics.types import (
    BarGeometry,
    BarRect,
    ChartGeometry,
    ChartPoint,
    ChartType,
    DonutArc,
    DonutGeometry,
    LineGeometry,
    MetricSeries,
    SparklineGeometry,
    as_finite_float,
    format_number,
)

DEFAULT_CHART_WIDTH = 320.0
DEFAULT_CHART_HEIGHT = 180.0
DEFAULT_SPARK_WIDTH = 120.0
DEFAULT_SPARK_HEIGHT = 28.0
DEFAULT_DONUT_RADIUS = 48.0
DEFAULT_DONUT_THICKNESS = 16.0
EPSILON = 1e-9


def _numbers(values: Sequence[float]) -> tuple[float, ...]:
    """Validate a value sequence."""
    return tuple(as_finite_float(value, "Chart value") for value in values)


def _keys(count: int, keys: Sequence[str]) -> tuple[str, ...]:
    """Return one key per value, falling back to the index."""
    entries = tuple(str(key) for key in keys)
    if len(entries) != count:
        return tuple(str(index) for index in range(count))
    return entries


def _extent(values: tuple[float, ...]) -> tuple[float, float]:
    """Return the plotting extent, always including zero."""
    if not values:
        return (0.0, 0.0)
    return (min(0.0, min(values)), max(0.0, max(values)))


def _scale(value: float, low: float, high: float, size: float) -> float:
    """Scale a value into a pixel offset within an extent."""
    span = high - low
    if span <= EPSILON:
        return size / 2
    return (value - low) / span * size


def bar_geometry(
    values: Sequence[float],
    *,
    keys: Sequence[str] = (),
    width: float = DEFAULT_CHART_WIDTH,
    height: float = DEFAULT_CHART_HEIGHT,
    padding: float = 8.0,
    gap: float = 4.0,
) -> BarGeometry:
    """Lay out a bar chart from top-left origin coordinates."""
    entries = _numbers(values)
    chart_width = as_finite_float(width, "Chart width")
    chart_height = as_finite_float(height, "Chart height")
    inset = as_finite_float(padding, "Chart padding")
    spacing = as_finite_float(gap, "Chart gap")
    if chart_width <= 0 or chart_height <= 0:
        raise ValueError("Chart width and height must be positive")
    if inset < 0 or inset * 2 >= chart_height:
        raise ValueError("Chart padding must leave a positive plotting area")
    low, high = _extent(entries)
    plot_height = chart_height - 2 * inset
    baseline = inset + plot_height - _scale(0.0, low, high, plot_height)
    if not entries:
        return BarGeometry(
            bars=(),
            width=chart_width,
            height=chart_height,
            max_value=0.0,
            baseline=baseline,
        )
    plot_width = chart_width - 2 * inset
    slot = plot_width / len(entries)
    bar_width = max(1.0, slot - spacing)
    peak = max(abs(entry) for entry in entries) or 1.0
    labels = _keys(len(entries), keys)
    bars: list[BarRect] = []
    for index, entry in enumerate(entries):
        top = inset + plot_height - _scale(max(entry, 0.0), low, high, plot_height)
        bottom = inset + plot_height - _scale(min(entry, 0.0), low, high, plot_height)
        x = inset + index * slot + spacing / 2
        bars.append(
            BarRect(
                index=index,
                key=labels[index],
                value=entry,
                x=x,
                y=min(top, bottom),
                width=bar_width,
                height=abs(bottom - top),
                ratio=abs(entry) / peak,
            )
        )
    return BarGeometry(
        bars=tuple(bars),
        width=chart_width,
        height=chart_height,
        max_value=high,
        baseline=baseline,
    )


def _line_points(
    values: tuple[float, ...],
    labels: tuple[str, ...],
    width: float,
    height: float,
    padding: float,
) -> tuple[tuple[ChartPoint, ...], float, float]:
    """Build scaled line points plus the value extent."""
    low, high = _extent(values)
    plot_width = width - 2 * padding
    plot_height = height - 2 * padding
    count = len(values)
    points: list[ChartPoint] = []
    for index, entry in enumerate(values):
        x = padding + plot_width / 2 if count == 1 else padding + index * plot_width / (count - 1)
        y = padding + plot_height - _scale(entry, low, high, plot_height)
        points.append(ChartPoint(index=index, key=labels[index], value=entry, x=x, y=y))
    return (tuple(points), low, high)


def path_from_points(points: Sequence[ChartPoint]) -> str:
    """Render an SVG polyline path from chart points."""
    if not points:
        return ""
    segments = [f"M {format_number(points[0].x)},{format_number(points[0].y)}"]
    segments.extend(f"L {format_number(point.x)},{format_number(point.y)}" for point in points[1:])
    return " ".join(segments)


def line_geometry(
    values: Sequence[float],
    *,
    keys: Sequence[str] = (),
    width: float = DEFAULT_CHART_WIDTH,
    height: float = DEFAULT_CHART_HEIGHT,
    padding: float = 8.0,
) -> LineGeometry:
    """Lay out a line chart as points and an SVG path."""
    entries = _numbers(values)
    chart_width = as_finite_float(width, "Chart width")
    chart_height = as_finite_float(height, "Chart height")
    inset = as_finite_float(padding, "Chart padding")
    if chart_width <= 0 or chart_height <= 0:
        raise ValueError("Chart width and height must be positive")
    if inset < 0 or inset * 2 >= chart_width or inset * 2 >= chart_height:
        raise ValueError("Chart padding must leave a positive plotting area")
    points, low, high = _line_points(
        entries, _keys(len(entries), keys), chart_width, chart_height, inset
    )
    return LineGeometry(
        points=points,
        path=path_from_points(points),
        width=chart_width,
        height=chart_height,
        min_value=low,
        max_value=high,
    )


def sparkline_geometry(
    values: Sequence[float],
    *,
    keys: Sequence[str] = (),
    width: float = DEFAULT_SPARK_WIDTH,
    height: float = DEFAULT_SPARK_HEIGHT,
    padding: float = 2.0,
) -> SparklineGeometry:
    """Lay out a compact sparkline as points and an SVG path."""
    entries = _numbers(values)
    chart_width = as_finite_float(width, "Sparkline width")
    chart_height = as_finite_float(height, "Sparkline height")
    inset = as_finite_float(padding, "Sparkline padding")
    if chart_width <= 0 or chart_height <= 0:
        raise ValueError("Sparkline width and height must be positive")
    if inset < 0 or inset * 2 >= chart_width or inset * 2 >= chart_height:
        raise ValueError("Sparkline padding must leave a positive plotting area")
    points, low, high = _line_points(
        entries, _keys(len(entries), keys), chart_width, chart_height, inset
    )
    return SparklineGeometry(
        points=points,
        path=path_from_points(points),
        width=chart_width,
        height=chart_height,
        min_value=low,
        max_value=high,
    )


def polar_point(
    center_x: float,
    center_y: float,
    radius: float,
    angle: float,
) -> tuple[float, float]:
    """Return the Cartesian point at an angle measured in degrees."""
    radians = math.radians(angle)
    return (
        center_x + radius * math.cos(radians),
        center_y + radius * math.sin(radians),
    )


def ring_segment_path(
    center_x: float,
    center_y: float,
    outer: float,
    inner: float,
    start_angle: float,
    end_angle: float,
) -> str:
    """Render one annular segment as an SVG path."""
    if inner <= 0 or outer <= inner:
        raise ValueError("Ring radii must satisfy 0 < inner < outer")
    sweep = end_angle - start_angle
    if sweep >= 359.999:
        return _full_ring(center_x, center_y, outer, inner)
    large = 1 if sweep > 180 else 0
    x1o, y1o = polar_point(center_x, center_y, outer, start_angle)
    x2o, y2o = polar_point(center_x, center_y, outer, end_angle)
    x1i, y1i = polar_point(center_x, center_y, inner, start_angle)
    x2i, y2i = polar_point(center_x, center_y, inner, end_angle)
    outer_arc = (
        f"A {format_number(outer)},{format_number(outer)} 0 {large},1 "
        f"{format_number(x2o)},{format_number(y2o)}"
    )
    inner_arc = (
        f"A {format_number(inner)},{format_number(inner)} 0 {large},0 "
        f"{format_number(x1i)},{format_number(y1i)}"
    )
    return (
        f"M {format_number(x1o)},{format_number(y1o)} {outer_arc} "
        f"L {format_number(x2i)},{format_number(y2i)} {inner_arc} Z"
    )


def _full_ring(center_x: float, center_y: float, outer: float, inner: float) -> str:
    """Render a complete annulus as a path built from four half arcs."""
    outer_ring = (
        f"M {format_number(center_x + outer)},{format_number(center_y)} "
        f"A {format_number(outer)},{format_number(outer)} 0 1,1 "
        f"{format_number(center_x - outer)},{format_number(center_y)} "
        f"A {format_number(outer)},{format_number(outer)} 0 1,1 "
        f"{format_number(center_x + outer)},{format_number(center_y)}"
    )
    inner_ring = (
        f"L {format_number(center_x + inner)},{format_number(center_y)} "
        f"A {format_number(inner)},{format_number(inner)} 0 1,0 "
        f"{format_number(center_x - inner)},{format_number(center_y)} "
        f"A {format_number(inner)},{format_number(inner)} 0 1,0 "
        f"{format_number(center_x + inner)},{format_number(center_y)} Z"
    )
    return f"{outer_ring} {inner_ring}"


def donut_geometry(
    values: Sequence[float],
    *,
    labels: Sequence[str] = (),
    radius: float = DEFAULT_DONUT_RADIUS,
    thickness: float = DEFAULT_DONUT_THICKNESS,
    center_x: float = 60.0,
    center_y: float = 60.0,
    start_angle: float = -90.0,
) -> DonutGeometry:
    """Lay out donut arcs from non-negative values."""
    entries = _numbers(values)
    if any(entry < 0 for entry in entries):
        raise ValueError("Donut values must be non-negative")
    outer = as_finite_float(radius, "Donut radius")
    width = as_finite_float(thickness, "Donut thickness")
    if outer <= 0 or width <= 0 or width >= outer:
        raise ValueError("Donut thickness must be positive and smaller than the radius")
    center = (
        as_finite_float(center_x, "Donut center"),
        as_finite_float(center_y, "Donut center"),
    )
    start = as_finite_float(start_angle, "Donut start angle")
    total_value = float(sum(entries))
    names = _keys(len(entries), labels)
    arcs: list[DonutArc] = []
    cursor = start
    inner = outer - width
    for index, entry in enumerate(entries):
        ratio = 0.0 if total_value <= 0 else entry / total_value
        sweep = ratio * 360
        end = cursor + sweep
        path = (
            "" if ratio <= 0 else ring_segment_path(center[0], center[1], outer, inner, cursor, end)
        )
        arcs.append(
            DonutArc(
                index=index,
                label=names[index],
                value=entry,
                ratio=ratio,
                start_angle=cursor,
                end_angle=end,
                large_arc=ratio > 0.5,
                path=path,
            )
        )
        cursor = end
    return DonutGeometry(
        arcs=tuple(arcs),
        total=total_value,
        radius=outer,
        thickness=width,
        center_x=center[0],
        center_y=center[1],
    )


def geometry_for(
    chart: ChartType | str,
    values: Sequence[float],
    *,
    keys: Sequence[str] = (),
    width: float = DEFAULT_CHART_WIDTH,
    height: float = DEFAULT_CHART_HEIGHT,
) -> ChartGeometry:
    """Dispatch to the renderer matching a chart type."""
    resolved = ChartType.parse(chart)
    if resolved is ChartType.BAR:
        return bar_geometry(values, keys=keys, width=width, height=height)
    if resolved is ChartType.LINE:
        return line_geometry(values, keys=keys, width=width, height=height)
    if resolved is ChartType.SPARKLINE:
        return sparkline_geometry(values, keys=keys)
    if resolved is ChartType.DONUT:
        return donut_geometry(values, labels=keys)
    raise ValueError("Stat widgets render a value, not geometry")


def keys_for(series: MetricSeries) -> tuple[str, ...]:
    """Return stable axis keys for a series: label, else sequence."""
    return tuple(
        sample.label if sample.label else str(sample.sequence) for sample in series.samples
    )


def chart_extent(geometry: ChartGeometry) -> tuple[float, float]:
    """Return the value extent covered by a geometry."""
    if isinstance(geometry, BarGeometry):
        return (0.0, geometry.max_value)
    if isinstance(geometry, DonutGeometry):
        return (0.0, geometry.total)
    return (geometry.min_value, geometry.max_value)


def point_count(geometry: ChartGeometry) -> int:
    """Return how many primitives a geometry contains."""
    if isinstance(geometry, BarGeometry):
        return len(geometry.bars)
    if isinstance(geometry, DonutGeometry):
        return len(geometry.arcs)
    return len(geometry.points)
