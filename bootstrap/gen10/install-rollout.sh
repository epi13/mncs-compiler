#!/bin/sh
# Install the controller-side watcher. Host access is configured separately.
set -eu
umask 077
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
cd "$here"
config=$HOME/.config/mncs-gen10
data=$HOME/.local/share/mncs-gen10
units=$HOME/.config/systemd/user
"$HOME/.local/share/mncs-fabric/venv/bin/python" -I -c 'from mncs_fabric import FabricClient'
mkdir -p "$config/hooks" "$data/releases" "$units"
for file in proof_gate.mncs proof_gate.json static_proofs.mncs rollout.py swap-unix.sh swap-windows.ps1; do
    install -m600 "$file" "$data/$file"
done
install -m600 gen10-rollout.service gen10-rollout.path "$units/"
systemctl --user daemon-reload
systemctl --user enable --now gen10-rollout.path
