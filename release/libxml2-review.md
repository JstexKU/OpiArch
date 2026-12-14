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
