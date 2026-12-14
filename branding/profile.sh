# OpiArch login banner. Run once in a local interactive login shell.
case $- in *i*) ;; *) return 0 ;; esac
[ -z "${SSH_CONNECTION:-}${SSH_TTY:-}${SSH_CLIENT:-}" ] || return 0
[ "$(id -u)" -ne 0 ] || return 0
[ -t 0 ] && [ -t 1 ] || return 0
[ ! -e "${XDG_CONFIG_HOME:-$HOME/.config}/opiarch/quiet-login" ] || return 0
[ -f /var/lib/opiarch/setup-complete ] || return 0
[ -z "${OPIARCH_BANNER_SHOWN:-}" ] || return 0
export OPIARCH_BANNER_SHOWN=1
/usr/bin/opiarch-fastfetch
