# Alpha license and source preparation

This is a work-in-progress compliance kit, not legal clearance. The input manifest binds the two accepted audit reports (CI 48120209207). Their inventories contain 611 distinct package identities; all source, notice and redistribution approval flags default to false. The collector produces the complete versioned license register and per-package CVE register, then looks up only the 18 priority signed ARM package archives, verifies the documented Arch Linux ARM build-system fingerprint and records .PKGINFO, .BUILDINFO and regular license notice files. It compares downloaded PKGBUILD content to pkgbuild_sha256sum in the signed archive. No package is installed or executed, no candidate image is downloaded or rebuilt. A missing exact archive/recipe is an explicit unresolved status, not a clean finding. Same version is not proof of byte-identical installed files; compare signed package payload and installed metadata separately. A matched PKGBUILD is only a starting point: acquire exact source archives, patches, build configuration and notices; verify hashes and patch ancestry; record obligations and provide durable corresponding-source access before distribution.

## Outstanding source decisions

- wget 1.25.0-6: verify CVE-2021-31879 and CVE-2026-58469/58470/58471/58472 against exact source. Upstream fix commits for the recent issues are 37a40fcb450153f69537c7cbc2a7a4fb0b6f7826, 43d3ba9336bc94937e6fae2365c6ffd30c34ffcf, c2640fe5171c59f87c58dc9fcb195b2d18b010ee, dd692d9cea5335b181d877ae917fe6e75587a812 respectively. ARM build date July 15 2026. Do not infer the patches are present.
- libxml2 2.15.4-1: ARM build date September 4 2026. New advisories explicitly include upstream 2.15.4 (e.g. CVE-2026-137072 and 137074). Verify actual source and downstream backports for all recent entries, including 137073/137075/137082; expand to other applicable CVEs. No exact ARM source closure.
- libtiff 4.7.2-2: ARM build date October 13 2026. Upstream 4.5.0 notes document fixes for 34526, 3570, 3627, 3597, 2056, 2057, 2058 (2022). Older 1354 and 1622 have fix evidence in 4.4.0/4.4.0rc1. Review remaining individual entries and the actual recipe/source. Other distributions' backports do not prove this package fixed.
- Perl: check installed CPAN/Encode versions. Complete the remaining groups in docs/alpha-security-review.md. Independently screen kernel, U-Boot, firmware and previously unmapped dependencies.

Sources:
- https://archlinuxarm.org/packages/aarch64/wget
- https://archlinuxarm.org/packages/aarch64/libxml2
- https://archlinuxarm.org/packages/aarch64/libtiff
- https://archlinuxarm.org/about/package-signing
- https://security-tracker.debian.org/tracker/source-package/wget
- https://security-tracker.debian.org/tracker/source-package/libxml2
- https://libtiff.gitlab.io/libtiff/releases/v4.5.0.html
- https://security-tracker.debian.org/tracker/CVE-2022-1622
- https://advisories.gitlab.com/conan/libtiff/CVE-2022-1354/

ARM package catalog confirms matching version and origin Arch Linux, but the Source Files pages and GitLab raw recipe/API endpoints were inaccessible to the review client. CI attempts exact hash matching; it is not evidence that these URLs will resolve. No vulnerability declared fixed solely from upstream version. If a fix is demonstrated absent, prepare a coherent signed security refresh, never a partial Arch upgrade.

## Distribution checklist (all open until evidence reviewed)

1. Original OpiArch GPL-3.0-only: exact source tree, LICENSE, build scripts, corresponding source availability; preserve upstream kernel GPL-2.0-only/per-file terms and patch attribution.
2. Kernel and U-Boot: exact build source artifacts/commits, config, patches, dependencies, Rockchip combined-image redistribution conditions. No standalone proprietary blobs where prohibited.
3. All 611 package identities: verify actual license texts and choices, obtain exact source/build inputs for each source obligation, retain required notices. Separate standard common license texts from custom notices.
4. Firmware: inventory actual included vendor files and WHENCE terms; do not treat linux-firmware meta-package CC0 as permission for vendor binaries.
5. Touch: FDK AAC copyright/source terms and separate patent question, Ghostscript/IJS/gsfonts AGPL and libraw choices; review integration and applicable jurisdiction. No patent clearance asserted.
6. Match source and notice bundles to exact release checksums; preserve durable access before signing or publishing. Do not redistribute collected third-party evidence beyond the rights granted by its licenses.

The workflow exports metadata and package notices for review, not a finished source distribution. It does not copy entire archives or publish releases. CI green means evidence generation, never public release authorization.

