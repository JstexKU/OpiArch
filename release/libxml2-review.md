# OPI-025 — libxml2, 2026-12-14

The historical ARM64 inventory contains libxml2 2.15.4-1, MIT, providing libxml2.so=16-64. Debian's tracker still lists CVE-2026-137072, 137073, 137074, 137075 and 137082 as unresolved. Review 137067, 137068 and 137069 as well. No exact ARM package backport or ABI-compatible replacement has been demonstrated.

Sources: https://archlinuxarm.org/packages/aarch64/libxml2 and https://security-tracker.debian.org/tracker/source-package/libxml2 .

The focused evidence job reuses the verified license-review artifact 16196646573, checks its digest and saved package signature record, and searches the Arch packaging history for the exact BUILDINFO recipe hash. It records upstream tags and CVE records without executing retrieved code. A recipe hash match does not itself establish corresponding source or security closure. The next package candidate must preserve SONAME libxml2.so.16, package provide libxml2.so=16-64 and required Python bindings, with targeted regression evidence and upstream tests. No package or image is published here.

## Русский

В исходном ARM64-образе установлен libxml2 2.15.4-1 (MIT). Исправления указанных CVE в точном бинарном пакете не подтверждены. Целевой CI использует сохранённый артефакт предыдущего аудита, сверяет запись о подписи и SHA256 рецепта по истории Arch, сохраняет сведения upstream. Это подготовка доказательств, не подтверждение устранения уязвимостей. При замене сохранить ABI, Python bindings и зависимости, проверить регрессии и upstream-тесты. Публикация не разрешена.

## Evidence run 49319180191

The completed job verified the original signed-package metadata (2.15.4-1, aarch64, libxml2.so=16-64), obtained eight CVE records and exported artifact 16766714538 (ZIP SHA256 987b3171fe04495ba37be31669693f4e24b1a21c2395b5c4b55212ef949fc482). The log lists no recovered PKGBUILD or recipe-source archive. Debian links CVE-2026-137067/137068/137069 to upstream merge request 503; its actual patch and merge status were not independently verified. The remaining issues have no confirmed ABI-compatible fix here. Do not publish a rebuilt package as security-fixed based solely on this result.

The isolated Base/Touch staging CI proceeds independently using the already accepted Wget and PipeWire inputs, without exporting a new SD image. Its actual post-transaction inventories and license notices are evidence for source review, not clearance. libxml2 remains unchanged and open.

## Результат CI 49319180191

Получены восемь записей CVE, подтверждён ABI исходного пакета. В журнале нет найденного PKGBUILD и архива рецепта. Debian связывает три CVE с MR 503, но содержимое и статус принятия патча не подтверждены. Не объявляем пакет исправленным. Независимая транзакция Base/Touch выполняется во временном корне без создания новых SD-образов. Инвентаризация и уведомления нужны для дальнейшей работы с исходниками; разрешения на публикацию нет.

## Source collection 49332693947

All five priority source archives were acquired (artifact 16779691366); none of the five versioned Arch recipes matches the original ARM BUILDINFO hash. These are source candidates, not historical corresponding-source closure. The libxml2 candidate recipe is commit 617df2c2a378d66177a95e9d763201bd5233f410, SHA256 3ec00c93e14e38db74e1ff21e173afb7214c5f7b6454b84bd57582b60f6aac2f. Upstream tag v2.15.4 is commit 96498992efa48d52b0e8b83058bd88dbdaf153c1; MR 503 head 856a4c9c400540cb03aab8edfd5881090a0e700c. The shallow fetch failed to establish a merge base. The new CI fetches full history and fails closed if the pinned identities, patch applicability, upstream tests, Python bindings or exact runtime dependency metadata/SONAME differ. A successful candidate is not a security-accepted replacement: patch scope and outstanding CVEs still require review. No image, installed system, repository generation or publication gate changes.

## Русский

CI 49332693947 получил пять архивов исходников, но ни один рецепт не совпал с хешем исходного ARM BUILDINFO. Новый CI проверяет полную историю libxml2, закреплённый HEAD MR 503, применимость патча, тесты upstream и ABI. Даже успешная сборка не подтверждает устранение всех CVE; кандидат не включается в образы и не публикуется.

