"""Yüzey analizinin görünümde çizimi: zebra, Gauss / ortalama eğrilik, ortak kenar sürekliliği.

Değerler kesin B-spline'dan hesaplanır; mesh yalnızca üzerine boyanan yüzeydir. Zebra her
pikselde yansıma vektöründen hesaplanır (kendi GPU gölgelendiricimiz).
"""

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from ..core import analysis
from ..core.surface import TensorSurface
from . import store

LIMIT = {}          # mod -> son çizilen renk ölçeği
DEVSTAT = {}        # obje adı -> (en büyük |sapma|, ortalama |sapma|) mm, referanstan
_batches = {}       # obje adı -> (anahtar, batch)
_cont = {}          # (a, rev, b, rev, kenar, kenar) -> süreklilik
_shader = None

EDGE_COLORS = {2: (0.3, 0.9, 0.4, 1.0), 1: (1.0, 0.85, 0.2, 1.0), 0: (1.0, 0.25, 0.25, 1.0),
               -1: (0.85, 0.3, 1.0, 1.0)}

VERT = """
void main() {
    vP = pos;
    vN = nor;
    vC = col;
    gl_Position = viewProj * vec4(pos, 1.0);
    gl_Position.z -= 0.0005 * gl_Position.w;
}
"""

FRAG = """
void main() {
    vec3 N = normalize(vN);
    vec3 V = (persp == 1) ? normalize(vP - camPos) : normalize(viewDir);
    if (dot(N, V) > 0.0) {
        N = -N;
    }
    float shade = 0.35 + 0.65 * abs(dot(N, V));
    if (mode == 0) {
        vec3 R = reflect(V, N);
        float t = acos(clamp(R.z, -1.0, 1.0)) / 3.14159265 * freq;
        float s = step(0.5, fract(t));
        fragColor = vec4(vec3(0.04 + 0.9 * s), 1.0);
    } else {
        fragColor = vec4(vC.rgb * shade, 1.0);
    }
}
"""


def _get_shader():
    global _shader
    if _shader is None:
        iface = gpu.types.GPUStageInterfaceInfo("craftcad_surf_iface")
        iface.smooth("VEC3", "vP")
        iface.smooth("VEC3", "vN")
        iface.smooth("VEC4", "vC")
        info = gpu.types.GPUShaderCreateInfo()
        info.vertex_in(0, "VEC3", "pos")
        info.vertex_in(1, "VEC3", "nor")
        info.vertex_in(2, "VEC4", "col")
        info.vertex_out(iface)
        info.push_constant("MAT4", "viewProj")
        info.push_constant("VEC3", "camPos")
        info.push_constant("VEC3", "viewDir")
        info.push_constant("INT", "persp")
        info.push_constant("INT", "mode")
        info.push_constant("FLOAT", "freq")
        info.fragment_out(0, "VEC4", "fragColor")
        info.vertex_source(VERT)
        info.fragment_source(FRAG)
        _shader = gpu.shader.create_from_info(info)
    return _shader


def _surface(obj):
    from .surface import data
    d = data(obj)
    return TensorSurface.from_dict(d["nurbs"]) if d.get("nurbs") else None


def _world(obj, pts_mm, nrm=None):
    """Dünya mm → objenin dünya konumu (Blender birimi)."""
    M = np.array(obj.matrix_world, dtype=float)
    R, t = M[:3, :3], M[:3, 3]
    p = (pts_mm / store.mm_per_bu()) @ R.T + t
    if nrm is None:
        return p
    n = nrm @ R.T
    return p, n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-30)


