        // The high word's leading bit is the half-ulp at this boundary.
        // An exact tie rounds to signed zero. Never shift a u64 by 64.
        if shift_i == 64 {
            let above_half: bool = m.hi > 9223372036854775808 || (m.hi == 9223372036854775808 && m.lo != 0);
            let rounded: u64 = select(above_half, 1, 0);
            return FloatVal { bits: sign_bit | rounded, valid: true, finite: true };
        }
