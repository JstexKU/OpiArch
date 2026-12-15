# OPI-032-FINAL-FIX3

[Установка и приёмка SPI владельцем](spi-alpha.ru.md). Загрузка NVMe без microSD принята с Armbian U-Boot 2026.01. Обновление необязательно.

## Справочно · частная сборка Base и Touch вне FIX3

Чистая копия коммита запуска, одноразовый нативный AArch64-хост вне CI,
loop, sudo, gh с доступом к артефактам. Выполнять обычным пользователем
из корня проекта. Входы лежат в $HOME/opi-inputs, выходной каталог должен
отсутствовать. Каталог ap6256 содержит четыре файла из firmware/confirmed.sha256.
Можно передать вместо каталога уже проверенный пакет владельца.
Запрещено публиковать частные образы. Проверка доступности ZIP выполняется
при сборке. Если артефакт истёк, не заменяйте его произвольной сборкой.

```bash
OPIARCH_LOCAL_FINAL=true bash scripts/build-engineering-refresh-local.sh both \
  "$HOME/opi-inputs/opiarch-base-16619632469.zip" "$HOME/opi-032-final" \
  "$HOME/opi-inputs/ap6256" "$HOME/opi-inputs/opiarch-touch-16620061295.zip"
(cd "$HOME/opi-032-final" && sha256sum -c SHA256SUMS)
```

ZIP по installer/engineering-refresh-inputs.json и release/alpha-final-candidate-pins.json.
Последние две строки относятся к проверочным материалам замены пакетов.

```text
Base 16619632469 74364d4faea39fe56195972bcddd8760cacf51cec52a59eadfa34440178f71cd
Touch 16620061295 66c371b01de3f1adcf5d860f4f4352f17c1a35b65129bce39bdc9c24cee21a67
stage-inputs 16776056793 e42896f2724854469cacb9729938b6ff272369218256ddc1fd4a0299b9b9a7ff
review 16789095310 c0549af57588ea331e0fd4237e315776da992ecc6fa22d01d7b83971dc3241ea
libraw 16786365078 c534dbfff0b4abd3882fec914bb341060e9b7358ddc46351ee2fd95b883f70c0
ghostscript 16785112136 91789fbe7adf570097317d2bea78a5422d22c0dc19a68ea138a7bfade3eb5946
ijs 16785021481 1ea2ce76ac3e0a1159a4a7eefaf7c7ce973ebd625d4d5a97402d994f44c54069
gsfonts 16784737111 5fc7d542e65e98eab052dc45facd2c49a0bbf1285ab7ee6db745d033792104ef
newt 16799208047 07854fd09bd010ef64fcefa0ab3984afbe06321a163df98dd202beae6f9f5afb
touch 16804177128 a6d07d9bce8935d6279d669eeb026d98276ccd29352281b29ed83fe6bf083f89
base 16802239357 3f5773ef1f8d24872a2a427950b84855ba318670a85ce49c08e09732c4f99541
```
