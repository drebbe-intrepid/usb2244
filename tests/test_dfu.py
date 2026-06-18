from usb2244 import dfu


def test_request_codes():
    assert dfu.DFU_DETACH == 0
    assert dfu.DFU_DNLOAD == 1
    assert dfu.DFU_UPLOAD == 2
    assert dfu.DFU_GETSTATUS == 3
    assert dfu.DFU_CLRSTATUS == 4
    assert dfu.DFU_GETSTATE == 5
    assert dfu.DFU_ABORT == 6


def test_request_type_directions():
    assert dfu.REQTYPE_OUT == 0x21
    assert dfu.REQTYPE_IN == 0xA1


def test_states_and_status_enums():
    assert dfu.STATE_DFU_IDLE == 2
    assert dfu.STATE_DFU_DNLOAD_IDLE == 5
    assert dfu.STATE_DFU_ERROR == 10
    assert dfu.STATUS_OK == 0


def test_dfu_status_parse():
    st = dfu.DfuStatus.parse(bytes([0x00, 0x05, 0x00, 0x00, 0x02, 0x00]))
    assert st.status == 0
    assert st.poll_timeout_ms == 5
    assert st.state == dfu.STATE_DFU_IDLE
    assert st.i_string == 0
    assert st.is_ok is True


def test_dfu_status_parse_rejects_short():
    import pytest
    with pytest.raises(ValueError, match="6 bytes"):
        dfu.DfuStatus.parse(bytes([0, 0, 0]))
