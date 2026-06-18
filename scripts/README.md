# scripts/

Helper tooling for USB2244 protocol work. These are operator utilities, not part
of the importable `usb2244` package.

## `capture-usbpcap.ps1`

Records USB traffic with [USBPcap](https://desowin.org/usbpcap/) so you can verify
or extend the EEPROM programming protocol. Self-elevates (USBPcap needs admin).

```powershell
# 1. find which root hub the board is on
./capture-usbpcap.ps1 -List

# 2. start capturing (defaults to both hubs, output under %TEMP%\usb2244-capture)
./capture-usbpcap.ps1 -Start

#    ... now perform the operation you want to capture (e.g. a USBDM "Program") ...

# 3. stop
./capture-usbpcap.ps1 -Stop
```

Then dissect the `.pcap` with Wireshark/tshark. The vendor commands are SCSI CDBs
inside the USB mass-storage CBWs (filter `frame contains cf:54`); the CDB begins
right after the `55 53 42 43` ("USBC") signature. The full decode and worked
examples are in [`../protocol/USB2244-usb-programming-protocol.md`](../protocol/USB2244-usb-programming-protocol.md),
section 8–9.

## Reading / writing the board

Use the CLI (run from an elevated shell — raw `PhysicalDrive` access needs admin):

```
python -m usb2244.cli list
python -m usb2244.cli read
python -m usb2244.cli backup --drive N -o board.bin
python -m usb2244.cli set --product "My Reader" --yes
python -m usb2244.cli set --increment-serial --yes      # batch programming
```