def _batch(obj, mode):
    from . import refmesh
    key = (obj.get(store.REV, 0), mode, int(getattr(obj, "craftcad_res", 0) or 0),
           refmesh.VERSION[0] if mode == "DEV" else 0,
           tuple(round(c, 9) for r in obj.matrix_world for c in r))
    hit = _batches.get(obj.name)
    if hit and hit[0] == key:
        return hit[1]
    S = _surface(obj)
    if S is None:
        return None
    from .surface import grid_quads, resolution
    nu, nv = resolution(obj, S, analysis_view=True)
    us, vs = np.linspace(0, 1, nu + 1), np.linspace(0, 1, nv + 1)
    K, H, n = analysis.curvature(S, us, vs)
    from .surface import data
    if data(obj).get("flip"):                       # görüntü yönü ters: normal ve H işareti
        H, n = -H, -n
    pts = S.grid(us, vs)
    p, nn = _world(obj, pts.reshape(-1, 3), n.reshape(-1, 3))
    if mode == "ZEBRA":
        cols = np.ones(pts.shape[:2] + (4,))
    elif mode == "DEV":
        if refmesh.refs():
            d = refmesh.signed(p) * store.mm_per_bu()
            a = np.abs(d)
            DEVSTAT[obj.name] = (float(a.max()), float(a.mean()))
            cols, LIMIT[mode] = analysis.colormap(d, max(float(a.max()), 1e-3))
        else:
            DEVSTAT.pop(obj.name, None)
            cols = np.ones((len(p), 4))
            LIMIT[mode] = None
    else:
        cols, LIMIT[mode] = analysis.colormap(K if mode == "GAUSS" else H)
    q = grid_quads(nu, nv)
    idx = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]]).astype(np.int32).tolist()
    b = batch_for_shader(_get_shader(), "TRIS",
                         {"pos": p.astype(np.float32).tolist(),
                          "nor": nn.astype(np.float32).tolist(),
                          "col": cols.reshape(-1, 4).astype(np.float32).tolist()}, indices=idx)
    _batches[obj.name] = (key, b)
    return b


def neighbours(obj):
    """Etkin yamanın ortak kenarlı komşuları: [(ad, kenar, komşu kenarı, süreklilik)]."""
    from .surface import data, is_surface
    d = data(obj)
    if not d.get("nurbs") or not d.get("sides"):
        return []
    out = []
    for o in bpy.data.objects:
        if o == obj or not is_surface(o):
            continue
        d2 = data(o)
        if not d2.get("nurbs") or not d2.get("sides"):
            continue
        for sa, sb in analysis.shared_sides(d["sides"], d2["sides"]):
            key = (obj.name, obj.get(store.REV, 0), o.name, o.get(store.REV, 0), sa, sb)
            if key not in _cont:
                _cont[key] = analysis.edge_continuity(_surface(obj), sa, _surface(o), sb)
            out.append((o.name, sa, sb, _cont[key]))
    return out


def draw_view(ctx):
    scene = ctx.scene
    mode = getattr(scene, "craftcad_analysis", "NONE")
    from . import features
    if mode == "NONE" or not features.on("analysis"):
        return
    from .surface import is_surface
    rv3d = ctx.region_data
    if rv3d is None:
        return
    vi = rv3d.view_matrix.inverted()
    sh = _get_shader()
    gpu.state.depth_test_set("LESS_EQUAL")
    gpu.state.depth_mask_set(True)
    sh.bind()
    sh.uniform_float("viewProj", rv3d.perspective_matrix)
    sh.uniform_float("camPos", vi.translation)
    sh.uniform_float("viewDir", -vi.col[2].xyz)
    sh.uniform_int("persp", 1 if rv3d.is_perspective else 0)
    sh.uniform_int("mode", 0 if mode == "ZEBRA" else 1)
    sh.uniform_float("freq", float(scene.craftcad_zebra))
    surfaces = [o for o in scene.objects if is_surface(o) and o.visible_get()]
    for obj in surfaces:
        b = _batch(obj, mode)
        if b is not None:
            b.draw(sh)
    gpu.state.depth_mask_set(False)
    gpu.state.depth_test_set("NONE")

    from .draw import lines, polyline_pairs
    done = set()
    for obj in surfaces:
        for other, sa, sb, c in neighbours(obj):
            if (other, obj.name) in done:
                continue
            done.add((obj.name, other))
            pts = _world(obj, np.array(c["points"]))
            lines(polyline_pairs([tuple(q) for q in pts]), EDGE_COLORS[c["level"]], 4.0)


def clear():
    _batches.clear()
    _cont.clear()
