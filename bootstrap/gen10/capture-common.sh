# Shared by the Gen-10 capture scripts. Native Windows programs need a
# drive path even inside a compound argument such as fs_root=PATH.
set -euo pipefail
here=$(dirname "$0")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
if [[ ${OSTYPE:-} == msys* ]]; then
    work=$(cygpath -m "$work")
fi
