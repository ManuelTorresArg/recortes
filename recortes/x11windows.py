"""Detección de ventanas visibles en X11 (para la autoselección al pasar el mouse)."""
from __future__ import annotations


def list_window_rects() -> list[tuple[int, int, int, int]]:
    """Rects (x, y, w, h) en píxeles físicos del root, de la ventana superior a la inferior.

    Devuelve [] si no hay X11 o python-xlib no está disponible.
    """
    try:
        from Xlib import X, display
    except ImportError:
        return []
    try:
        d = display.Display()
    except Exception:
        return []
    try:
        root = d.screen().root
        atom = d.intern_atom
        stacking = root.get_full_property(atom("_NET_CLIENT_LIST_STACKING"), X.AnyPropertyType)
        if not stacking:
            return []
        hidden = atom("_NET_WM_STATE_HIDDEN")
        desktop_type = atom("_NET_WM_WINDOW_TYPE_DESKTOP")
        out = []
        for wid in reversed(list(stacking.value)):
            try:
                w = d.create_resource_object("window", wid)
                if w.get_attributes().map_state != X.IsViewable:
                    continue
                st = w.get_full_property(atom("_NET_WM_STATE"), X.AnyPropertyType)
                if st and hidden in st.value:
                    continue
                wt = w.get_full_property(atom("_NET_WM_WINDOW_TYPE"), X.AnyPropertyType)
                if wt and desktop_type in wt.value:
                    continue
                g = w.get_geometry()
                pos = root.translate_coords(w, 0, 0)
                x, y, ww, hh = pos.x, pos.y, g.width, g.height
                fe = w.get_full_property(atom("_NET_FRAME_EXTENTS"), X.AnyPropertyType)
                if fe and len(fe.value) == 4:  # decoración del WM
                    l, r, t, b = fe.value
                    x, y, ww, hh = x - l, y - t, ww + l + r, hh + t + b
                ge = w.get_full_property(atom("_GTK_FRAME_EXTENTS"), X.AnyPropertyType)
                if ge and len(ge.value) == 4:  # sombras de ventanas CSD (GTK)
                    l, r, t, b = ge.value
                    x, y, ww, hh = x + l, y + t, ww - l - r, hh - t - b
                if ww > 0 and hh > 0:
                    out.append((x, y, ww, hh))
            except Exception:
                continue
        return out
    except Exception:
        return []
    finally:
        d.close()
