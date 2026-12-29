#!/usr/bin/env bash
# Fedora x86-64. A reviewed relocatable seed is still required.
set -euo pipefail
umask 077
if (( $# != 2 )); then
    echo 'usage: link_source_object.sh FILES_OBJECT NEW_EXECUTABLE' >&2
    exit 2
fi
pin=b86cac410c304e8ce9995066793cc5bb85613b244ddb6f4846f924846ac61b77
work=$(mktemp -d -- "$(dirname -- "$2")/.mncs-link.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cp -- "$1" "$work/seed.o"
digest=$(sha256sum <"$work/seed.o")
[[ ${digest%% *} == 555de18b8e9e52127889d279886c0104005fe46db6350bc7cc273ff38137c7ed ||
   ${digest%% *} == 98746aff144fa86b860ed8e46baa933c0ce1596bb3ac2431c1f1dc16619f6090 ||
   ${digest%% *} == d8c8571944050dbba62c948c1eb5651a4e1356800710bdd457c12261be65d1c2 ||
   ${digest%% *} == ea89b598b17c3acdfb772417fb209b61c21b011acdd741b4ce7b76f2c92148e6 ||
   ${digest%% *} == 887ceff33667ce62c89bc12ec477060a4cdce3978b6f60bc4b10d31333f3be04 ||
   ${digest%% *} == 1e96dab3638cd92290040fcbfb35e989f3ea71213604a214bfa26517aee321ca ||
   ${digest%% *} == "$pin" ||
   ${digest%% *} == 8c0276512fcb0bcbbfad724fdd43139917cd089d633e4045101d99cb288d63e2 ||
   ${digest%% *} == c6bafbbf62da8e0d7d7f87a90edc79f1540e96550cd74b5957a0dc0a24ca6480 ||
   ${digest%% *} == 03d8dc37f4d63e346f45ca6814e9908c6a6ad29d7bb853525516316c2c5ca679 ||
   ${digest%% *} == e152feb47fb11220504607bf945a7498ffc4c378548f932487aa6849608a552f ||
   ${digest%% *} == e837378bd6164629a7df34ea23a60e861285330a5b1d8e5308500778a17780ce ||
   ${digest%% *} == ea742e6a9208470b90fa77f5c8cc6b45f7afa631d6eeaf1e57e7722dbfe687f0 ]] || { echo 'unrecognized compiler seed' >&2; exit 1; }
ld --hash-style=gnu --build-id --eh-frame-hdr -m elf_x86_64 \
    -dynamic-linker /lib64/ld-linux-x86-64.so.2 -o "$work/compiler" \
    /usr/lib64/crt1.o /usr/lib64/crti.o "$work/seed.o" \
    -L/usr/lib64 -lm -lc /usr/lib64/crtn.o
ln -T -- "$work/compiler" "$2"
