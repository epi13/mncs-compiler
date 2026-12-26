#!/usr/bin/env bash
# Provision only the legacy Cargo inputs. Never switch an existing checkout.
set -euo pipefail
cd "$(dirname "$0")/../.."
rev=f06513c35583ab74258b360ca4a903d9b487f14f
dest=mncs-language-stage0
if [[ ! -e $dest && ! -L $dest ]]; then
    if git -C mncs-language cat-file -e "$rev^{commit}" 2>/dev/null; then
        git -C mncs-language worktree add --detach "../$dest" "$rev"
    else
        git clone --no-checkout https://github.com/epi13/mncs-language.git "$dest"
        git -C "$dest" checkout --detach "$rev"
    fi
fi
head=$(git -C "$dest" rev-parse HEAD)
changes=$(git -C "$dest" status --porcelain --untracked-files=all)
if [[ ! -f $dest/crates/mncs-compiler/Cargo.toml || $head != "$rev" || -n $changes ]]; then
    echo "Expected clean $dest at $rev. Existing files left in place." >&2
    exit 1
fi
echo "$PWD/$dest"
