"""Blender olmadan Blender katmanını içe aktarmak için sahte bpy / gpu / blf / mathutils modülleri.

Yalnız testler içindir (devkit/tests/test_ui_import.py): Blender'da bu dosya hiç yüklenmez.
"""

import sys
import types


class _Meta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        sub = _Meta(name, (_Stub,), {})
        setattr(cls, name, sub)
        return sub


class _Stub(metaclass=_Meta):
    def __init__(self, *a, **k):
        pass

    def __call__(self, *a, **k):
        return _Stub()

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Stub()

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return False


class _Module(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        sub = _Meta(name, (_Stub,), {})
        setattr(self, name, sub)
        return sub


def install():
    if "bpy" in sys.modules:
        return False
    for name in ("bpy", "bpy.types", "bpy.props", "bpy.utils", "bpy.app", "bpy.app.handlers", "bpy.ops", "bpy_extras",
                 "bpy_extras.view3d_utils", "bpy_extras.io_utils", "gpu", "gpu.types", "gpu.state",
                 "gpu.shader", "gpu_extras", "gpu_extras.batch", "blf", "mathutils",
                 "mathutils.geometry", "mathutils.bvhtree", "bmesh"):
        m = _Module(name)
        sys.modules[name] = m
        if "." in name:
            parent, child = name.rsplit(".", 1)
            setattr(sys.modules[parent], child, m)
    sys.modules["bpy.app.handlers"].persistent = lambda f: f
    sys.modules["bpy_extras.io_utils"].ExportHelper = type("ExportHelper", (), {})
    sys.modules["bpy_extras.io_utils"].ImportHelper = type("ImportHelper", (), {})
    return True
