# OPI-011C hardware integration

## Board support and known issues

| Area | Evidence on Orange Pi 3B v2.1 | Change prepared for the next candidate |
|---|---|---|
| AP6256 firmware | The four local hashes match the manifest. Wi-Fi 2.4/5 GHz scanning, 2.4 GHz association, DHCP and Bluetooth LE discovery were observed with the set. | Exact local package reproduced. Public Base/Touch inclusion is blocked pending a redistribution grant for the entire set. |
| Wi-Fi association | 5 GHz mixed WPA2/WPA3 and a separate hotspot failed on SD. The reference negotiated WPA-PSK in mixed mode. WPA2-AES-only and pure SAE remain unqualified. | Compare live FDT, SDIO/PM and identical test profiles before changing the kernel or the security policy. |
| USB touchscreen + rotation | A per-user Phosh output identity tuple solved rotation on the reported hardware and persisted after reboot. | Control Center and CLI select active outputs dynamically and review a plan before setting the tuple. Existing mappings remain until the user applies a change. |
| First boot at low resolution | An empty confirmation and reboot prompt were reported. | Explicit confirmation geometry, default No and a scrollable summary when needed. The actual board needs a focused retest. |
| Network controls | SSH without authorization can be rejected by NetworkManager as designed. | Wi-Fi scan, transient open/PSK/SAE connection, hidden SSID and saved-profile activation/disconnection via libnm. The optional profile editor handles saved passwords, priority, DHCP, IPv4/IPv6, DNS and gateway. |
| GPU and media | Panfrost OpenGL ES 3.1 and hardware H.264 decoding were exercised. A synthetic 300-frame H.264 sample completed in 8.277 s through GStreamer and 3.454 s through the separately configured FFmpeg path. | Capability and renderer diagnostics, optional PanVK and V4L2 tools. The paths are different workloads. PanVK runtime, HEVC/VP9 decode, browser acceleration, zero-copy and power remain untested. |
| Desktop | Touch session, sound and keyboard worked on the reported image. | Separate OpiArch Phosh session scopes technical launcher overrides. Touch requires a file manager, PDF viewer, video player and network editor. Base has the console package scope. |
| System identity | The current image shows Arch Linux ARM metadata. | Branding manages an `/etc/os-release` override with retained upstream ID and ID_LIKE fields. It preserves administrator overrides and restores the vendor link when appropriately removed. |

## Full kernel configuration comparison

The two local configuration files match the reported SHA256 values. After
normalizing enabled assignments and explicit disabled symbols, 14 keys differ.
Seven are version metadata for GCC, GNU assembler, linker and Rust.
Five Rust capability flags and one DRM MSM validation
entry are present only as metadata on one side. The deployable board change
among the compared configuration values is `CONFIG_NVMEM_ROCKCHIP_OTP=n → m`.
There are no differences in the compared BRCM, cfg80211, mac80211 or firmware
loader settings.

The local reference and packaged kernel use the same Linux 7.3.8 tarball SHA256
and the same Rockchip PCIe patch SHA256. A further comparison of 181 source
files in the local reference Broadcom and cfg80211 trees matched the archive.
The four reference module hashes match the reported NVMe hashes. The native
reference was cross-compiled with GCC 16.2.0 and GNU binutils 2.47. The packaged
artifact used native GCC 16.1.1 and binutils 2.46. The packaged and reference
RK3566 board DTBs have identical bytes. That result does not cover fixups or
overlays applied by the running loader.

BRCM module hash differences are expected across toolchains and do not show
a driver-source regression. Relevant remaining differences include the live
Device Tree and loader fixups, SDIO power sequencing, runtime PM and
NetworkManager profile/secrets handling. An association reject and a stale
reported BSSID do not identify their underlying cause.

## Focused physical retest

1. On both existing systems, run the same WPA2-AES-only test on an authorized
   test AP with the same band/security settings and a fresh profile. If it
   works, separately test mixed mode, PMF and SAE. Record the negotiated mode
   and result. Keep the existing working Ethernet or Wi-Fi profile for recovery.
2. Run `bash scripts/opiarch-radio-evidence.sh` for the live FDT digest, bound
   SDIO driver, module vermagic and runtime PM state. Compare before attempting
   kernel changes. Share only redacted results and omit credentials and network
   identifiers.
3. On the next licensed/private test candidate, confirm both firstboot
   confirmations on a small VT and SSH, rotate the display after mapping and
   relogin to check persistence, then check Wi-Fi GUI, saved-profile editor,
   signed package inventory and actual EGL/Vulkan device type. Use the same
   H.264 source and comparable sinks for further decoder measurements.

## Package and configuration notes

- The proprietary firmware payload is assembled only in a private local
  work area with `firmware/prepare-local-package.py`; see the existing
  [provenance and licensing follow-up](../firmware/ap6256-license-followup.md).
  Candidate copies from other boards are not a substitute for the exact
  tested set.
- `opiarchctl network scan --json` reads the cached access-point list. It can
  include local SSIDs because it is an explicit interactive query. Diagnostic
  exports remain on their separate redacted allowlist. Control Center sends
  new secrets over NetworkManager D-Bus, marks them not saved, and creates a
  volatile connection. Use the editor for explicitly saved profiles.
- `opiarchctl appearance display --json` shows session output candidates.
  Use `appearance plan-touch --device VID:PID --output CONNECTOR` and the
  reviewed token with `appearance apply-touch`. The stored value uses display
  identity, not the connector. Other compositors keep their existing controls.
- `opiarchctl performance media --json` reports DRM/V4L2 nodes, loaded drivers
  and available userspace tools. Install the optional hardware group only in a
  coherent signed update. Software renderers remain visible by device type.
- Select **OpiArch Phosh** in GDM if an existing account has already selected
  the stock Phosh session. Fresh Touch setup selects the packaged session when
  present. The additional XDG application directory is scoped to that session.
- The next Touch signed dependency resolver reads the Touch package inventory.
  It stops if the assumed existing inventory would need a partial upgrade.
  Kernel, U-Boot and existing SPI gates are unchanged. Public image readiness
  remains conditional on firmware rights and the targeted hardware checks.

## OPI-014 performance support

| Function | Implementation and evidence |
|---|---|
| CPUFreq and Panfrost devfreq | Device capabilities and available values are discovered dynamically. Synthetic policies test validation, restore and rollback. Frequency limits and governor behavior still require RK3566 validation. |
| Temperature and cooling | Reads thermal trips and cooling state, plus fan RPM where hwmon exports it. Fan control and the Phosh battery indication need board data. |
| Memory and storage | Reads PSI, ZRAM and supported scheduler lists. ZRAM settings are deferred to reboot. The specific SD/NVMe/eMMC/USB controls still need board verification. |
| Sleep and brightness | Sleep capability is reported without enabling suspend. Brightness requires a backlight interface. |

## OPI-016 radio and display

OPI-015 on Orange Pi 3B v2.1 demonstrated AP6256 initialization with the verified
owner firmware, 2.4/5 GHz scan, data transfer on Smart and Bluetooth LE discovery.
The strongest remaining Wi-Fi check is one fresh WPA2-AES-only profile on each
of the spare SD and known-good NVMe. Compare `opiarch-radio-evidence` before
associating and after the result, including live FDT and SDIO runtime PM.
Compare per-profile key management, PMF and randomized MAC settings without
changing global security or Ethernet. A successful scan, BLE discovery or
PanVK enumeration does not qualify association, pairing or Vulkan applications.
