"""CraftCAD — çizim öncelikli CAD eklentisi."""


def register():
    from . import ui
    ui.register()


def unregister():
    from . import ui
    ui.unregister()
