# Manjaro ARM AP6256 package — candidate review

Candidate: ap6256-firmware-2020.02-10-aarch64.pkg.tar.zst (444427 bytes, mirror timestamp 2022-05-15). The package and detached signature are listed by multiple Manjaro mirrors; upstream project: https://gitlab.manjaro.org/manjaro-arm/packages/community/ap6256-firmware .

The targeted review downloads identical archives and signatures from two mirrors, records SHA256, tests the mathematical signature against the separately downloaded Manjaro ARM keyring in a temporary GnuPG home, records full key fingerprints, trust/revocation files and signature diagnostics. The keyring is not independently authenticated; no automatic trust enrollment or production approval. A cryptographic verification result is not a license grant.

Read .PKGINFO/.BUILDINFO, file paths, modes, links, license paths, install scripts as text and SHA256 of payloads without installing anything. Compare exact candidates to the existing AP6256 provenance manifest. No firmware or keyring archive is uploaded to GitHub artifacts. Package inspection and actual hardware compatibility are distinct. If package contents conflict with existing firmware files, do not force overwrite; do not enable Manjaro repositories or import foreign keys globally.

The older mirrored recipe (https://github.com/paralin/ap6256-firmware/blob/7074a2e21dd804e229eab1c031bc00246e9173e0/PKGBUILD) declares unknown license, and its payload may differ from 2020.02-10. Do not infer the final package's license from this recipe. The exact package evidence is pending targeted CI. Even a signed package may not grant OpiArch redistribution rights.

Accepted Base/Touch CI 48163040902 unchanged. No kernel compilation, image rebuild, install or public package distribution. Next review signature trust, package metadata and exact file matches; if acceptable, test on a spare SD after owner approval and verify actual Wi-Fi association/BT pairing. No public image inclusion before applicable rights are confirmed.

## Русский

Проверяем готовый пакет Manjaro ARM 2020.02-10 вместо создания собственного.
CI скачивает архивы с двух зеркал, проверяет совпадение, отдельно собирает
сведения о подписи и ключах в изолированном хранилище. Подлинность корня
доверия ещё не установлена. Пакеты не устанавливаются, код из них не
исполняется. Метаданные и хеши сравниваются с ранее найденными прошивками.
Не включаем репозитории Manjaro в OpiArch и не отключаем подписи.
Право распространения и совместимость на плате остаются отдельными проверками.
