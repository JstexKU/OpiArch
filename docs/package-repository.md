# Signed OpiArch package generations

**English** · [Русский](package-repository.ru.md)

The Update Manager uses a single managed `[opiarch]` repository alongside the official Arch Linux ARM repositories. A channel points to an immutable generation on GitHub Releases. Testing contains engineering candidates. Stable requires a separate signed acceptance record covering physical, security/licensing, upgrade/recovery and owner approval.

This workflow prepares local generations. Production service begins once the owner publishes and verifies the first immutable release. The compact [Touch update](touch-update.md) remains available for initial setup, offline use and recovery.

## Prepare a generation on gigarch

Use Linux with Pacman, `repo-add`, `bsdtar`, GnuPG, Python and an authenticated GitHub CLI. Use the same full fingerprint chosen for the compact kit. Select the key locally and export its public half.

```bash
gpg --list-secret-keys --with-fingerprint
export OWNER_FPR='<full uppercase fingerprint>'
gpg --armor --export "$OWNER_FPR" > owner-public.asc
export GNUPGHOME="${GNUPGHOME:-$(gpgconf --list-dirs homedir)}"
```

Check the exact run, commit, artifact and archive digest in Actions. Download and import only the expected packages. The ZIP remains local.

```bash
export RUN='<successful run ID>' ARTIFACT='<exact artifact ID>'
export COMMIT='<40-character source SHA>' ZIP_SHA='<64-character artifact SHA256>'
gh api "repos/JstexKU/OpiArch/actions/artifacts/$ARTIFACT/zip" > touch-update.zip
printf '%s  %s\n' "$ZIP_SHA" touch-update.zip | sha256sum -c -
python3 release/import-artifact.py touch-update.zip "$ZIP_SHA" "$COMMIT" "$RUN" "$ARTIFACT" inputs \
  --package opiarch-management --package opiarch-control-center
```

The importer checks Actions metadata and reads each selected archive's `.PKGINFO`. Add additional exact artifacts through the same importer, then assemble their catalog rows and package archives in one inputs directory. One version per name is allowed. Set the engineering acceptance and changelog fields in the reviewed catalog. Check required companion packages, especially Management, Branding and kernel hooks. Official Arch dependencies are resolved later by Pacman in the full transaction. Historical Alpha input references remain in `release/history/alpha-inputs-opi008.json`.

```bash
stage() {
  bash release/stage-pacman-repo.sh --catalog --public-key owner-public.asc --fingerprint "$OWNER_FPR" "$@"
}
stage stage testing 1 testing-1 --inputs inputs --catalog inputs/catalog.json
stage verify testing-1
stage publication-plan testing-1
```

For generation 2 add `--previous testing-1` and supply only the changed entries and archives. Keep the prior directory and signed manifests. Archive the catalog, CI provenance, signed generation and stable approvals together.

Enable immutable releases in the repository settings before publishing. Use the tag from `publication-plan`, mark the testing release as a prerelease, and attach every file before publishing the draft. Assign the reviewed source commit explicitly to the tag. Publication requires an owner decision. Verify the released files from a new download using `stage verify-published testing-1`. The client uses tag listings only to find candidates and verifies the separately signed pointer and manifest at the selected tag. Keep all older tags immutable.

## Connect the current microSD

Install the current compact kit first if the system predates the repository operations. Preserve the staged Recovery and follow the existing offline instructions. Obtain the public repository key and its full fingerprint through the project's authenticated release instructions. Compare that fingerprint independently before trusting the key in Pacman. In the commands below, `owner-public.asc` is your local copy of the public key.

```bash
gpg --show-keys --with-fingerprint owner-public.asc
sudo install -Dm644 owner-public.asc /etc/opiarch/repository-owner.asc
printf '%s\n' '<verified uppercase fingerprint>' | sudo tee /etc/opiarch/repository-owner.fingerprint
sudo pacman-key --add owner-public.asc
sudo pacman-key --lsign-key '<verified uppercase fingerprint>'
opiarchctl updates repository-plan --channel testing
sudo opiarchctl updates repository-apply --channel testing --confirm '<plan_token>'
opiarchctl updates check
sudo opiarchctl updates apply --confirm '<plan_token from updates check>'
```

Use `--generation 1` on both repository commands to select an exact published generation. `--allow-older` must be supplied on both commands to review and confirm an older generation. A channel switch leaves installed package versions in place. Disable the managed configuration with the same plan/apply commands and `--channel disabled`. This preserves the highest accepted generation. Configuration backups are stored beside `/etc/pacman.conf`. The plan requires verified HTTPS metadata and databases. The apply step also checks trust in Pacman's system keyring.

In Control Center or `opiarch-config`, use Updates to review the channel, check packages and confirm the full system transaction. Optional daily or weekly checks are configured per user. They use isolated databases, store recent results locally and send a notification for a changed package set. For terminals use `opiarchctl updates notifications --value weekly` or `--value disabled`.

After an update error, inspect the transaction history and its Recovery point. Use the existing offline Recovery workflow to pair the saved Btrfs root with its verified boot files. Inspect the active root before making changes. Updating or switching the repository leaves existing Recovery roots in place. Pacman updates keep package signatures required. Physical bootloader writes retain their separate authorization.

## Approve stable

```bash
stage approval-template testing-1 1 > stable-1-approval.json
# After completing each acceptance gate, set its value to true in the file.
gpg --local-user "$OWNER_FPR" --detach-sign stable-1-approval.json
stage stage stable 1 stable-1 --previous testing-1 --approval stable-1-approval.json
stage publication-plan stable-1
```

The stable generation uses the same package and package-signature bytes as testing. The manifest and signed pointer identify the stable channel separately. Verify publication and confirm the channel switch as above.

For revocation, disable the managed repository, distribute the revocation and replacement fingerprint via an independent trusted channel, remove the old trust from Pacman and explicitly enroll the new key. Retain the high-water mark and publish under a higher generation. Keep private keys and revocation material on the owner workstation.

## Private AP6256

Keep `opiarch-firmware-ap6256-0.1.d1d1061dc4275766-1` in the owner's private store and verify it with `firmware/verify-ap6256-package.py`. Use the offline kit's signing and migration flow to adopt the same four confirmed files. The staging command accepts a separate `private` generation and checks the exact package digest. Provide a private catalog row with the package archive's dependencies, verified source commit and `type: firmware`, `private: true`, `reboot: true`. Serve that generation only from an access-controlled local source. Public publication planning refuses private generations and public staging refuses AP6256. Integrate the private package into an engineering image only under the existing local firmware conditions.
