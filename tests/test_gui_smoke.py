import pytest


def _root_or_skip():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available")
    return root


def test_app_constructs_and_roundtrips_values():
    from usb2244 import gui
    from usb2244.config import Config
    from usb2244 import formmodel
    root = _root_or_skip()
    try:
        app = gui.App(root)
        cfg = Config(product="Smoke Test", max_power=0x32)
        app.set_values(formmodel.config_to_values(cfg))
        root.update_idletasks()
        assert app.current_config().product == "Smoke Test"
        assert app.current_config().max_power == 0x32
    finally:
        root.destroy()


def test_changed_fields_are_highlighted_vs_default():
    from usb2244 import gui
    from usb2244.config import Config
    from usb2244 import formmodel
    root = _root_or_skip()
    try:
        app = gui.App(root)
        app.set_values(formmodel.config_to_values(Config()))
        root.update_idletasks()
        normal = str(app._normal_label_bg)
        # defaults -> nothing highlighted
        assert str(app.field_labels["product"].cget("background")) == normal
        # change one field -> only that label turns yellow
        app.set_values(formmodel.config_to_values(Config(product="Changed")))
        root.update_idletasks()
        assert str(app.field_labels["product"].cget("background")) == app._highlight_bg
        assert str(app.field_labels["serial_number"].cget("background")) == normal
    finally:
        root.destroy()


def test_main_is_callable():
    from usb2244 import gui
    assert callable(gui.main)
