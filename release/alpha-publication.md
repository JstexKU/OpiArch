# OpiArch 0.1.0-alpha.1 — локальная подпись и публикация

Используйте успешный запуск **OpiArch official Alpha** из `main`. Официальная сборка хранит одни и те же байты Management, Control Center и Branding для образов и testing. Компактный комплект содержит те же Management и Control Center. `release-inputs.json` в release kit фиксирует фактический коммит, номер запуска, ID и SHA256 архивов. Полные исходные материалы OpiArch, точные уведомления из обоих образов и ограничения стороннего распространения описаны [отдельно](alpha-source-notices.md).

Команды Fish выполняются из рабочего дерева именно того коммита, который собрал выпуск. Используйте свежие каталоги и существующий ключ владельца.

```fish
set -l repo JstexKU/OpiArch
set -g fp A30BF37012B0B7661B338760BE1435946A58BC9B
set -gx GNUPGHOME (gpgconf --list-dirs homedir)
set -g commit (git rev-parse HEAD)
set -g run (gh run list --repo "$repo" --workflow official-alpha.yml --branch main --commit "$commit" --status success --limit 1 --json databaseId --jq '.[0].databaseId')
string match -rq '^[0-9]+$' -- "$run"; or exit 1
set -g out (mktemp -d "$HOME/opiarch-alpha.XXXXXX")
mkdir "$out/zips" "$out/assets"; or exit 1
gpg --list-secret-keys --fingerprint "$fp"; or exit 1
gpg --armor --export "$fp" > "$out/assets/owner-public.asc"; or exit 1
gh run download "$run" --repo "$repo" --name opiarch-alpha-release-kit-"$commit" --dir "$out/receipts"; or exit 1
set -g receipt "$out/receipts/release-inputs.json"
jq -e --arg sha "$commit" --arg run "$run" '.accepted_candidate == {commit:$sha,run:($run|tonumber)} and .target_branch == "main"' "$receipt"; or exit 1
for asset in base touch testing compact sources
    set -l id (jq -er --arg asset "$asset" 'if $asset == "base" or $asset == "touch" then .images[] | select(.variant == $asset) else .[({testing:"testing",compact:"compact_update",sources:"source_materials"}[$asset])] end | .artifact_id' "$receipt")
    string match -rq '^[0-9]+$' -- "$id"; or exit 1
    gh api "repos/$repo/actions/artifacts/$id/zip" > "$out/zips/$asset.zip"; or exit 1
end
pushd "$out/zips"; or exit 1
sha256sum -c "$out/receipts/ARTIFACT-SHA256SUMS"; or exit 1
popd
for variant in base touch
    python3 release/image-release.py --receipts "$receipt" stage "$variant" "$out/zips/$variant.zip" "$out/$variant" "$GNUPGHOME" "$fp" --mode release --owner-stage; or exit 1
    python3 release/image-release.py --receipts "$receipt" verify "$variant" "$out/$variant" "$out/assets/owner-public.asc" "$fp" --mode release; or exit 1
    cp "$out/$variant"/opiarch-* "$out/assets/"; or exit 1
    cp "$out/$variant/image-manifest.json" "$out/assets/$variant-image-manifest.json"; or exit 1
    cp "$out/$variant/image-manifest.json.sig" "$out/assets/$variant-image-manifest.json.sig"; or exit 1
end
unzip -q "$out/zips/testing.zip" -d "$out/testing"; or exit 1
pushd "$out/testing"; or exit 1
sha256sum -c SHA256SUMS; or exit 1
popd
bash release/stage-pacman-repo.sh --catalog --public-key "$out/assets/owner-public.asc" --fingerprint "$fp" stage testing 1 "$out/testing-1" --inputs "$out/testing" --catalog "$out/receipts/catalog.json"; or exit 1
python3 release/generations.py --public-key "$out/assets/owner-public.asc" --fingerprint "$fp" verify "$out/testing-1"; or exit 1
unzip -q "$out/zips/compact.zip" -d "$out/compact"; or exit 1
bash scripts/sign-touch-update.sh "$out/compact" "$fp"; or exit 1
pushd "$out/compact"; or exit 1
for file in build.json SHA256SUMS
    gpg --local-user "$fp" --detach-sign "$file"; or exit 1
end
zip -qr "$out/assets/opiarch-touch-update-0.1.0-alpha.1.zip" .; or exit 1
popd
unzip -q "$out/zips/sources.zip" -d "$out/assets"; or exit 1
cp RELEASE_NOTES.md RELEASE_NOTES.ru.md docs/{installation,installation.ru,touch-update,touch-update.ru}.md release/alpha-source-notices.md "$out/assets/"; or exit 1
cp "$receipt" "$out/assets/release-inputs.json"; or exit 1
pushd "$out/assets"; or exit 1
for file in opiarch-alpha.1-opiarch-sources.tar.zst opiarch-touch-update-0.1.0-alpha.1.zip release-inputs.json
    gpg --local-user "$fp" --detach-sign "$file"; or exit 1
end
sha256sum -- * > "$out/release-SHA256SUMS"; or exit 1
cp "$out/release-SHA256SUMS" SHA256SUMS; or exit 1
gpg --local-user "$fp" --detach-sign SHA256SUMS; or exit 1
popd
```

При превышении лимита GitHub отдельные части IMG.ZST сохраняются без изменения исходных байтов. Для проверки через `image-release.py` положите файлы варианта в отдельный каталог и верните паре манифеста имена `image-manifest.json` и `image-manifest.json.sig`.

## Публикация после отдельного разрешения

Сначала завершите проверку условий распространения. Приложите подтверждённые сторонние материалы и уведомления к раздаче до окончательного вычисления и подписи `SHA256SUMS`. Архив исходников OpiArch не заменяет материалы сторонних пакетов образов. Подпись пакетов и индексов проверяется до загрузки. Stable остаётся закрытым.

```fish
set -l repo JstexKU/OpiArch
set -l alpha_tag v0.1.0-alpha.1
set -l testing_tag opiarch-testing-000000001
python3 release/generations.py --public-key "$out/assets/owner-public.asc" --fingerprint "$fp" publication-plan "$out/testing-1"; or exit 1
for tag in "$alpha_tag" "$testing_tag"
    git tag -s -u "$fp" "$tag" "$commit" -m "$tag"; or exit 1
    git verify-tag "$tag"; or exit 1
    git push origin "refs/tags/$tag"; or exit 1
end
gh release create "$alpha_tag" "$out/assets"/* --repo "$repo" --verify-tag --draft --prerelease --title "OpiArch 0.1.0-alpha.1" --notes-file RELEASE_NOTES.md; or exit 1
gh release create "$testing_tag" "$out/testing-1"/* --repo "$repo" --verify-tag --draft --prerelease --title "OpiArch testing generation 1" --notes "Signed testing generation for OpiArch 0.1.0-alpha.1. Corresponding sources and notices: https://github.com/JstexKU/OpiArch/releases/tag/v0.1.0-alpha.1"; or exit 1
```

После сверки перечня и контрольных сумм загруженных файлов опубликуйте сначала Alpha с исходниками, затем testing. Проверьте скачанный набор через `generations.py --public-key "$out/assets/owner-public.asc" --fingerprint "$fp" verify-published "$out/testing-1"` и сохраните `SigLevel = Required TrustedOnly` в клиентской конфигурации.
