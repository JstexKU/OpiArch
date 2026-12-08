# OPI-010-FIX-03 — interactive first boot

Local tty1 uses dialog when available, with English/Russian wizard text and installed locale, timezone and console keymap choices. SSH and unavailable dialog retain the authenticated text flow. Administrator creation still precedes configuration to close root SSH immediately; the wizard never passes passwords in process arguments. Remaining settings are staged in memory, reviewable before applying. Back navigation covers configuration steps; after interruption, authenticate as the administrator and run sudo opiarch-firstboot configure. No credentials or draft state persist in the wizard. Network selection supports existing/offline, Ethernet and discovered Wi-Fi via NetworkManager; nmcli prompts for secrets. Missing firmware may prevent Wi-Fi discovery. Optional applications require the existing signed full-upgrade backend. Reboot requires confirmation. No kernel changes.

FIX-02 image acceptance must finish before this overlay is integrated into new candidates. Physical console fonts, small-screen layout and local dialog flow need retesting.

FIX-02 and FIX-03 CI completed successfully. Combined images are based on verified FIX-02 without package transactions. Authenticated explicit text mode: `sudo opiarch-firstboot configure --text`. Physical retest is still required.
