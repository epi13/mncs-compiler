fn digest<W: Nat>(bytes: [byte; W]) -> (result: [byte; up_to 64])
    capability store_chunk
    effect sha256_digest authorized_by store_chunk
{
    let encoded: [byte; up_to 36] = frame<W>(bytes);
    return sha256_digest(encoded);
}

fn verify_frame<F: Nat>(bytes: [byte; F], expected: [byte; 32]) -> (result: bool)
    capability store_chunk
    effect sha256_digest authorized_by store_chunk
{
    if bytes.len != 8 && bytes.len != 12 && bytes.len != 20 && bytes.len != 36 {
        return false;
    }
    if bytes[0] != 67 || bytes[1] != 1 || bytes[2] != 0 || (bytes[3] as u64) != bytes.len - 4 {
        return false;
    }
    let encoded: [byte; up_to 36] = bytes[0..bytes.len];
    let fresh: [byte; up_to 64] = sha256_digest(encoded);
    return digest_matches(expected, fresh);
}
