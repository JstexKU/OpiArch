# OpiArch login banner. Run once in a local interactive login shell.
status is-interactive; and status is-login; or return
test -z "$SSH_CONNECTION$SSH_TTY$SSH_CLIENT"; or return
test (id -u) -ne 0; or return
isatty stdin; and isatty stdout; or return
test -f /var/lib/opiarch/setup-complete; or return
set -q OPIARCH_BANNER_SHOWN; and return
set -gx OPIARCH_BANNER_SHOWN 1
/usr/bin/opiarch-fastfetch
