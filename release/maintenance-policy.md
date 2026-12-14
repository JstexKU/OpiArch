# OpiArch maintenance policy / Политика сопровождения — 2026-12-14

## English

Finish the current working Alpha baseline, including accepted work, then concentrate releases on the board-specific patched Linux kernel. OpiArch is an Arch Linux ARM adaptation for Orange Pi 3B v2.1, not an independently maintained general-purpose distribution. Existing U-Boot, installer, first boot, Control Center and recovery infrastructure remain available. No scheduled maintenance or additional features are promised. Fix critical OpiArch-specific integration or safety regressions as needed. Obtain other software and updates from official Arch Linux ARM repositories. The accepted third-party replacements are part of the initial baseline, not a promise of future separate maintenance. Preserve normal signed Pacman updates; do not force downgrades.

Keep the original signed libxml2 2.15.4-1 in Alpha; retain our intermediate 2.15.4-1.1 candidate and its source, patch and test evidence in engineering artifacts only. The known unresolved vulnerabilities remain documented risks. Do not start another independent backport cycle. Record explicit owner risk acceptance before public publication.

OPI-026 backup plan passed CI 49380141389; actual local backup remains unconfirmed. OPI-027 Newt integration passed CI 49381072884 in Base and Touch. OPI-028 assembles full engineering release candidates; OPI-029 performs consolidated physical acceptance; OPI-030 publication requires source and notice obligations, physical acceptance, owner decision and signature. Existing immutable generations and closed production gates are unchanged. Historical Alpha-to-Stable milestones are not commitments.

## Русский

Довести текущую Alpha до рабочей отправной точки, включая принятые исправления. Затем выпускать прежде всего патченное ядро для Orange Pi 3B v2.1. OpiArch — адаптация Arch Linux ARM, а не отдельный универсальный дистрибутив. Существующие U-Boot, установщик, мастер первого запуска, Control Center и восстановление сохраняются. Обязательного графика обновлений и новых функций нет. Критические дефекты собственных компонентов исправляем по необходимости. Остальные пакеты и обновления получаем из официальных репозиториев Arch Linux ARM. Принятые сторонние сборки входят в первую Alpha, но не предполагают отдельного постоянного сопровождения. Сохраняем штатные подписанные обновления Pacman, без принудительных понижений версий.

Libxml2 оставляем оригинальным подписанным 2.15.4-1; промежуточную сборку 2.15.4-1.1, исходники, патч и тесты сохраняем в инженерных материалах. Известные риски документированы. Новый самостоятельный цикл исправлений не планируем. Перед публичной публикацией фиксируем принятие остаточного риска владельцем.

OPI-026: манифест резервного копирования принят, сама локальная копия пока не подтверждена. OPI-027: интеграция Newt в Base/Touch принята. OPI-028: сборка полных инженерных кандидатов. OPI-029: единая физическая приёмка. OPI-030: публикация после выполнения требований к соответствующим исходникам, уведомлениям, физической приёмке и решению/подписи владельца. Существующие поколения и закрытые производственные ограничения не изменяем. Историческая дорожная карта Alpha–Stable не является обязательством.
