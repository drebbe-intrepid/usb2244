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


def test_main_is_callable():
    from usb2244 import gui
    assert callable(gui.main)