Outcome CI 48124207291: 611 package identities, 40 package/CVE rows, 18 signed archives verified, zero exact recipe matches. [Evidence](https://github.com/JstexKU/OpiArch/actions/runs/48124207291/artifacts/16196646573). Preserve the register; do not repeat broad recipe collection automatically. Owner chose lean Alpha qualification with private hardware tests in parallel; actual required source/notices and redistribution rights remain public-release conditions, not waived. Focus follow-up on demonstrated blockers.

## OPI-025 staged Alpha inputs (2026-12-14)

The successful isolated transaction CI 49329240759 (c6183f2ed1e1df7a863d3985e593b06790910754) provides 224 Base and 672 Touch package identities. The two archives are pinned by SHA256 in collect-alpha-sources.py. The union contains 672 identities. The broad source-obligation label screen flags 145 Base and 407 Touch packages; these are review candidates rather than a legal classification. The archived license directories and actual package identities replace the historical 611-package inventory for current review. linux-aarch64 and libfdk-aac are absent. Wget, PipeWire, and Management are already separately accepted source/binary inputs. No new image needs to be assembled to collect this evidence.

The new workflow acquires the actual source candidates for Ghostscript, IJS, gsfonts, LibRaw and libxml2 from versioned Arch packaging trees and available sourceballs. It compares recipe bytes against the prior signed ARM package BUILDINFO and records mismatches. Source archives from a differing recipe must not be represented as the exact corresponding source of the installed ARM binary. Native ARM64 makepkg --allsource is used in a disposable container without repository credentials, without building/installing the target packages or skipping signature checks. Any missing source or incomplete license review remains open. Review of all remaining source-obligation and custom-license candidates is still required. No approval or publication flags are changed.

Libxml2 evidence artifact 16766714538 was downloaded and verified: RECIPE_NOT_RESOLVED, upstream tags AVAILABLE. The upstream v2.15.4 commit is 96498992efa48d52b0e8b83058bd88dbdaf153c1. The independent upstream job acquires that source archive and attempts to obtain the MR 503 candidate diff and check applicability. It does not declare a security fix or install a replacement. All other applicable CVEs require disposition.

## Русский — OPI-025

Успешный CI 49329240759: Base 224 пакета, Touch 672 пакета. Итоговые списки и архивы лицензионных уведомлений закреплены по SHA256. Предварительный отбор по меткам лицензий: 145 и 407 пакетов соответственно; это не юридическая классификация. Резервное ядро и FDK AAC отсутствуют. Management, Wget и PipeWire повторно не собираются.

Новый CI получает архивы исходников и версии рецептов Ghostscript, IJS, gsfonts, LibRaw и libxml2. Сопоставление с подписанным ARM BUILDINFO обязательно; совпадение версии не заменяет совпадение исходников. Сборка бинарников не выполняется. Для libxml2 закреплён upstream v2.15.4 и запрошен кандидат исправления MR 503. Исправление и закрытие всех CVE ещё не доказаны. Все незакрытые обязательства сохраняются, публикация запрещена до отдельной приёмки.

## Candidate source rebuilds, 2026-12-14

CI 49340285446 compared the original signed ARM libxml2 package and accepted intermediate 2.15.4-1.1 candidate: identical sets of 1422 exported name/type symbols, unchanged SONAME. This is not exhaustive ABI or CVE verification. All five historical recipe recoveries remain UNRESOLVED. Do not repeat speculative historical hash searches. The new isolated workflow builds only Ghostscript 10.08.0-1.1, IJS 0.35-7.1, gsfonts 20200910-6.1 and LibRaw 0.22.3-1.1 from the archived sourceballs (artifact 16779691366 and recipe metadata 16776839250, pinned by SHA256). Sourceball and recipe hashes are independently pinned. Preserve original recipe, actual revised recipe, exact new sourceball and BUILDINFO, verify runtime metadata and expected architecture/ELF SONAME presence. For LibRaw use the cached Git source with tag 0.22.3 resolving to cf02d66eb5c19d4e46df7aee0582e47a4918509a, not a fresh floating tag. Build environment is disposable; no production signing or official image changes. There is no upstream check() in the four archived recipes; successful compilation and metadata checks are not runtime or security acceptance.

The archived IJS 0.35 README and library source headers state MIT terms, while the ARM and Arch package metadata label AGPL-3.0-or-later. Preserve the exact source copyright/permission notices and keep the existing metadata pending complete review; do not infer relicensing of documentation or the entire package. gsfonts upstream COPYING and PS/PDF font exception LICENSE, LibRaw COPYRIGHT and both license texts, and Ghostscript upstream AGPL and DroidSans fallback notices are preserved in the candidate payloads. This does not close other embedded component or firmware notice obligations. The rebuild approach only establishes a new source/binary pair, not a claim that the historical ARM package was reproduced. Further ABI and isolated Touch integration checks are required before replacement. The remainder of the package register remains open; the libxml2 candidate is not rebuilt or promoted here.

## Русский — сборка кандидатов из имеющихся исходников

CI 49340285446: совпали 1422 экспортируемых символа libxml2; точные исходные ARM-рецепты пяти компонентов не найдены. Вместо повторного поиска новый CI собирает только Ghostscript 10.08.0-1.1, IJS 0.35-7.1, gsfonts 20200910-6.1 и LibRaw 0.22.3-1.1 из закреплённых архивов. Для IJS обнаружено расхождение MIT-уведомлений в оригинальном исходном коде и метки AGPL в рецепте: сохраняем уведомления, не меняем метку без полноценной проверки. Для остальных сохраняем реальные исходные тексты лицензий. Проверяются зависимости, метаданные, архитектура и наличие ELF SONAME; полного набора тестов upstream эти рецепты не предоставляют. Успех CI не разрешает публикацию: ещё нужна проверка совместимости и интеграции новых пакетов и закрытие остальных лицензионных обязательств. Libxml2, ядро, U-Boot, Management, Wget и PipeWire не пересобираются. Физические накопители и официальные образы не изменяются.

## CI 49341534122 — existing binaries, no rebuild

Ghostscript, gsfonts and LibRaw passed all candidate build gates. IJS compiled and created both the binary and corresponding-source archive, preserved all six MIT notices and matched original package metadata; the final SONAME pattern was incorrect (libijs-0.35.so, not libijs.so.*). The new workflow pins and verifies all four existing artifacts, checks the archived recipe against BUILDINFO and rechecks IJS ELF SONAME and notices directly. It does not rebuild or promote any package. Runtime integration and full source/notice review remain open.

CI 49341534122: Ghostscript, gsfonts и LibRaw прошли сборку. IJS также собран и упакован, но проверка SONAME ожидала неверный шаблон. Исправлена проверка libijs-0.35.so; новый CI использует четыре уже полученных артефакта без пересборки. Приёмка интеграции и закрытие всех лицензионных обязательств пока не выполнены.

## CI 49344378355 and isolated integration

All four previously built priority package candidates passed archived binary/source and BUILDINFO recipe verification. Review artifact 16789095310, SHA256 c0549af57588ea331e0fd4237e315776da992ecc6fa22d01d7b83971dc3241ea. The new workflow restores the previously accepted Touch staging environment using the pinned c6183f2 checkout and exact stage-inputs artifact, not a new package build. Base's accepted inventory contains none of these four packages; no Base replay is needed. The temporary Touch root must match its previous accepted package inventory and boot manifest before the new transaction. Each candidate is signed with a disposable integration key after hash verification against the accepted review. Normal Pacman dependency and signature verification remain enabled. Only the four version upgrades are allowed; actual installed Ghostscript PDF conversion/parsing, IJS and LibRaw dynamic loading, and Fontconfig scanning are exercised without physical devices, GUI or network. The complete boot file hash list must remain unchanged. Libxml2 stays at 2.15.4-1 for this isolated exercise. No final SD image, physical write, production signing or publication. A successful integration will not settle the remaining source, security or redistribution obligations.

CI 49344378355: приняты все четыре пары бинарник/исходники. Новый CI восстанавливает точный ранее принятый временный корень Touch без пересборки пакетов; Base не содержит этих четырёх пакетов. Проверяются подписи временным ключом, зависимости, точный состав транзакции, Ghostscript PDF, загрузка IJS/LibRaw, Fontconfig и неизменность загрузочных файлов. Libxml2 остаётся исходной версии в этой проверке. Полные образы не создаются, публикация не разрешена.

## CI 49345739120 — artifact provenance lookup

The integration job stopped before downloading the first stage input: the single-artifact metadata predicate returned false. Independently downloaded artifact 16776056793 has the pinned ZIP SHA256 e42896f2724854469cacb9729938b6ff272369218256ddc1fd4a0299b9b9a7ff and its embedded package-build-commit is c6183f2ed1e1df7a863d3985e593b06790910754. The run artifact list reports the expected identity and expiration state. The precise reason for the single endpoint discrepancy was not logged. Switch to the run endpoint and its artifact list, retaining exact run/commit/ID/digest/expiry checks and the ZIP byte hash check. Log selected metadata and preserve provenance reports on failure. The accepted Base inventory independently confirms none of the four priority packages are present; Touch contains all four old versions. No package rebuild or gate bypass.

CI 49345739120 остановился на проверке метаданных первого артефакта. Сам ZIP скачан независимо, SHA256 и вложенный commit совпали. Причина расхождения одиночного API-ответа не зафиксирована. Проверка перенесена на сведения о запуске CI и список его артефактов, без ослабления проверок происхождения или SHA256. Повторная сборка не выполняется.

## CI 49346233689 — correct the truncated SHA256 pin

The diagnostic response established that the API was correct: the stage-inputs SHA256 literal in the workflow was 62 characters instead of 64, missing one `b9` pair near the end. Corrected the pin to e42896f2724854469cacb9729938b6ff272369218256ddc1fd4a0299b9b9a7ff. All eight artifact pins were compared directly with the corresponding run artifact lists, including run, commit, digest and expiration. Added strict ID, commit and SHA256 format validation. This corrects the earlier explanation of an apparent API discrepancy; no signature or provenance check is weakened.

CI 49346233689: причина установлена — в закреплённом SHA256 первого артефакта пропущены два символа `b9` (62 вместо 64). Исправлен хеш, сверены все восемь закреплённых артефактов, добавлена проверка формата. API работал корректно; предыдущая гипотеза о расхождении API не подтвердилась.
