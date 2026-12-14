# OPI-023 — проверка готовности к публикации

> Исторический этап. [Актуальные решения по testing, Base и Touch](final-publication-decision.md) учитывают официальный rkbin и статическое чтение ARM64-файлов.

Кандидат `5118c496971f502f8b980fc108834b0ec5dea9c9`. [CI 49195947381](https://github.com/JstexKU/OpiArch/actions/runs/49195947381) — PASS. Совпадение SHA256 шести архивов на gigarch и подписи владельца приняты по сообщению владельца. Подписанные байты не менялись.

| Объект | Вердикт | Основание |
| --- | --- | --- |
| Alpha Base | **NO-GO** | Не закрыта выдача соответствующих исходников для точного стороннего состава, включая резервное ядро Arch Linux ARM. Требуется подтвердить применимость условия Rockchip к свободной загрузке образа. Для wget и libxml2 нет подтверждения исправлений в точной сборке ARM64. |
| Alpha Touch | **NO-GO** | Те же вопросы, плюс условия Fraunhofer FDK AAC и покрытие сторонних компонентов Touch. |
| Testing generation 1 | **NO-GO** | Подписанный набор включает `uboot-opiarch 2026.01-3` с Rockchip DDR/BL31. Право на выбранную публичную схему выдачи пакета не подтверждено. Шесть собственных пакетов обеспечены архивом исходников OpiArch. Сторонние зависимости из отдельных зеркал Arch Linux ARM в этот набор не входят. |

## Материалы для скачивания

- [Release kit 16710890964](https://github.com/JstexKU/OpiArch/actions/runs/49195947381/artifacts/16710890964) содержит инвентаризации, advisory screening и `image-evidence/official-image-receipt-{base,touch}/installed-license-notices.tar.gz`. SHA256 исходных файлов указан в [evidence.json](evidence.json).
- [Base notices, CI artifact 16710890964](https://github.com/JstexKU/OpiArch/actions/runs/49195947381/artifacts/16710890964) — файл `image-evidence/official-image-receipt-base/installed-license-notices.tar.gz`, 409 обычных файлов уведомлений и 5 ссылок.
- [Touch notices, CI artifact 16710890964](https://github.com/JstexKU/OpiArch/actions/runs/49195947381/artifacts/16710890964) — файл `image-evidence/official-image-receipt-touch/installed-license-notices.tar.gz`, 664 обычных файла уведомлений и 5 ссылок.
- [Исходники шести пакетов OpiArch 16710631322](https://github.com/JstexKU/OpiArch/actions/runs/49195947381/artifacts/16710631322).
- [Реестр Base](base-package-notices.tsv), [реестр Touch](touch-package-notices.tsv), [источники и условия распространения](sources-and-licenses.md), [применимость бюллетеней](arm64-advisories.md).

Реестры привязаны к 225 пакетам Base и 674 пакетам Touch. Число уведомлений у пакета считается по его каталогу `usr/share/licenses/<package>/`. Ноль может означать использование общеизвестной лицензии из общего каталога, другой путь или пробел в уведомлениях. Поле с прежним хешем рецепта относится к ARM64-архиву той же версии из предыдущей проверки. Оно не подтверждает побайтовое соответствие установленному пакету.

Этот комплект фиксирует доказательства и открытые решения. Он не меняет подписи или состав кандидата и не является разрешением на публикацию.
