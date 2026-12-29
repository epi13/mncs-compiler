// Carry row handles directly. Only the updated row needs a new backing
// array. Freeze the directory once when the complete index escapes.
record NB64Rows {
    a: [NominalTypeIdentityList; 8], b: [NominalTypeIdentityList; 8],
    c: [NominalTypeIdentityList; 8], d: [NominalTypeIdentityList; 8],
    e: [NominalTypeIdentityList; 8], f: [NominalTypeIdentityList; 8],
    g: [NominalTypeIdentityList; 8], h: [NominalTypeIdentityList; 8]
}
fn empty_nb64_rows() -> (result: NB64Rows) {
    let row: [NominalTypeIdentityList; 8] = [NominalTypeIdentityList.NINil; 8];
    return NB64Rows { a: row, b: row, c: row, d: row, e: row, f: row, g: row, h: row };
}
fn freeze_nb64(t: NB64Rows) -> (result: NB64) {
    return NB64 { buckets: [t.a, t.b, t.c, t.d, t.e, t.f, t.g, t.h] };
}
fn prepend_nb64_row(row: [NominalTypeIdentityList; 8], item: NominalTypeIdentity) -> (result: [NominalTypeIdentityList; 8]) {
    let slot: u64 = item.start % 8;
    let head: NominalTypeIdentityList = NominalTypeIdentityList.NICons { head: item, tail: row[slot] };
    return replace(row, slot, head);
}
fn prepend_nb64_rows(t: NB64Rows, item: NominalTypeIdentity) -> (result: NB64Rows) {
    return match (item.start % 64) / 8 {
        0 => NB64Rows { ..t, a: prepend_nb64_row(t.a, item) },
        1 => NB64Rows { ..t, b: prepend_nb64_row(t.b, item) },
        2 => NB64Rows { ..t, c: prepend_nb64_row(t.c, item) },
        3 => NB64Rows { ..t, d: prepend_nb64_row(t.d, item) },
        4 => NB64Rows { ..t, e: prepend_nb64_row(t.e, item) },
        5 => NB64Rows { ..t, f: prepend_nb64_row(t.f, item) },
        6 => NB64Rows { ..t, g: prepend_nb64_row(t.g, item) },
        _ => NB64Rows { ..t, h: prepend_nb64_row(t.h, item) }
    };
}
record NB64Build { rest: NominalTypeIdentityList, index: NB64Rows }
fn build_nb64(types: NominalTypeIdentityList) -> (result: NB64) {
    let rev: NominalTypeIdentityList = reverse_nominal_refs(types);
    iterate chunk up_to 64 carrying outer: NB64Build = NB64Build { rest: rev, index: empty_nb64_rows() } {
        iterate i up_to 1024 carrying st: NB64Build = outer {
            if nominal_type_identity_list_empty(st.rest) { return freeze_nb64(st.index); }
            next st = match st.rest {
                NINil => st,
                NICons { head: item, tail: t } => NB64Build { rest: t, index: prepend_nb64_rows(st.index, item) }
            };
        }
        next outer = st;
    }
    return freeze_nb64(outer.index);
}
