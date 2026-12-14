# Official Alpha package provenance

The official release kit from `main` contains `catalog.json`, `release-inputs.json`, `SHA256SUMS`, and the two image inventories. Use this catalog with the testing ZIP identified in that receipt. The package job builds Management, Control Center and Branding once as `any`, preserves all three files, and supplies those same files to the image jobs. The compact update takes the same Management and Control Center bytes.

| Package | Version | Source |
| --- | --- | --- |
| linux-opiarch | 7.3.8-2 | Reused byte-for-byte from accepted boot artifact 16565402531 |
| opiarch-kernel-hooks | 1-1 | Reused byte-for-byte from accepted rootfs dependency artifact 16176655793 |
| uboot-opiarch | 2026.01-3 | Reused byte-for-byte from accepted boot artifact 16565402531 |
| opiarch-branding | 0.1.0-8 | Built from official main |
| opiarch-management | 0.1.0-15 | Built from official main |
| opiarch-control-center | 0.1.0-13 | Built from official main |

The [pinned input contract](official-alpha-inputs.json) identifies the archived sources of the reused boot bytes. Their original receipt is retained for each reused package. The previously prepared local Branding package is a historical build with a separate [receipt](history/alpha-branding-build-opi023-local.json). It is not an input to the official build.

[Signing and publication on gigarch](alpha-publication.md)
