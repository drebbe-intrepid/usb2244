from usb2244 import dfu
from usb2244.dfu import Dfu


class FakeCtrl:
    """Records control transfers; returns queued responses for IN transfers."""
    def __init__(self, in_responses=None):
        self.calls = []
        self._in = list(in_responses or [])

    def __call__(self, bmRequestType, bRequest, wValue, wIndex, data_or_length):
        self.calls.append((bmRequestType, bRequest, wValue, wIndex,
                           data_or_length))
        if bmRequestType == dfu.REQTYPE_IN:
            return self._in.pop(0)
        return len(data_or_length) if data_or_length else 0


def test_detach_sends_correct_transfer():
    fake = FakeCtrl()
    Dfu(fake, interface=0).detach(timeout_ms=1000)
    assert fake.calls[0] == (dfu.REQTYPE_OUT, dfu.DFU_DETACH, 1000, 0, None)


def test_download_sends_block_and_data():
    fake = FakeCtrl()
    n = Dfu(fake).download(block_num=2, data=b"\xAA\xBB")
    assert fake.calls[0] == (dfu.REQTYPE_OUT, dfu.DFU_DNLOAD, 2, 0, b"\xAA\xBB")
    assert n == 2


def test_upload_requests_length_and_returns_data():
    fake = FakeCtrl(in_responses=[b"\x01\x02\x03\x04"])
    out = Dfu(fake).upload(block_num=0, length=4)
    assert fake.calls[0] == (dfu.REQTYPE_IN, dfu.DFU_UPLOAD, 0, 0, 4)
    assert out == b"\x01\x02\x03\x04"


def test_get_status_parses_response():
    fake = FakeCtrl(in_responses=[bytes([0, 5, 0, 0, dfu.STATE_DFU_IDLE, 0])])
    st = Dfu(fake).get_status()
    assert fake.calls[0] == (dfu.REQTYPE_IN, dfu.DFU_GETSTATUS, 0, 0, 6)
    assert st.state == dfu.STATE_DFU_IDLE and st.is_ok


def test_clear_status_and_abort():
    fake = FakeCtrl()
    d = Dfu(fake)
    d.clear_status()
    d.abort()
    assert fake.calls[0][:2] == (dfu.REQTYPE_OUT, dfu.DFU_CLRSTATUS)
    assert fake.calls[1][:2] == (dfu.REQTYPE_OUT, dfu.DFU_ABORT)


def test_interface_is_passed_as_windex():
    fake = FakeCtrl(in_responses=[bytes([0, 0, 0, 0, 2, 0])])
    Dfu(fake, interface=3).get_status()
    assert fake.calls[0][3] == 3
