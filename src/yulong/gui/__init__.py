"""Optional Linux desktop. CLI imports do not require Qt."""

import os
from yulong.core import Error


def launch(root):
    try:
        from .shell import Desktop as Window, W
    except ImportError:
        raise Error(
            "GUI_UNAVAILABLE",
            hint="Install yulong-infra[gui] and Qt platform dependencies.",
        ) from None
    if not any(os.getenv(k) for k in ("WAYLAND_DISPLAY", "DISPLAY", "QT_QPA_PLATFORM")):
        raise Error("DISPLAY_UNAVAILABLE")
    app = W.QApplication(["YuLong"])
    window = Window(root)
    window.show()
    return app.exec()
