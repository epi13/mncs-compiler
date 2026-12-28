#!/usr/bin/env bash
# Build a standalone Gen-10 installation archive from pinned repository trees.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
projects=$(cd "$here/../../.." && pwd)
language=${MNCS_BOOTSTRAP_ROOT:-$projects/mncs-language-stage0}
stdlib=${MNCS_STDLIB_ROOT:-$projects/mncs-stdlib}
tests=${MNCS_TEST_ROOT:-$projects/mncs-test}
target=${1:-$(rustc -vV | awk '/^host:/ {print $2}')}
output=${2:-"$PWD/gen10-$target.tgz"}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/src" "$tmp/pkg"/{bin,mncs-stdlib,mncs-test}
git -C "$language" archive f06513c35583ab74258b360ca4a903d9b487f14f Cargo.toml Cargo.lock crates library | tar -xf - -C "$tmp/src"
git -C "$stdlib" archive 90eaa0c5a94355ab7f3ecaf46c0f93c79d62e4b0 library | tar -xf - -C "$tmp/pkg/mncs-stdlib"
git -C "$tests" archive 312bb983067d60b160424fe5397e9a53b917dad5 native native-applications schemas mncs-test.toml | tar -xf - -C "$tmp/pkg/mncs-test"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$tmp/target}
[[ $CARGO_TARGET_DIR = /* ]] || { echo 'Use an absolute CARGO_TARGET_DIR' >&2; exit 2; }
(
    cd "$tmp/src"
    for patch in windows-publication linux-literal-process owned-admission paged-observation application-stdin static-proofs; do
        git apply "$here/$patch.patch"
    done
    export CARGO_PROFILE_DEV_OPT_LEVEL=${CARGO_PROFILE_DEV_OPT_LEVEL:-1}
    export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_DEV_INCREMENTAL=false CARGO_PROFILE_DEV_STRIP=debuginfo
    case "$target" in
        x86_64-unknown-linux-musl) export CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER=rust-lld ;;
        aarch64-unknown-linux-musl) export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_LINKER=rust-lld ;;
    esac
    cargo build --locked --target "$target" -p mncs-cli
)
cp "$CARGO_TARGET_DIR/$target/debug/mncs" "$tmp/pkg/bin/mncs-gen10"
cp "$here/check_static_proofs.py" "$here/static_proofs.mncs" "$here/install-unix.sh" "$here/probe.mncs" "$tmp/pkg/"
tar -czf "$output" -C "$tmp/pkg" bin mncs-stdlib mncs-test install-unix.sh probe.mncs check_static_proofs.py static_proofs.mncs
