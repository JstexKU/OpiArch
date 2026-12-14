# OpiArch Alpha — package receipts for testing generation 1

Package hashes describe the exact Pacman archives. ZIP digests are shown separately below. The accepted image and compact update receipts are in [alpha-inputs.json](alpha-inputs.json).

| Pacman archive | Source artifact | Package SHA256 |
| --- | ---: | --- |
| `linux-opiarch-7.3.8-2-aarch64.pkg.tar.zst` | `16565402531` | `c707d61007ca07d2fa5b51254175555445faec05d0f687c949464d221558957d` |
| `opiarch-kernel-hooks-1-1-any.pkg.tar.zst` | `16176655793` | `7e0e606737a4390f6109829760f7ca40695f127f5abc07a229f6b4abbb55c2f9` |
| `uboot-opiarch-2026.01-3-aarch64.pkg.tar.zst` | `16565402531` | `1ca832dd160991870fcf4ba1e3a7a9443cd8e8894a147b606b336780b1327e56` |
| `opiarch-branding-0.1.0-8-any.pkg.tar.zst` | [Local Branding build receipt](alpha-branding-build.json) | `1bbf43a8d0bd941d5fd2632d301d244d21b6f1a4bf1c68b16892e2a38bef9e95` |
| `opiarch-management-0.1.0-15-any.pkg.tar.zst` | `16707535713` | `d08d5fa4ea7892cf245e1b27afa7bacb376473e366da0a10987a61e22782e7c7` |
| `opiarch-control-center-0.1.0-13-any.pkg.tar.zst` | `16707535713` | `9f6ae4a868efa4a5a18ab1f5249608cd87bd3f1d683f9e078120aada71268cbb` |

| Source artifact | Successful CI | Source/validation commit for import | ZIP SHA256 |
| --- | ---: | --- | --- |
| [Boot packages 16565402531](https://github.com/JstexKU/OpiArch/actions/runs/48866236597/artifacts/16565402531) | 48866236597 | `943810efd78913ffac2d63075e31c9f3d7fa1868` | `fc7cc415e41a54e78f6907eac3d9e579b780e90c867f47abd41a5f687d6703a7` |
| [Hooks 16176655793](https://github.com/JstexKU/OpiArch/actions/runs/48078796647/artifacts/16176655793) | 48078796647 | `8e12e6ce23c6403c990ba1cab82f9ab6114080ec` | `d2501d4c42c50d37c4306a963e1c563c5f65b538aadcf4b342e1589013956c60` |
| [Compact update 16707535713](https://github.com/JstexKU/OpiArch/actions/runs/49188639011/artifacts/16707535713) | 49188639011 | `cf7b8550cf5117be43762298e68b05bf4b403cab` | `10b9406a8293aea3ef752e1c3df9bec3f2e97cb0f13a5963082f315e2c14b3b5` |

The kernel was built at `56cd3d7786c5356ae1e47af9f667f7299444bff5` and validated in [artifact 16481127999](https://github.com/JstexKU/OpiArch/actions/runs/48701645457/artifacts/16481127999). The combined inputs carry its unchanged package SHA256. The U-Boot package uses pinned U-Boot build artifact `16177464299`. The previous `65c49a3` archive contains a different byte sequence at the same U-Boot package version. Use the `943810e` inputs inherited by the accepted images. The hooks archive was consumed by the base-rootfs workflow and retained through the image refresh.

Testing contains a local Branding `0.1.0-8` package built from the accepted `cf7b855…` Branding tree with the sole recipe change `pkgrel=7 → 8`. All 43 installed files and modes match the unmodified recipe's staged payload. The [build receipt](alpha-branding-build.json) records the package SHA256, recipe SHA256, tools and file inventory. Base and Touch retain their original Branding `0.1.0-7`.

For the other five packages, the Fish commands use the ZIPs above as `boot-packages.zip`, `hooks.zip` and `compact.zip`:

```fish
python3 release/import-artifact.py "$inputs/boot-packages.zip" fc7cc415e41a54e78f6907eac3d9e579b780e90c867f47abd41a5f687d6703a7 943810efd78913ffac2d63075e31c9f3d7fa1868 48866236597 16565402531 "$out/import-boot" --package linux-opiarch --package uboot-opiarch; or exit 1
python3 release/import-artifact.py "$inputs/hooks.zip" d2501d4c42c50d37c4306a963e1c563c5f65b538aadcf4b342e1589013956c60 8e12e6ce23c6403c990ba1cab82f9ab6114080ec 48078796647 16176655793 "$out/import-hooks" --package opiarch-kernel-hooks; or exit 1
python3 release/import-artifact.py "$inputs/compact.zip" 10b9406a8293aea3ef752e1c3df9bec3f2e97cb0f13a5963082f315e2c14b3b5 cf7b8550cf5117be43762298e68b05bf4b403cab 49188639011 16707535713 "$out/import-update" --package opiarch-management --package opiarch-control-center; or exit 1
```

[Owner staging and publication procedure](alpha-publication.md)
