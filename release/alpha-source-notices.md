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

Offer this source archive alongside the OpiArch binaries. Keep the matching source and notices available for the distribution period. The text of the pinned Rockchip license is included in the U-Boot package. Also attach the copy from `notices/` to the image distribution. The owner resolved the Rockchip distribution question for the agreed delivery; retain the agreed exact license and notice. Do not reopen that decision absent a change in the shipped material or terms. The source archive preserves the upstream notices and records the build inputs. Distribution terms of those inputs are unchanged.

## Remaining third-party image inputs

This set covers the six OpiArch packages. The current OPI-025 staged candidates no longer include the Arch Linux ARM fallback kernel or FDK AAC; they retain distribution packages and firmware outside the OpiArch package set. The earlier license review recorded priority signed package identities and notices, but the reviewed archives yielded zero exact recipe matches in CI 48124207291. That historical inventory is insufficient to identify every package and notice in the exact accepted images.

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

## OPI-025 current source delivery inputs

CI 49347358480 integrated the four verified priority candidates into the temporary Touch root. Ghostscript PDF conversion/parsing, IJS/LibRaw dynamic loading, Fontconfig, signed transaction and exact boot hashes passed. Base has 224 packages and Touch 672; the four candidates are Touch-only. The accepted source-kit workflow collects six source archives for ten rebuilt third-party packages (Wget, the five PipeWire split packages, Ghostscript, IJS, gsfonts and LibRaw). It verifies the recipe in each archive against the actual binary BUILDINFO and retains exact source and binary digests. The final register incorporates the successful four-package delta. Libxml2 2.15.4-1 remains in the staged inventory; its 2.15.4-1.1 candidate is not a release input. The five November CVEs 137072/137073/137074/137075/137082 remain listed as unresolved by Debian on 2026-12-14. See https://security-tracker.debian.org/tracker/source-package/libxml2 . No claim of a fully fixed replacement.

The staged Base and Touch license archives include identical WHENCE and firmware notice files (176 regular files under linux-firmware-* license directories). Preserve both exact notice archives; retaining notices does not itself settle every firmware redistribution term or corresponding-source duty. For remaining source-labelled packages, collect actual versioned sourceballs from Arch's published source archive in six bounded groups, deduplicated by pkgbase and version. Archive candidates are not necessarily the precise ARM source tree; compare actual patches, configuration and build inputs before declaring corresponding-source coverage. Do not require historical PKGBUILD hash equality as a standalone legal condition where completeness is otherwise established. Each group records unavailable, oversized, or mismatching inputs; no remote recipe is executed. OpiArch's separate pinned source kit remains required. No image or package publication is approved by this collection.

## Русский — текущие материалы для распространения

CI 49347358480 подтвердил интеграцию Ghostscript, IJS, gsfonts и LibRaw в Touch. Base содержит 224 пакета, Touch — 672. Новый CI сохраняет шесть архивов исходников для десяти пересобранных сторонних пакетов, проверяет рецепт по BUILDINFO реального бинарника и фиксирует SHA256 исходников и бинарников. Инвентарь обновляется по подтверждённой транзакции. Резервное ядро и FDK AAC исключены. Libxml2 остаётся 2.15.4-1; кандидат не допускается к публикации, пока не решён вопрос оставшихся CVE. Вопрос Rockchip закрыт владельцем; сохраняем согласованные уведомления.

В фактических архивах уведомлений Base и Touch совпадают WHENCE и 176 файлов уведомлений firmware. Это доказательство наличия уведомлений, а не разрешение на распространение всех компонентов. Для остальных компонентов с исходными обязательствами выполняется получение архивов по точным версиям и pkgbase в шести параллельных группах с ограничением объёма. Архив Arch не считается автоматически соответствующим ARM-бинарнику. Учитываем патчи и конфигурации; совпадение хеша PKGBUILD не является самостоятельным лицензионным условием. Неполные результаты остаются открытыми. Ничего не пересобираем и не публикуем.

## CI 49349797010 — source kit accepted, two uploads to recover

