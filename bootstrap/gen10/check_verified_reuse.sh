#!/usr/bin/env bash
# Run from the patched Language export. A renamed filter must not pass vacuously.
set -euo pipefail
check_suite() {
    local package=$1 filter=$2 output required
    shift 2
    output=$(cargo test --locked -p "$package" --lib "$filter") || {
        printf '%s\n' "$output" >&2
        return 1
    }
    printf '%s\n' "$output"
    for required in "$@"; do
        grep -Fx "test $filter$required ... ok" <<<"$output" >/dev/null || {
            echo "Missing passing test $filter$required" >&2
            return 1
        }
    done
}
check_suite mncs-codegen c11::native_ssa::tests:: \
    native_ssa_c11_executes_checked_and_wrapping_integer_arithmetic \
    native_ssa_c11_refuses_arithmetic_outside_the_envelope \
    native_ssa_c11_refuses_unbound_or_malformed_facts \
    native_ssa_c11_executes_imported_call_and_block_parameter_join
check_suite mncs-model verification_facts::tests:: \
    changed_body_and_profile_cannot_reuse_a_successful_fact \
    changed_callee_interface_rechecks_callers_and_returns_current_diagnostics \
    changed_callee_implementation_rechecks_direct_callers_only \
    effect_and_capability_dependencies_recheck_only_their_callers \
    declaration_fact_witness_and_profile_are_required_for_reuse
