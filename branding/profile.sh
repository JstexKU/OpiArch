# OpiArch greeting. Interactive login shells only.
case $- in *i*) ;; *) return 0 ;; esac
[ -t 0 ] && [ -t 1 ] || return 0
[ "${EUID:-$(id -u)}" -ne 0 ] || return 0
[ -z "${OPIARCH_BANNER_SHOWN:-}" ] || return 0
export OPIARCH_BANNER_SHOWN=1
/usr/bin/opiarch-motd --login || :
