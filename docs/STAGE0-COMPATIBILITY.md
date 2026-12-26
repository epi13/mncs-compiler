# Compiler compatibility and bootstrap

Use [the native build](GENERATION-10.md) for compiler development. The default
`tools/bootstrap.sh` builds its Gen 9 parent. Neither needs a Rust compiler
in the language checkout.

| Consumer | Input | Replacement still needed |
|---|---|---|
| Historical Stage-0 probe | `tools/bootstrap.sh --stage0-reference` and `mncs-language.lock.json` at 6a3f690 | Preserve this identity for existing receipts |
| VM differential tests and Rust build | `tools/bootstrap_vm_oracle.sh` at f06513c | Remove the four path dependencies after native artifact and execution comparisons pass |
| Language projections | Explicit inventory CLI from the VM oracle | Native language-inventory and declaration-inventory with compatible schemas |
| Legacy Forge, embed and family tooling | Frozen workspace, including providers and tests | Migrate receipt, inventory, semantic impact and execution contracts individually |

The [execution bundle](../compatibility/execution-bundle/) is a development
fixture. It does not establish native execution parity. The
[reference archive](https://github.com/epi13/mncs-reference-studies/tree/main/experimental/stage0)
preserves both snapshots and the full historical test instructions.

## Building the legacy tools when needed

From this checkout with Git, Bash and the Rust toolchain installed, run

```bash
tools/bootstrap_vm_oracle.sh
cd ../mncs-language-stage0
cargo build --locked --release -p mncs-cli -p mncs-embed
export MNCS_LANGUAGE_BINARY="$PWD/target/release/mncs"
export MNCS_BIN="$MNCS_LANGUAGE_BINARY"
cd ../mncs-language
python3 scripts/test_generate_language_capabilities.py
```

Keep mncs-stdlib alongside the checkouts. The helper reuses local Git history
when available and otherwise clones the upstream repository. It refuses to
replace an existing checkout. Old tools that hardcode the language target
directory require migration before use. Never relabel a reference receipt
as native compiler evidence.

Run `tools/check_vm_oracle.sh` to exercise the frozen module-import pressure
suite. This only tests the reference compiler at f06513c. For VM verification,
run `cargo test --locked --lib` in the sibling mncs-vm checkout after setup.
