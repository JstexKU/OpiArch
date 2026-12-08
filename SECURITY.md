# Security

This project is pre-alpha. Report vulnerabilities privately through GitHub private vulnerability reporting if enabled; otherwise request a private contact channel without posting exploit details or secrets. Do not publish device dumps, SSH keys, Wi-Fi credentials or proxy profiles. Never run untrusted public PR code on personal self-hosted runners. CI uses hosted runners and read-only permissions. Review bootloader and installer changes before physical testing.

Pre-alpha images are engineering candidates, not approved releases. Use local console or unique first-boot provisioning; shared root bootstrap is only an explicit trusted-isolated-LAN opt-in. Never expose bootstrap SSH to the Internet. Live SPI updates and physical migration writes remain disabled. Current audit status and unresolved release gates: [security/README.md](security/README.md). Do not publish configured images, host keys, credential hashes or backups.