## CI 49334496083: narrow the backport

The complete history was obtained but the aggregate merge-base diff included unrelated upstream changes and failed application to v2.15.4 before compilation. The archived commit log identifies MR 503 head 856a4c9c400540cb03aab8edfd5881090a0e700c as a single reader per-document cleanup commit referencing issue 1163. Use only its parent-to-head change; allow a clean Git cherry-pick to the pinned base, reject conflicts and changed file-set drift, and preserve both original and resulting patch for review. This is a candidate for CVE-2026-137067/137068/137069, not evidence of remediation of the other five CVEs. Existing ABI and upstream test gates remain unchanged.

CI 49334496083 остановился до компиляции: общий diff содержал посторонние изменения. Новый вариант переносит только один коммит MR 503; конфликты и изменения набора файлов блокируют сборку. Остальные пять CVE остаются открытыми.

## Candidate build accepted, CI 49337037279

Commit bfe879782a182c2fad0f43253d0453c6a973128b successfully built libxml2 2.15.4-1.1 for native ARM64. Meson reports 61/61 passed, zero failures; Python 3.14 bindings, SONAME libxml2.so.16, exact dependency metadata and all artifact checksums passed. Candidate artifact 16781728702, ZIP SHA256 8debf42c6563a7b2e9b0a75c7796443fc0f54227921e53e8ad73eea80cfda7c4. The original MR 503 and adapted patch and source archive are retained. This pin is for an intermediate review candidate only; it is deliberately not added to official image inputs. New CI verifies the accepted bytes and compares the original signed ELF export set if the historical archive is still available. This does not prove full ABI or vulnerability remediation.

On 2026-12-14, Debian still lists CVE-2026-137072/137073/137074/137075/137082 as vulnerable. No confirmed upstream fixes for these five were found during this review. References: https://security-tracker.debian.org/tracker/source-package/libxml2 and the individual CVE records. Other advisory applicability is not waived. Do not rebuild just to repeat the same patch or call this candidate fully fixed. Publication remains blocked pending disposition and the source/notice requirements.

## Русский

CI 49337037279: ARM64-кандидат 2.15.4-1.1 собран, 61 тест прошёл, SONAME, зависимости, Python bindings и контрольные суммы подтверждены. Артефакт 16781728702 закреплён для промежуточной проверки, а не для официальной сборки. Следующий CI сверяет готовые байты и экспортируемые символы с исходным подписанным ARM-пакетом, если архив доступен. Пять оставшихся CVE открыты; новая пересборка без новых исправлений не требуется. Публикация не разрешена.

## OPI-027 — integrate Newt independently of libxml2

The Debian tracker was rechecked on 2026-12-14: CVE-2026-137072/137073/137074/137075/137082 remain open (https://security-tracker.debian.org/tracker/source-package/libxml2). Do not claim the intermediate MR503-only candidate resolves them, do not rebuild it unchanged, and do not publish an official Alpha with an unapproved security disposition. The integration workflow instead reuses the accepted historical staging checkout and pinned package artifacts. It exercises libnewt 0.52.25-2.1 in isolated temporary Base and Touch roots with a disposable trusted-only integration signing key. Touch replays the four already verified replacements (ghostscript, ijs, gsfonts, libraw), comparing the resulting inventory against their accepted integration report plus exactly one Newt version change. Verify the same boot file hashes, dependency and file checks, whiptail, _snack and upstream notices. The original libxml2 stays at 2.15.4-1, and no new full SD images or production signatures are generated. Source correspondence remains an independent publication blocker.

14.12.2026: пять ранее известных CVE Libxml2 остаются открытыми по Debian. Не устанавливаем промежуточную сборку как исправление всех CVE. OPI-027 проверяет только новую замену Libnewt в изолированных временных корнях Base/Touch. Для Touch воспроизводятся четыре ранее принятые замены без новой компиляции; конечный состав сравнивается с принятым отчётом плюс одна замена Newt. Проверяем неизменность загрузочных файлов, зависимости, файлы, whiptail, _snack и уведомления. Libxml2 не изменяется. Публикация, запись на физические носители и сборка полных SD-образов не выполняются.
