# OpiArch login banner. Never emit output in SSH or noninteractive sessions.
case $- in *i*) ;; *) return ;; esac
[ -z "${SSH_CONNECTION:-}${SSH_TTY:-}${SSH_CLIENT:-}" ] || return
[ "$(id -u)" -ne 0 ] || return
[ -t 0 ] && [ -t 1 ] || return
[ -r /var/lib/opiarch-desktop/status.json ] || return
[ -z "${OPIARCH_BANNER_SHOWN:-}" ] || return
export OPIARCH_BANNER_SHOWN=1
/usr/bin/opiarch-fastfetch
