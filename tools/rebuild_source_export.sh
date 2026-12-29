#!/usr/bin/env bash
# Fedora x86-64 bootstrap from the reviewed generated C export.
set -euo pipefail
umask 077
if (( $# != 2 )); then
    echo 'usage: rebuild_source_export.sh FULL_C_GZ NEW_EXECUTABLE' >&2
    exit 2
fi
tools=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
gzip -dc -- "$1" | head -c 32819726 >"$work/full.c"
digest=$(sha256sum <"$work/full.c")
flags=()
case ${digest%% *} in
    aa2092310ec601ae8e42c2cb92cdc4353e21350611b09858fae6a64f266c9c1e|d9fad1d271d87ee0813f78dfb1bdff2998634571932ad977d2ef82ee4904d1da|99aa02c761d3f446c515d85e27197aa147eb0997774244210b754036e330f2f0)
        flags=(-DMNCS_PROFILE_DISPATCH -DMNCS_BINARY64) ;;
    960f66b54bd7598b418f2e03409d9c12a3ba74d48616ef0d8cfeb740236a40d9|d0b5433d143cb75afff9fd5d6cd5915fdf838e33f609026ea86d84fabdd9f5f9|aeb2d730e50381ae7bcd0429ad8fb580a13a60ff474be28f27ab6421a2f1ea49)
        flags=(-DMNCS_PROFILE_DISPATCH) ;;
    *)
[[ ${digest%% *} == 37d3364e631a056d5bf1c04651056badfd6d5b14a0da6fdfd054850fc41e590c ||
   ${digest%% *} == 5f5aa90c498d8ce4536d1edc343bec3335e54210a2bde0b3134de5da16f88448 ||
   ${digest%% *} == 0bb7a2d7e7c60c8e558c9231623f551ebc27f007c0ff2551d4c64efd51811acb ||
   ${digest%% *} == 9d02c0e757dacd4bb528a0f42f78bedc0f2635f37e811dbbda78e084b03cf446 ||
   ${digest%% *} == 728f4b0f547b731e87c47777057db9e9a7f29d45607a9b04fbaa59c2cd52a81c ||
   ${digest%% *} == 28b68f753f166a0224517d6d55a7d029d0d664396058953c81fb642bad410670 ||
   ${digest%% *} == 5083718bfb76f0a06fc729eadda4ef4148c225bef45348293e247510a9fdb5ed ||
   ${digest%% *} == e69930c3526568550672e18c4e1f45bd831cf43e9eb6512f33c669cea0ecd7e1 ]] ||
    { echo 'unrecognized source export' >&2; exit 1; } ;;
esac
clang -std=c11 -O1 "${flags[@]}" -I"$work" -c "$tools/source_files.c" -o "$work/files.o"
bash "$tools/link_source_object.sh" "$work/files.o" "$2"
