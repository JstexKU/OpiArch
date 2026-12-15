# OpiArch wallpapers · Обои OpiArch

The collection extends the five existing SVG assets. Desktop and Phosh defaults remain the existing SVGs. GNOME lists the new images automatically. Control Center shows the bundled thumbnails and applies the full-size image through the existing appearance backend.

Коллекция дополняет пять существующих SVG. Предустановки рабочего стола и Phosh сохраняются. GNOME показывает новые обои в системной галерее. Control Center выводит миниатюры и применяет полноразмерный файл через существующий механизм оформления.

- System collection · Системный набор: `/usr/share/backgrounds/opiarch/collection/`
- Device export · Экспорт для устройства: 2560×1440 WebP, 480×270 WebP previews
- Optional exports · Дополнительно: 3840×2160 and 7680×4320 WebP. The 8K files are upscaled from the generated originals · 8K получен масштабированием исходных изображений.
- Touch · Для Touch: landscape exports; the manifest lists centre-crop recommendations, and the original portrait default is available · Альбомные файлы с рекомендациями для кадрирования по центру. Прежний портретный вариант доступен.

Render with `bash branding/wallpapers/render-collection.sh ORIGINALS EXPORTS`. The original PNG basenames match the catalogue IDs. The renderer preserves the vector geometry from `branding/logo.svg`. Each scene defines its own corner, two fill colours and opacity in the catalogue.
