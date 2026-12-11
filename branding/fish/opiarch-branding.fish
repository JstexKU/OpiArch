# OpiArch login banner. Run once in a local interactive login shell.
status is-interactive; and status is-login; or return 0
test -z "$SSH_CONNECTION$SSH_TTY$SSH_CLIENT"; or return 0
test (id -u) -ne 0; or return 0
isatty stdin; and isatty stdout; or return 0
test -f /var/lib/opiarch/setup-complete; or return 0
set -q OPIARCH_BANNER_SHOWN; and return 0
set -gx OPIARCH_BANNER_SHOWN 1
/usr/bin/opiarch-fastfetch
