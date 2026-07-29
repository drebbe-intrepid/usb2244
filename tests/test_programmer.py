from usb2244 import config, programmer, scsi


class _FakeDrive:
    """Fake ScsiDrive backed by a shared class-level store."""
    store: dict = {}
    persist = True

    def __init__(self, index, ioctl=None):
        self.index = index

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read_config(self):
        return _FakeDrive.store[self.index]

    def write_image(self, image):
        if _FakeDrive.persist:
            _FakeDrive.store[self.index] = image[:256]


def _install(monkeypatch, index, current, persist=True):
    _FakeDrive.store = {index: current}
    _FakeDrive.persist = persist
    monkeypatch.setattr(scsi, "ScsiDrive", _FakeDrive)
    monkeypatch.setattr(scsi, "find_usb2244_drives", lambda *a, **k: [(index, None)])


def _image(**kw):
    from usb2244 import imagefile
    return imagefile.build_eeprom_image(config.encode(config.Config(**kw)))


def test_program_image_verifies_on_persist(monkeypatch):
    _install(monkeypatch, 4, config.encode(config.Config(product="Old")))
    stages = []
    result = programmer.program_image(4, _image(product="New"),
                                      progress=stages.append)
    assert result.written and result.verified
    assert result.mismatch_offsets == []
    assert "writing" in stages and "verified" in stages
    assert config.decode(_FakeDrive.store[4]).product == "New"


def test_program_image_reports_mismatch_when_not_persisted(monkeypatch):
    _install(monkeypatch, 4, config.encode(config.Config(product="Old")),
             persist=False)
    result = programmer.program_image(4, _image(product="New"))
    assert result.written and not result.verified
    assert result.readback is not None and result.mismatch_offsets


def test_readback_config_returns_none_when_serial_never_matches(monkeypatch):
    _install(monkeypatch, 4, config.encode(config.Config(serial_number="111")))
    out = programmer.readback_config(4, "999", retries=3, delay=0,
                                     sleep=lambda _s: None)
    assert out is None


def test_readback_config_default_waits_up_to_45_seconds(monkeypatch):
    _install(monkeypatch, 4, config.encode(config.Config(serial_number="111")))
    delays = []

    out = programmer.readback_config(4, "999", sleep=delays.append)

    assert out is None
    assert len(delays) == 89
    assert sum(delays) == 44.5