The accepted source kit (artifact 16788604677, ZIP SHA256 8330b3b94c92dca4a3b6f957d8465ec99d37710d643a457c64e55503cc4c987e) and source plan (16788009902) were produced successfully. The six acquisition job logs contain 336 distinct planned source groups: 30 obtained as Arch sourceball candidates, 306 not indexed. Shards 0–3 uploaded 19 sourceballs successfully. Shards 4 and 5 obtained 7 and 4 respectively, with valid hashes, but GitHub rejected filenames containing an epoch colon (libasyncns and libshout). The follow-up recovers only these 11 archived sourceballs, pinned to the exact URLs, sizes, SHA256 and inspection results from the original job logs. The original filename, version and URL are retained; the artifact filename escapes the colon. The accepted source kit and successful shards remain unchanged. Source availability and ARM correspondence for the remaining groups are not established.

CI 49349797010: комплект принятых исходников сформирован. Из 336 групп загружены 30 архивов-кандидатов; 306 отсутствовали в индексе. Из них 19 успешно сохранены в группах 0–3, а выгрузка 11 архивов групп 4–5 не прошла из-за двоеточия в имени файла. Новый CI восстанавливает только эти 11 архивов с проверкой точных SHA256 из журналов. Остальное не повторяем. Соответствие ARM и окончательная лицензионная приёмка остаются открытыми.

## CI 49350406613 — alternative source acquisition

Both failed source uploads were recovered byte-for-byte. The six accepted shard archives now contain 30 sourceball candidates and 306 not-indexed source groups. The new workflow derives the outstanding plan from the original source plan and all six SHA256-pinned shard archives, checks their package identities and the 30 existing archives, and leaves those archives untouched. It attempts only the 306 missing groups. Twelve native ARM64 shards fetch exact Arch packaging tags from GitLab (including epoch-aware tag spellings), record the commit and complete recipe tree, validate the package base, version and split-package identities, and acquire original source inputs with makepkg --allsource. Metadata and makepkg run in per-recipe disposable unprivileged containers without repository credentials or a checkout, using a signature-verified Arch Linux ARM tool environment. Declared source integrity and signature checks remain enabled. Archives are bounded by time and size; unavailable tags, mismatches, missing keys, failed downloads and resource limits remain explicit unresolved states. No binary package is rebuilt or installed by this acquisition process. Obtaining an exact-version Arch recipe/source archive does not prove correspondence to an installed ARM binary, or establish redistribution clearance. Retain the original accepted source kit and all 30 sourceball candidates. Libxml2 security review is unchanged.

CI 49350406613: восстановлены оба невыгруженных набора. Итого сохранены 30 архивов-кандидатов, 306 групп отсутствуют в индексе. Новый CI проверяет реестр по шести принятым артефактам и обрабатывает только эти 306 групп в 12 параллельных заданиях. Получает точные версионные теги Arch GitLab, сохраняет коммит и дерево рецепта, проверяет pkgbase, версию и split-пакеты, получает upstream-исходники через makepkg --allsource в отдельных непривилегированных контейнерах без токенов репозитория. Проверки исходных контрольных сумм и подписей не отключаются. Недоступные теги, расхождения, ошибки и ограничения ресурсов фиксируются отдельно. Сборка бинарников, публикация и повторная интеграция не выполняются. Соответствие конкретным ARM-бинарникам и окончательная лицензионная приёмка остаются открытыми.

## CI 49352561100 — source acquisition container UID conflict

The missing-source plan passed and is retained as artifact 16790558294 (SHA256 79eb6aa005c4ed7f98d0f7e1d790ae5de164843d6afa070c11e964f922fa847a). All twelve acquisition jobs stopped in common tool preparation, before any source group was processed. The signed Arch Linux ARM root filesystem already has UID 1000; unconditional useradd --uid 1000 failed. Reuse the existing non-root UID if present, otherwise create the worker. The numeric UID/GID, read-only root, disposable HOME, dropped capabilities and lack of repository credentials remain unchanged. The next workflow reuses the accepted plan directly and performs a small network-disabled source-only fixture through the real worker before fetching any remote recipes. No accepted binary or archive is rebuilt, and no legal clearance is inferred.

CI 49352561100: план из 306 групп успешно сохранён. Все 12 заданий остановились до получения исходников из-за занятого UID 1000 в ARM rootfs. Исправлено создание пользователя; сохраняется непривилегированная изоляция. Используется уже принятый план, добавлена короткая проверка реального механизма makepkg --allsource на локальном примере без сети. Повторная сборка пакетов не выполняется.
