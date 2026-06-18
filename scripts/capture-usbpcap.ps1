<#
.SYNOPSIS
  Capture USB traffic with USBPcap for reverse-engineering / verifying the
  USB2244 EEPROM programming protocol.

.DESCRIPTION
  Wraps USBPcapCMD so you can record one or more root hubs to .pcap files and
  stop cleanly. Capturing ALL devices on a hub (-A) is the default so a device
  that re-enumerates mid-capture (e.g. after a write) is still recorded.

  Requires Administrator (USBPcap opens a kernel device). The script self-elevates.

  NOTE: the USB2244 board is the "HS-COMBO" mass-storage device. Use -List to see
  which USBPcapN root hub it sits on, then -Start that hub. When unsure, capture
  every hub. See protocol/USB2244-usb-programming-protocol.md, section 9.

.EXAMPLE
  # See the hubs and the device tree on each:
  ./capture-usbpcap.ps1 -List

.EXAMPLE
  # Start capturing two hubs, do the USBDM program, then stop:
  ./capture-usbpcap.ps1 -Start -Hub USBPcap1,USBPcap2 -OutDir C:\caps
  #   ... perform the program in USBDM ...
  ./capture-usbpcap.ps1 -Stop
#>
[CmdletBinding()]
param(
  [switch]$List,
  [switch]$Start,
  [switch]$Stop,
  [string[]]$Hub = @('USBPcap1', 'USBPcap2'),
  [string]$OutDir = "$env:TEMP\usb2244-capture"
)

$ErrorActionPreference = 'Stop'
$cmd = 'C:\Program Files\USBPcap\USBPcapCMD.exe'
if (-not (Test-Path $cmd)) { throw "USBPcapCMD not found at $cmd (install USBPcap)." }

function Test-Admin {
  $id = [Security.Principal.WindowsIdentity]::GetCurrent()
  (New-Object Security.Principal.WindowsPrincipal $id).IsInRole(
    [Security.Principal.WindowsBuiltinRole]::Administrator)
}

if (($Start -or $Stop) -and -not (Test-Admin)) {
  # Re-launch elevated, preserving arguments.
  $argline = @('-File', $PSCommandPath) + $MyInvocation.UnboundArguments
  Start-Process powershell.exe -Verb RunAs -ArgumentList $argline
  return
}

if ($List) {
  & $cmd --extcap-interfaces
  foreach ($h in $Hub) {
    "`n==== \\.\$h ===="
    & $cmd --extcap-interface "\\.\$h" --extcap-config |
      Where-Object { $_ -match 'display=\[' }
  }
  return
}

if ($Stop) {
  taskkill /F /IM USBPcapCMD.exe 2>$null | Out-Null
  "stopped all USBPcapCMD captures"
  return
}

if ($Start) {
  New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
  foreach ($h in $Hub) {
    $out = Join-Path $OutDir "$h.pcap"
    Remove-Item $out -ErrorAction SilentlyContinue
    Start-Process -FilePath $cmd `
      -ArgumentList @('-d', "\\.\$h", '-A', '-o', $out) -WindowStyle Hidden
    "capturing \\.\$h -> $out"
  }
  Start-Sleep -Seconds 2
  $n = @(Get-Process USBPcapCMD -ErrorAction SilentlyContinue).Count
  "$n capture process(es) running. Reproduce the operation, then: -Stop"
  return
}

Get-Help $PSCommandPath
