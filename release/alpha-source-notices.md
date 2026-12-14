# OpiArch Alpha source and notices

The CI archive `opiarch-alpha.1-opiarch-sources.tar.zst` contains corresponding source material for the six OpiArch packages. Its `SHA256SUMS` identifies each input. The official main CI ships Branding 0.1.0-8 in both images and testing generation 1. Its receipt pins the actual main commit and artifact IDs. The previously accepted OPI-022 engineering artifacts remain historical evidence.

| Material | Source and verification |
| --- | --- |
| Management, Control Center | Complete OpiArch tree at the official main commit, with original GPL-3.0 license, assets and build scripts |
| Branding 0.1.0-8 | Branding sources and recipe in the official main source tree. PNG generation is recorded in `scripts/package-engineering-refresh.sh`. |
| Kernel hooks | Complete OpiArch source tree at `8e12e6ce23c6403c990ba1cab82f9ab6114080ec` |
| Linux 7.3.8-opiarch-pciefix | Exact pinned Linux 7.3.8 source archive and detached upstream signature, Linux COPYING, exact OpiArch kernel build tree at `56cd3d7786c5356ae1e47af9f667f7299444bff5`, package recipe, built config and patches from the verified boot input archive |
| U-Boot 2026.01-3 | U-Boot source from artifact 16177464299, upstream commit `127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3`, effective configuration and compiler information, OpiArch build tree at `b6de7104dadb4c4704730a9fa58937b860efccbe`, and packaging/tools tree at `943810efd78913ffac2d63075e31c9f3d7fa1868` |
| Rockchip components | Exact license accompanying the accepted U-Boot archive, checked against the copy inside the Pacman package. The source kit contains the pinned commit and blob checksums. Standalone vendor blobs and private AP6256 are excluded. |

Offer this source archive alongside the OpiArch binaries. Keep the matching source and notices available for the distribution period. The text of the pinned Rockchip license is included in the U-Boot package. Also attach the copy from `notices/` to the image distribution. Review the intended delivery against sections 2.1(b) and 2.2 of that exact license before enabling public downloads of the images or the U-Boot package. The source archive preserves the upstream notices and records the build inputs. Distribution terms of those inputs are unchanged.

## Remaining third-party image inputs

This set covers the six OpiArch packages. The images also include the Arch Linux ARM fallback kernel, distribution packages and firmware outside the OpiArch package set. The earlier license review recorded priority signed package identities and notices, but the reviewed archives yielded zero exact recipe matches in CI 48124207291. That historical inventory is insufficient to identify every package and notice in the exact accepted images.

Use the verified Base and Touch ZIPs identified by the official main CI release receipts to obtain their precise package and notice inventories without mounting or changing the images:

```fish
set inputs /absolute/path/to/verified-downloads
mkdir -p "$out/image-inventories"; or exit 1
for variant in base touch
    for report in packages.txt inventory-audit.json signed-sources.tsv engineering-packages.sha256
        unzip -p "$inputs/$variant.zip" "$report" > "$out/image-inventories/$variant-$report"; or exit 1
    end
end
```

Reconcile those inventories against the existing [license evidence](license-review/README.md). For the exact third-party package versions actually present, preserve corresponding sources and build recipes where required, include the required notices, and resolve outstanding redistribution terms. Keep publication pending where matching source, notices or distribution permission are unconfirmed. Verify the approved OpiArch mark's redistribution and trademark record against the shipped asset as called for in the branding documentation. Access to the old inventories or to a current upstream mirror alone does not close these items.

## References

[GPL project FAQ](https://www.gnu.org/licenses/gpl-faq.html) · [OpiArch license review](license-review/README.md) · [Archived U-Boot build and notices](https://github.com/JstexKU/OpiArch/actions/runs/48080143563/artifacts/16177464299)
