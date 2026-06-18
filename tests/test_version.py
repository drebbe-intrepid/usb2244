import usb2244


def test_version_is_a_string():
    assert isinstance(usb2244.__version__, str)
    assert usb2244.__version__ != ""
