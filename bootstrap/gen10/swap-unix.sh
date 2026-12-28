#!/bin/sh
# Use from an operator-controlled deployment hook after authenticating the host.
# No permission changes are made. Requires write access to the installation.
set -eu
umask 077
action=$1
digest=$2
cli=${3:-/usr/local/lib/mncs-gen10/bin/mncs-gen10}
case "$digest" in ''|*[!0-9a-f]*) exit 2;; esac
test "${#digest}" -eq 64
test -f "$cli" && test ! -L "$cli"
hash() {
    if command -v sha256sum >/dev/null; then
        sha256sum "$1" | cut -d' ' -f1
    else
        sha256 -q "$1"
    fi
}
previous="$cli.previous"
case "$action" in
activate)
    if [ "$(hash "$cli")" = "$digest" ]; then
        echo unchanged
        exit 0
    fi
    tmp=$(mktemp "$cli.incoming.XXXXXXXX")
    trap 'rm -f "$tmp" "$tmp.backup"' EXIT
    cat >"$tmp"
    test "$(hash "$tmp")" = "$digest"
    chmod 755 "$tmp"
    ln "$cli" "$tmp.backup"
    mv -f "$tmp.backup" "$previous"
    mv -f "$tmp" "$cli"
    echo activated
    ;;
rollback)
    test "$(hash "$cli")" = "$digest" && test -f "$previous" && test ! -L "$previous" || exit 1
    mv -f "$previous" "$cli"
    ;;
*) exit 2;;
esac
