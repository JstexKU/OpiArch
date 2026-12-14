# OpiArch 0.1.0-alpha.1 — additional Rockchip firmware notice

This notice accompanies the signed `uboot-opiarch 2026.01-3` package and its two Rockchip U-Boot images for Orange Pi 3B v2.1. It applies to the two unmodified firmware inputs below. Keep the existing Armbian rkbin notice in the package and the [original accompanying notice](notices/rkbin-LICENSE.TXT).

The copyright holder added the [official rkbin LICENSE](notices/rockchip-rkbin-OFFICIAL-LICENSE) on July 17, 2023 in [commit b4558da](https://github.com/rockchip-linux/rkbin/commit/b4558da0860ca48bf1a571dd33ccba580b9abe23). The same LICENSE is present at [official commit a8008bf](https://github.com/rockchip-linux/rkbin/tree/a8008bfe3c9296f6e44d5aa221e865e450ed921d) alongside both inputs. Its grant covers use, copying and distribution. The official text does not impose a standalone restriction. Existing copyright, patent and trademark notices must be preserved. This evidence uses the direct grant in the official Rockchip repository for the identical, unmodified files. It does not alter the earlier Armbian terms or extend the official grant to any other binaries.

| Official path under `bin/rk35/` | Git blob SHA | SHA256 |
| --- | --- | --- |
| `rk3566_ddr_1056MHz_v1.21.bin` | `0c5ae55592c64c04df4742e5815171a023c94d7e` | `8c9bf50c0d9220fecd13de06e0b69119c4e10efff83b061e3f09995995ffc8b6` |
| `rk3568_bl31_v1.44.elf` | `b1cc01b881582d9fde65aaee675cad10821661a8` | `65110f822fdbdd0163ce2dabc60591e7a8a0ffbc9471780e29eef0062f9ed7b6` |

Both official downloads were checked against the Git tree blob hashes. Their SHA256 values match `firmware-inputs.sha256` in the accepted bootloader input. The original build used the same blob IDs from [armbian/rkbin 98f1065](https://github.com/armbian/rkbin/tree/98f106532c684c1741c10d027566bfd3662a4698). The signed package SHA256 is `1ca832dd160991870fcf4ba1e3a7a9443cd8e8894a147b606b336780b1327e56`. The supplemental official LICENSE SHA256 is `1f2e25ae65f3af774e6f141f84253d6a05d489fb0b88b311220d70471c023c9c`. The previous notice SHA256 is `0b37e1522c36cf4579c45dfb138798c3cb5665fcf6302b95377179fbed38e35c`.

For publication, link this notice, both license texts and the corresponding OpiArch and U-Boot source archive from the public testing generation release page. Provide source access independently of the Base/Touch release and for as long as the packages are offered. The original signed indexes, package files and manifest can remain byte-for-byte unchanged. No separate vendor firmware binaries are distributed by this notice.
