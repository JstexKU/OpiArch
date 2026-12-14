# OPI-025 — libxml2, 2026-12-14

The historical ARM64 inventory contains libxml2 2.15.4-1, MIT, providing libxml2.so=16-64. Debian's tracker still lists CVE-2026-137072, 137073, 137074, 137075 and 137082 as unresolved. Review 137067, 137068 and 137069 as well. No exact ARM package backport or ABI-compatible replacement has been demonstrated.

Sources: https://archlinuxarm.org/packages/aarch64/libxml2 and https://security-tracker.debian.org/tracker/source-package/libxml2 .

The focused evidence job reuses the verified license-review artifact 16196646573, checks its digest and saved package signature record, and searches the Arch packaging history for the exact BUILDINFO recipe hash. It records upstream tags and CVE records without executing retrieved code. A recipe hash match does not itself establish corresponding source or security closure. The next package candidate must preserve SONAME libxml2.so.16, package provide libxml2.so=16-64 and required Python bindings, with targeted regression evidence and upstream tests. No package or image is published here.

## Русский

В исходном ARM64-образе установлен libxml2 2.15.4-1 (MIT). Исправления указанных CVE в точном бинарном пакете не подтверждены. Целевой CI использует сохранённый артефакт предыдущего аудита, сверяет запись о подписи и SHA256 рецепта по истории Arch, сохраняет сведения upstream. Это подготовка доказательств, не подтверждение устранения уязвимостей. При замене сохранить ABI, Python bindings и зависимости, проверить регрессии и upstream-тесты. Публикация не разрешена.
