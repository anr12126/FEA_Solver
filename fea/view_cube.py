"""Fusion 360-inspired interactive 3D ViewCube + coordinate axes overlay."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable

import numpy as np
import pyvista as pv
from PySide6 import QtCore, QtGui, QtWidgets
import vtk


@dataclass(frozen=True)
class ViewCubeTarget:
    """Selectable face, edge, or corner of the ViewCube."""

    key: str
    kind: str  # "face", "edge", or "corner"
    label: str
    direction: tuple[float, float, float]
    up: tuple[float, float, float]


@dataclass(frozen=True)
class _FaceSpec:
    key: str
    label: str
    normal: tuple[float, float, float]
    right: tuple[float, float, float]
    up: tuple[float, float, float]


_CUBE_HALF_EXTENT = 0.50
_CUBE_INNER_HALF = 0.34
_FACE_SPECS: tuple[_FaceSpec, ...] = (
    _FaceSpec("face_right", "RIGHT", (1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    _FaceSpec("face_left", "LEFT", (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    _FaceSpec("face_top", "TOP", (0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0)),
    _FaceSpec("face_bottom", "BOTTOM", (0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    _FaceSpec("face_front", "FRONT", (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    _FaceSpec("face_back", "BACK", (0.0, 0.0, -1.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
)
_AXIS_LABELS_POS = {0: "X", 1: "Y", 2: "Z"}


def _normalize(vector: tuple[float, float, float]) -> tuple[float, float, float]:
    arr = np.asarray(vector, dtype=np.float64)
    norm = float(np.linalg.norm(arr))
    if norm <= 0.0:
        raise ValueError("vector must be nonzero")
    unit = arr / norm
    return (float(unit[0]), float(unit[1]), float(unit[2]))


def _default_up_for_direction(direction: tuple[float, float, float]) -> tuple[float, float, float]:
    dx, dy, dz = direction
    if abs(dx) < 1e-6 and abs(dz) < 1e-6:
        return (0.0, 0.0, -1.0 if dy > 0 else 1.0)
    return (0.0, 1.0, 0.0)


def _describe_direction(sx: int, sy: int, sz: int) -> str:
    parts: list[str] = []
    if sy > 0:
        parts.append("Top")
    elif sy < 0:
        parts.append("Bottom")
    if sz > 0:
        parts.append("Front")
    elif sz < 0:
        parts.append("Back")
    if sx > 0:
        parts.append("Right")
    elif sx < 0:
        parts.append("Left")
    return "-".join(parts)


def _polygon_polydata(vertices: list[tuple[float, float, float]]) -> pv.PolyData:
    points = np.asarray(vertices, dtype=np.float64)
    faces = np.hstack(([len(vertices)], np.arange(len(vertices), dtype=np.int64)))
    return pv.PolyData(points, faces)


def _facet_geometry(sx: int, sy: int, sz: int) -> pv.PolyData:
    h = _CUBE_HALF_EXTENT
    c = _CUBE_INNER_HALF
    signs = (sx, sy, sz)
    nonzero = [axis for axis, sign in enumerate(signs) if sign != 0]

    if len(nonzero) == 1:
        axis = nonzero[0]
        other = [i for i in range(3) if i != axis]
        sign = signs[axis]
        # Build outward-wound quad for a face center square [-c, +c]^2.
        u = [0.0, 0.0, 0.0]
        v = [0.0, 0.0, 0.0]
        u[other[0]] = c
        v[other[1]] = c
        base = [0.0, 0.0, 0.0]
        base[axis] = sign * h
        pts = [
            tuple(base[i] - u[i] - v[i] for i in range(3)),
            tuple(base[i] + u[i] - v[i] for i in range(3)),
            tuple(base[i] + u[i] + v[i] for i in range(3)),
            tuple(base[i] - u[i] + v[i] for i in range(3)),
        ]
        p0, p1, p2 = (np.asarray(pts[k]) for k in range(3))
        if np.dot(np.cross(p1 - p0, p2 - p0), np.asarray(signs, dtype=np.float64)) < 0:
            pts.reverse()
        return _polygon_polydata(pts)

    if len(nonzero) == 2:
        a, b = nonzero
        free = next(i for i in range(3) if i not in nonzero)
        sa, sb = signs[a], signs[b]
        p_a = [0.0, 0.0, 0.0]
        p_a[a] = sa * h
        p_a[b] = sb * c
        p_b = [0.0, 0.0, 0.0]
        p_b[a] = sa * c
        p_b[b] = sb * h
        pts = []
        for s_free, pair in ((-c, (p_a, p_b)), (c, (p_b, p_a))):
            for base_pt in pair:
                pt = list(base_pt)
                pt[free] = s_free
                pts.append((pt[0], pt[1], pt[2]))
        p0, p1, p2 = (np.asarray(pts[k]) for k in range(3))
        if np.dot(np.cross(p1 - p0, p2 - p0), np.asarray(signs, dtype=np.float64)) < 0:
            pts.reverse()
        return _polygon_polydata(pts)

    # Corner chamfer triangle at (sx, sy, sz).
    pts = [
        (sx * h, sy * c, sz * c),
        (sx * c, sy * h, sz * c),
        (sx * c, sy * c, sz * h),
    ]
    p0, p1, p2 = (np.asarray(pts[k]) for k in range(3))
    if np.dot(np.cross(p1 - p0, p2 - p0), np.asarray(signs, dtype=np.float64)) < 0:
        pts[1], pts[2] = pts[2], pts[1]
    return _polygon_polydata(pts)


def _face_label_polydata(spec: _FaceSpec) -> pv.PolyData:
    vector_text = vtk.vtkVectorText()
    vector_text.SetText(spec.label)
    vector_text.Update()
    mesh = pv.wrap(vector_text.GetOutput()).copy(deep=True)
    xmin, xmax, ymin, ymax, _zmin, _zmax = mesh.bounds
    width = max(xmax - xmin, 1e-6)
    height = max(ymax - ymin, 1e-6)
    scale = min((2.0 * _CUBE_INNER_HALF * 0.72) / width, (2.0 * _CUBE_INNER_HALF * 0.34) / height)
    cx = 0.5 * (xmin + xmax)
    cy = 0.5 * (ymin + ymax)
    pts = mesh.points.copy()
    local_x = (pts[:, 0] - cx) * scale
    local_y = (pts[:, 1] - cy) * scale
    right = np.asarray(spec.right, dtype=np.float64)
    up = np.asarray(spec.up, dtype=np.float64)
    normal = np.asarray(spec.normal, dtype=np.float64)
    transformed = (
        normal[None, :] * (_CUBE_HALF_EXTENT + 0.004)
        + right[None, :] * local_x[:, None]
        + up[None, :] * local_y[:, None]
    )
    mesh.points = transformed
    return mesh


def _build_chamfer_outline_mesh() -> pv.PolyData:
    edge_segments: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    for sx in (-1, 0, 1):
        for sy in (-1, 0, 1):
            for sz in (-1, 0, 1):
                if sx == sy == sz == 0:
                    continue
                facet = _facet_geometry(sx, sy, sz)
                pts = facet.points
                n_pts = len(pts)
                for idx in range(n_pts):
                    a = tuple(float(v) for v in pts[idx])
                    b = tuple(float(v) for v in pts[(idx + 1) % n_pts])
                    edge_segments.append((a, b))

    lines: list[int] = []
    points: list[tuple[float, float, float]] = []
    for a, b in edge_segments:
        start_idx = len(points)
        points.extend((a, b))
        lines.extend((2, start_idx, start_idx + 1))
    poly = pv.PolyData(np.asarray(points, dtype=np.float64))
    poly.lines = np.asarray(lines, dtype=np.int64)
    return poly


class ViewCubeOverlay(QtCore.QObject):
    """Interactive Fusion-inspired ViewCube + XYZ triad in the 3D viewport corner."""

    _VIEWPORT = (0.76, 0.72, 0.99, 0.99)
    _DRAG_THRESHOLD_PX = 4

    def __init__(
        self,
        plotter: object,
        *,
        dark_mode: bool = True,
        on_view_aligned: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(plotter.interactor)
        self._plotter = plotter
        self._dark_mode = dark_mode
        self._on_view_aligned = on_view_aligned
        self._targets: dict[str, ViewCubeTarget] = {}
        self._target_polygons: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._target_actors: dict[str, vtk.vtkActor] = {}
        self._label_actors: list[vtk.vtkActor] = []
        self._outline_actor: vtk.vtkActor | None = None
        self._hovered_key: str | None = None
        self._syncing_camera = False
        self._press_pos: QtCore.QPoint | None = None
        self._last_pos: QtCore.QPoint | None = None
        self._dragging = False
        self._camera_observer_id: int | None = None

        render_window = plotter.render_window
        render_window.SetNumberOfLayers(max(2, render_window.GetNumberOfLayers()))
        self._overlay_renderer = vtk.vtkRenderer()
        self._overlay_renderer.SetLayer(1)
        self._overlay_renderer.SetViewport(*self._VIEWPORT)
        self._overlay_renderer.SetInteractive(0)
        render_window.AddRenderer(self._overlay_renderer)

        camera = self._overlay_renderer.GetActiveCamera()
        camera.SetParallelProjection(True)
        camera.SetParallelScale(1.05)
        camera.SetFocalPoint(0.0, 0.0, 0.0)

        self._axes_actor = vtk.vtkAxesActor()
        self._axes_actor.SetShaftTypeToCylinder()
        self._axes_actor.SetCylinderRadius(0.028)
        self._axes_actor.SetConeRadius(0.11)
        self._axes_actor.SetTotalLength(1.32, 1.32, 1.32)
        self._axes_actor.SetPosition(-0.56, -0.56, -0.56)
        self._axes_actor.SetPickable(False)
        self._overlay_renderer.AddActor(self._axes_actor)

        self._build_cube_actors()
        self.apply_theme(dark_mode=dark_mode)
        self.sync_from_main_camera()

        main_camera = plotter.renderer.GetActiveCamera()
        self._camera_observer_id = main_camera.AddObserver(
            "ModifiedEvent",
            lambda *_args: self.sync_from_main_camera(),
        )
        plotter.interactor.installEventFilter(self)

    @property
    def axes_actor(self) -> vtk.vtkAxesActor:
        return self._axes_actor

    @property
    def overlay_renderer(self) -> vtk.vtkRenderer:
        return self._overlay_renderer

    @property
    def targets(self) -> dict[str, ViewCubeTarget]:
        return dict(self._targets)

    def _build_cube_actors(self) -> None:
        face_lookup = {
            tuple(int(round(v)) for v in spec.normal): spec for spec in _FACE_SPECS
        }
        for sx in (-1, 0, 1):
            for sy in (-1, 0, 1):
                for sz in (-1, 0, 1):
                    if sx == sy == sz == 0:
                        continue
                    nonzero_count = abs(sx) + abs(sy) + abs(sz)
                    direction = _normalize((float(sx), float(sy), float(sz)))
                    face_spec = face_lookup.get((sx, sy, sz))
                    if face_spec is not None:
                        key = face_spec.key
                        kind = "face"
                        label = face_spec.label.title()
                        up = face_spec.up
                    else:
                        kind = "edge" if nonzero_count == 2 else "corner"
                        desc = _describe_direction(sx, sy, sz)
                        key = f"{kind}_{desc.lower().replace('-', '_')}"
                        label = (
                            f"Isometric ({desc})" if kind == "corner" else desc
                        )
                        up = _default_up_for_direction(direction)

                    mesh = _facet_geometry(sx, sy, sz)
                    verts = np.asarray(mesh.points, dtype=np.float64).copy()
                    normal = np.asarray(direction, dtype=np.float64)
                    mapper = vtk.vtkPolyDataMapper()
                    mapper.SetInputData(mesh)
                    actor = vtk.vtkActor()
                    actor.SetMapper(mapper)
                    actor.GetProperty().SetLighting(True)
                    actor.GetProperty().SetAmbient(0.35)
                    actor.GetProperty().SetDiffuse(0.65)
                    actor.GetProperty().SetSpecular(0.1)
                    self._overlay_renderer.AddActor(actor)

                    target = ViewCubeTarget(
                        key=key,
                        kind=kind,
                        label=label,
                        direction=direction,
                        up=up,
                    )
                    self._targets[key] = target
                    self._target_actors[key] = actor
                    self._target_polygons[key] = (verts, normal)

        for spec in _FACE_SPECS:
            label_mesh = _face_label_polydata(spec)
            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputData(label_mesh)
            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            actor.SetPickable(False)
            actor.GetProperty().SetLighting(False)
            self._overlay_renderer.AddActor(actor)
            self._label_actors.append(actor)

        outline_mesh = _build_chamfer_outline_mesh()
        outline_mapper = vtk.vtkPolyDataMapper()
        outline_mapper.SetInputData(outline_mesh)
        outline_actor = vtk.vtkActor()
        outline_actor.SetMapper(outline_mapper)
        outline_actor.SetPickable(False)
        outline_actor.GetProperty().SetLineWidth(1.2)
        outline_actor.GetProperty().SetLighting(False)
        self._overlay_renderer.AddActor(outline_actor)
        self._outline_actor = outline_actor

    def apply_theme(self, *, dark_mode: bool) -> None:
        self._dark_mode = dark_mode
        axis_color = (0.9, 0.93, 0.97) if dark_mode else (0.2, 0.25, 0.33)
        for axis in "XYZ":
            caption = getattr(
                self._axes_actor,
                f"Get{axis}AxisCaptionActor2D",
            )()
            text_property = caption.GetCaptionTextProperty()
            text_property.SetColor(*axis_color)
            text_property.SetBold(True)
            text_property.SetFontSize(14)

        label_color = (0.92, 0.95, 0.99) if dark_mode else (0.14, 0.20, 0.30)
        for actor in self._label_actors:
            actor.GetProperty().SetColor(*label_color)

        if self._outline_actor is not None:
            outline_color = (0.42, 0.50, 0.62) if dark_mode else (0.55, 0.62, 0.72)
            self._outline_actor.GetProperty().SetColor(*outline_color)

        self._refresh_target_colors()

    def _refresh_target_colors(self) -> None:
        if self._dark_mode:
            palette = {
                "face": (0.20, 0.25, 0.35),
                "edge": (0.16, 0.21, 0.30),
                "corner": (0.14, 0.18, 0.26),
                "hover": (0.31, 0.50, 0.92),
            }
        else:
            palette = {
                "face": (0.91, 0.94, 0.98),
                "edge": (0.83, 0.87, 0.93),
                "corner": (0.77, 0.82, 0.90),
                "hover": (0.25, 0.45, 0.88),
            }
        for key, actor in self._target_actors.items():
            target = self._targets[key]
            color = palette["hover"] if key == self._hovered_key else palette[target.kind]
            actor.GetProperty().SetColor(*color)

    def sync_from_main_camera(self) -> None:
        if self._syncing_camera:
            return
        self._syncing_camera = True
        try:
            main_cam = self._plotter.renderer.GetActiveCamera()
            pos = np.asarray(main_cam.GetPosition(), dtype=np.float64)
            focal = np.asarray(main_cam.GetFocalPoint(), dtype=np.float64)
            view_dir = pos - focal
            dist = float(np.linalg.norm(view_dir))
            if dist <= 0.0 or not np.all(np.isfinite(view_dir)):
                view_dir = np.array((1.0, 1.0, 1.0), dtype=np.float64)
                dist = float(np.linalg.norm(view_dir))
            unit_dir = view_dir / dist
            cam = self._overlay_renderer.GetActiveCamera()
            cam.SetFocalPoint(0.0, 0.0, 0.0)
            cam.SetPosition(*(unit_dir * 4.0))
            cam.SetViewUp(*main_cam.GetViewUp())
            self._overlay_renderer.ResetCameraClippingRange()
        finally:
            self._syncing_camera = False

    def align_to_target(self, target_or_key: ViewCubeTarget | str) -> ViewCubeTarget:
        target = (
            self._targets[target_or_key]
            if isinstance(target_or_key, str)
            else target_or_key
        )
        main_renderer = self._plotter.renderer
        main_cam = main_renderer.GetActiveCamera()
        focal = np.asarray(main_cam.GetFocalPoint(), dtype=np.float64)
        pos = np.asarray(main_cam.GetPosition(), dtype=np.float64)
        distance = float(np.linalg.norm(pos - focal))
        if not np.isfinite(distance) or distance <= 1e-9:
            distance = 4.0

        bounds = main_renderer.ComputeVisiblePropBounds()
        if all(np.isfinite(bounds)) and bounds[0] <= bounds[1]:
            focal = np.array(
                [
                    0.5 * (bounds[0] + bounds[1]),
                    0.5 * (bounds[2] + bounds[3]),
                    0.5 * (bounds[4] + bounds[5]),
                ],
                dtype=np.float64,
            )

        direction = np.asarray(target.direction, dtype=np.float64)
        main_cam.SetFocalPoint(*focal)
        main_cam.SetPosition(*(focal + direction * distance))
        main_cam.SetViewUp(*target.up)
        main_cam.OrthogonalizeViewUp()
        self._plotter.reset_camera()
        main_renderer.ResetCameraClippingRange()
        self.sync_from_main_camera()
        self._plotter.render_window.Render()
        if self._on_view_aligned is not None:
            self._on_view_aligned(target.label)
        return target

    def align_isometric_home(self) -> ViewCubeTarget:
        return self.align_to_target("corner_top_front_right")

    def _viewport_pixel_size(self) -> tuple[float, float]:
        rw_w, rw_h = self._plotter.render_window.GetSize()
        if rw_w > 0 and rw_h > 0:
            return float(rw_w), float(rw_h)
        interactor = self._plotter.interactor
        dpr = interactor.devicePixelRatioF() if hasattr(interactor, "devicePixelRatioF") else 1.0
        return float(max(1, interactor.width()) * dpr), float(max(1, interactor.height()) * dpr)

    def _qt_to_vtk_pos(self, pos: QtCore.QPoint) -> tuple[float, float]:
        interactor = self._plotter.interactor
        w, h = self._viewport_pixel_size()
        dpr = interactor.devicePixelRatioF() if hasattr(interactor, "devicePixelRatioF") else 1.0
        widget_h = max(1, interactor.height())
        if h > 0 and abs(h - widget_h * dpr) <= 4:
            x = pos.x() * dpr
            y = h - 1.0 - pos.y() * dpr
        else:
            x = float(pos.x())
            y = float(widget_h - 1 - pos.y())
        return float(x), float(y)

    def _is_in_overlay_viewport(self, vtk_x: float, vtk_y: float) -> bool:
        w, h = self._viewport_pixel_size()
        if w <= 0.0 or h <= 0.0:
            return False
        nx = vtk_x / w
        ny = vtk_y / h
        xmin, ymin, xmax, ymax = self._VIEWPORT
        return xmin <= nx <= xmax and ymin <= ny <= ymax

    def _pick_target_at(self, vtk_x: float, vtk_y: float) -> ViewCubeTarget | None:
        if not self._is_in_overlay_viewport(vtk_x, vtk_y):
            return None
        w, h = self._viewport_pixel_size()
        xmin, ymin, xmax, ymax = self._VIEWPORT
        vp_w = (xmax - xmin) * w
        vp_h = (ymax - ymin) * h
        if vp_w <= 0.0 or vp_h <= 0.0:
            return None
        ndc_x = 2.0 * ((vtk_x / w - xmin) / (xmax - xmin)) - 1.0
        ndc_y = 2.0 * ((vtk_y / h - ymin) / (ymax - ymin)) - 1.0

        cam = self._overlay_renderer.GetActiveCamera()
        cam_pos = np.asarray(cam.GetPosition(), dtype=np.float64)
        cam_focal = np.asarray(cam.GetFocalPoint(), dtype=np.float64)
        fwd = cam_focal - cam_pos
        fwd_norm = float(np.linalg.norm(fwd))
        if fwd_norm <= 0.0:
            return None
        fwd = fwd / fwd_norm
        up = np.asarray(cam.GetViewUp(), dtype=np.float64)
        up = up - np.dot(up, fwd) * fwd
        up_norm = float(np.linalg.norm(up))
        if up_norm <= 0.0:
            return None
        up = up / up_norm
        right = np.cross(fwd, up)

        scale = cam.GetParallelScale()
        aspect = vp_w / vp_h
        ray_origin = (
            cam_pos
            + right * (ndc_x * scale * aspect)
            + up * (ndc_y * scale)
        )

        best_key: str | None = None
        best_t = math.inf
        for key, (verts, normal) in self._target_polygons.items():
            denom = float(np.dot(normal, fwd))
            if denom >= -1e-6:
                continue
            t = float(np.dot(verts[0] - ray_origin, normal) / denom)
            if t < 0.0 or t >= best_t:
                continue
            hit = ray_origin + t * fwd
            inside = True
            n_verts = len(verts)
            for idx in range(n_verts):
                edge = verts[(idx + 1) % n_verts] - verts[idx]
                if float(np.dot(np.cross(edge, hit - verts[idx]), normal)) < -1e-6:
                    inside = False
                    break
            if inside:
                best_t = t
                best_key = key

        return self._targets.get(best_key) if best_key is not None else None

    def _set_hovered_key(self, key: str | None) -> None:
        if self._hovered_key == key:
            return
        self._hovered_key = key
        self._refresh_target_colors()
        self._plotter.render_window.Render()

    def _orbit_from_drag(self, dx: float, dy: float) -> None:
        if dx == 0.0 and dy == 0.0:
            return
        main_renderer = self._plotter.renderer
        main_cam = main_renderer.GetActiveCamera()
        sensitivity = 0.55
        if dx != 0.0:
            main_cam.Azimuth(-dx * sensitivity)
        if dy != 0.0:
            main_cam.Elevation(dy * sensitivity)
        main_cam.OrthogonalizeViewUp()
        main_renderer.ResetCameraClippingRange()
        self.sync_from_main_camera()
        self._plotter.render_window.Render()

    def eventFilter(self, watched: object, event: QtCore.QEvent) -> bool:
        if watched is not self._plotter.interactor:
            return super().eventFilter(watched, event)

        event_type = event.type()
        if event_type == QtCore.QEvent.Type.Leave:
            if self._hovered_key is not None:
                self._set_hovered_key(None)
            return False

        if event_type not in (
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QEvent.Type.MouseMove,
            QtCore.QEvent.Type.MouseButtonRelease,
        ) or not isinstance(event, QtGui.QMouseEvent):
            return False

        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        vtk_x, vtk_y = self._qt_to_vtk_pos(pos)

        if event_type == QtCore.QEvent.Type.MouseButtonPress:
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                target = self._pick_target_at(vtk_x, vtk_y)
                if target is not None:
                    self._press_pos = pos
                    self._last_pos = pos
                    self._dragging = False
                    self._set_hovered_key(target.key)
                    return True
            return False

        if event_type == QtCore.QEvent.Type.MouseMove:
            if self._press_pos is not None and self._last_pos is not None:
                delta = pos - self._last_pos
                if (
                    not self._dragging
                    and (pos - self._press_pos).manhattanLength()
                    >= self._DRAG_THRESHOLD_PX
                ):
                    self._dragging = True
                if self._dragging:
                    self._orbit_from_drag(float(delta.x()), float(delta.y()))
                self._last_pos = pos
                return True
            target = self._pick_target_at(vtk_x, vtk_y)
            self._set_hovered_key(target.key if target is not None else None)
            return False

        if event_type == QtCore.QEvent.Type.MouseButtonRelease:
            if (
                event.button() == QtCore.Qt.MouseButton.LeftButton
                and self._press_pos is not None
            ):
                was_dragging = self._dragging
                self._press_pos = None
                self._last_pos = None
                self._dragging = False
                if not was_dragging:
                    target = self._pick_target_at(vtk_x, vtk_y)
                    if target is not None:
                        self.align_to_target(target)
                return True

        return False

    def cleanup(self) -> None:
        if self._camera_observer_id is not None:
            main_camera = self._plotter.renderer.GetActiveCamera()
            if main_camera is not None:
                main_camera.RemoveObserver(self._camera_observer_id)
            self._camera_observer_id = None
        if hasattr(self._plotter, "interactor") and self._plotter.interactor is not None:
            self._plotter.interactor.removeEventFilter(self)
