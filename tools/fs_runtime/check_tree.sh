#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
d=$(mktemp -d)
trap 'rm -rf -- "$d"' EXIT
clang -std=c11 -Wall -Wextra -Werror -pthread tree.c -o "$d/tree"
mkdir -m 700 "$d/view" "$d/view/.tree-view" "$d/root" "$d/root/sub"
exec 9<"$d/view"
flock -x 9
cd "$d/root"
echo first >sub/a
echo second >b
../tree . 8
cmp sub/a ../view/+sub:a
cmp b ../view/+b
reject() {
    if ../tree . 2; then exit 1; fi
    cmp ../view/+sub:a sub/a
}
ln -s / x; reject; rm x
mkfifo x; reject; rm x
ln b x; reject; rm x
touch 'sub:a'; reject; rm 'sub:a'
touch 123456789012345678901234567890123; reject; rm 123456789012345678901234567890123
truncate -s 4097 x; reject; rm x
touch f{1..63}; reject; rm f{1..63}
rm b
../tree . 1
test ! -e ../view/+b
echo 'unsafe entries, overflow, unchanged prior view and refresh passed'
touch f{1..63}
touch ../view/.idx-test-{1..957}
../tree . 8
test -e ../view/+f63
touch ../view/.idx-test-958
reject
test -e ../view/+f63
echo '64 documents plus metadata admitted, publication space preserved'
