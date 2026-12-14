# OPI-026 — candidate source preservation / сохранение исходников

**Not a publication or corresponding-source clearance.** The OpiArch repository is public; this block intentionally does not create a release, tag, or upload public assets. Original Actions artifacts have finite retention. Preserve their verified contents on an owner-controlled disk before they expire.

## Backup

The read-only workflow creates a small backup manifest from the accepted catalogue and the latest reconciliation report. It includes 335 original third-party source candidates, six distinct source archives for ten previously verified rebuilt packages, the Newt replacement source archive, staged notice/inventory files and provenance evidence. Newt is not yet installed in either image. The manifest identifies every member by exact artifact ID, run, commit, ZIP SHA256, member SHA256 and size. It does not duplicate the already published OpiArch-specific source releases or declare the historical inventory final. Keep those release pins separately.

After CI passes, download its small opi-026-candidate-backup-plan artifact, unzip it, verify the manifest SHA256SUMS, and run from the checkout of the same commit:

    gh auth status
    python3 release/license-review/prepare-source-backup.py backup /path/to/backup-plan/backup-manifest.json /path/to/owner-disk/opiarch-source-backup

The command fetches each required artifact at most once per invocation, verifies original ZIP identity, extracts only listed files, refuses corrupt existing files, resumes verified files and writes a checksum manifest. Allow enough local space for the total asset_bytes and the largest temporary ZIP. Use a local filesystem supporting hard links. Verify the completed backup with:

    cd /path/to/owner-disk/opiarch-source-backup
    sha256sum -c SHA256SUMS

Keep the backup private. Public GitHub Releases require a separate approval, source correspondence/notice disposition, final inventory, owner signatures and publication gate. No draft upload occurs here.

## Source correspondence: upstream question

The ARM history reconciliation recovered no additional exact recipes: 189 package identities have override history, 153 do not, 47 lack available historical binary evidence, two recipe hashes match. Do not repeat the same search, or rebuild 342 packages merely because recipe SHA256 differs. Obtain the build-preparation recipe transformation and corresponding source inputs from the upstream distributor. Do not send the following draft automatically.

> Hello Arch Linux ARM maintainers,
>
> We are preparing an Arch Linux ARM-based redistribution for Orange Pi 3B and want to provide the corresponding source materials for the exact binary package versions included. We have retained version-matched Arch source archives and verified signed ARM .BUILDINFO records, but most PKGBUILD hashes differ even where no public ARM override history exists. Could you point us to the historical source/recipe archive or the build-system preparation mechanism, including ARM patches and scripts used for these builds? In particular, is the Source Files endpoint available through another official URL? We can provide the exact package versions and signed BUILDINFO hashes from our review on request.
>
> Thank you for your help.

## Русский

Сбор исходных материалов завершён, но соответствие историческим ARM-бинарникам и лицензионные обязательства остаются открытыми. Вместо повторения поиска готовим локальную резервную копию на накопителе владельца. CI проверяет доступность всех закреплённых артефактов и формирует манифест; сами 13+ ГиБ повторно в CI не копируются. Команда выше скачивает и проверяет архивы на машине владельца, сохраняет файлы без перезаписи отличающихся данных и поддерживает повторный запуск. Не публиковать резервную копию автоматически.

Обращение к разработчикам Arch Linux ARM приведено выше как черновик: нужен официальный источник исторических рецептов, патчей и механизма подготовки сборок. Оно не отправляется автоматически. Состояние 189/153/47/2 не является подтверждением соответствия исходников и не означает необходимость пересобрать 342 пакета. Для Libxml2 пять ранее известных CVE остаются открытыми; повторная сборка того же патча не решает проблему. Интеграция Newt и финальные образы остаются отдельными этапами.

## Accepted backup plan — CI 49380141389

Artifact 16803342616 (ZIP SHA256 583a7dac5ce6e32c180c0a426a1dbbbe3b29b65a8db0323139f3b45c6e7e466b) contains the checked manifest for 342 source archives, notice/inventory files and evidence, across 38 pinned artifacts. Total asset bytes: 14,873,748,073. Source extraction, resume, corruption rejection and path rejection passed. This verifies the backup mechanism and artifact availability, not that a local backup has actually been made. Preserve on an owner-controlled filesystem before expiration. No source release was published.

CI 49380141389: манифест принят, 342 архива исходников, 38 закреплённых артефактов, суммарный размер файлов 14 873 748 073 байт. Резервная копия на диске владельца пока не подтверждена. Публикация не выполнялась.
