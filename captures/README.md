# captures/

Raw USBPcap recordings used to reverse-engineer and confirm the EEPROM
programming protocol. The `.pcap` files are **git-ignored** (large binaries kept
locally as evidence); only this README is tracked.

Decoded findings live in
[`../protocol/USB2244-usb-programming-protocol.md`](../protocol/USB2244-usb-programming-protocol.md);
the extracted golden image is committed at
`../tests/fixtures/usbdm_golden_write_512.bin`.

| File | What it contains |
|---|---|
| `w5_hub2.pcap` | **The definitive capture** — a successful USBDM program on the target hub, including the `CF 54 04` write (frame 11097) + 512-byte payload (11099) and the post-write verify reads. |
| `w5_hub1.pcap` | The other root hub during the same session (the look-alike reader USBDM only polls). |
| `usbdm_write.pcap` | First read-only capture (decoded the `CF 54 00/02/03` read bursts). |
| `usbdm_write{2,3,4}.pcap` | Earlier attempts (wrong hub) — kept for completeness. |

Re-capture with [`../scripts/capture-usbpcap.ps1`](../scripts/capture-usbpcap.ps1).
