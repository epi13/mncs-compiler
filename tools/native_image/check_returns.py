"""Qualify caller-owned result buffers and scalar helper results on AMD64."""
import argparse
import json
import os
from hashlib import sha256
from pathlib import Path
import random
import struct
import subprocess
import tempfile

from check import ROOT, seq
from check_values import MASK, start

# Specialization pins come from independent, concrete helper bodies
# compiled with 99653a9 before generic calls were serializable.
SPECIALIZED = ("distinct", "inverted", "shared", "swapped", "inferred")

SNAPSHOTS = ("capture_record", "capture_rows", "capture_full", "literal_gap", "literal_full", "gap", "projected", "crowded", "rounds", "alias", "held", "across", "branch", "literals", "repeated_view")

PINS = {
    "capture_record": ("0dc01424d33e5b204d4a90e2c615acc49c7cee4608542f22ac9505a460aa40b1",
                       "8f5d3cd1edf3bee63c07119c6627f2b16718dcd3a92066dc78fd1f485a80d4cb"),
    "capture_rows": ("43cb3c0b2e8f5f575ed9288d9ed954f28818def3cf3be1f6f6008c7ffc403525",
                       "b0eab47afb4fd2b0c4a6776f27915acfcaa3d261af18c66a948efd3e7828bb68"),
    "capture_full": ("dd28680f83d6aa95b6408aa5d16a41b0e97e05b816c00bb46e48c69e46bab7cb",
                       None),
    "literal_gap": ("35880900fdad5203e9db2255d24d24c8d5f125afcab606649d450aee508955f8",
                    "fb494a9b6783f6b820ee9a382a9ada8e462f3b9e4a664cbf12274c1b8ad747de"),
    "literal_full": ("3819d9f60ac77972d31b4ddd0f5897b834124c4b692331b4331eaa5cf43017d1",
                     None),
    "gap": ("14018977890011e49aaff045afc30898b4785fbb5519b5ee751a5ca10131bd65",
            "b42994bff359c25c05780538b49ff4d8e4aba3170a6b29f0b6b2d656eafba115"),
    "projected": ("362ae255baabf51b7cdbfe698fc0415008514ffc0b9c31b59d66ef3b7c62ff65",
                  "862f76b4a2fd0bfc311c1980a03a165532c970999a115f7fd3dd6c6ad8e64f26"),
    "crowded": ("d29a6598caf1efc7345f71a1d26a17d1e6e4d473610d0f25b1436e626fb4b2a5",
                None),
    "rounds": ("67156835b94e2737ca415d887830e7600cad501f3a8b150c77cc09e58276774f",
                "8423f75f44bf8f6ceb913c0c92676aca008e2d9d33bff5b5a1ae0af7b0d62866"),
    "alias": ("cd2c2740e80e274dc9dfe7440b42aa4c06b412ab79e410ee04c5320d79709bdb",
                "64a46105ef74094266cc63adf828c00501c1d98063ca22e71de4cec508bd8146"),
    "held": ("4c4ae74a2ac916df4e57a75e717f831715a7e3598e80667605c59cace9f5b6fd",
                None),
    "across": ("cc10e81c9b1ddf7dbfb7c404a68720118180a12fd6c0ff5a01d485d4433e821c",
                None),
    "branch": ("83620a335892663960e9b8f2fd3d00bd0d6d47519f226ca2b9c5b022ac7c2d40",
                "dfeb2095540506c2d252384caa52ebbdff89c7ebb4e6f6c1256e49c1992f0d4e"),
    "literals": ("61554bbfd193ed91b8c73c452dfafa920b98220957c33b508de99c29038bf57e",
                "dc53df005721fce8f1d855d6740574873affecac14eb4eab2fa07ae1ba288f1b"),
    "repeated_view": ("3dec013bdd649b50d7265c1cf076e32ee753e2a364b79ba386eac964b510ea1c",
                "e3971e82b1df55f85f156ba46a0f5fa5fea22c6f2831bb14b3870a75d7c0b603"),
    "chain": ("7dad2be5ffe898fff599e87f1b664184fbb3e4c2800bdb9c60131f09d3ff2729",
              "6767a8c8b7c45cc1a4da78ae88977e24a1e30d85ab154e0d1bfcb7244b143319"),
    "sparse_byte": ("7909e52958fa45f85aa7a08e883ad4ffbe06021ee399682917a026e0a6f54a1d",
                    "16e3cee7d260c276dc4b0be57e3fa927c63b2c15250c4b6507ad581bc09ca677"),
    "distinct": ("a6dfbebf7b1e16cf969177cf7372d9f5e1fd0824777e4a49fdc255880db1203d",
                "52cc5b0aa0d3a5e6ab0377c407fac2590e715c80b806de2f28727f6963a925b9"),
    "inverted": ("3e311c2eb3cfcde9e7d00885cbe4caa0aa4e6774073bdcb64218348722148679",
                "7a5559f76f76d01ded0c9cb88fe9afb8e6b506527e3097cd7b9fbab5aaa8a019"),
    "shared": ("09e71f8a715c5d9f777a38955bde66fdc49eaab317d5be94d192f13ef416905b",
                "c83da02b37d02074e893d3684cf1f9cbbbed7c66c20a9d85fc80913e7559d383"),
    "swapped": ("259ac209b37285da79e0b7cf708a16d1d095c7298dc77bb8af6827c4378d44fb",
                "87bb3aa4b98ff5bbd361b0c0929c56e964bc83c1c52f1ca33c0c362318ae6194"),
    "inferred": ("a6dfbebf7b1e16cf969177cf7372d9f5e1fd0824777e4a49fdc255880db1203d",
                "52cc5b0aa0d3a5e6ab0377c407fac2590e715c80b806de2f28727f6963a925b9"),
    "uneven_pages": ("2d4e11c975ac44c79c254f9a033b70439c4c47d2c582bbae4b9a999a658cfccb",
                     None),
    "source_byte": ("da71dfce6f71677e97c6d42c1f867dcfd4ba4ec53ce859f447d9bb5eb2a81082",
                    "2f02eb1900585316185cd6bdf9f04a3ee196977ddb07c13e61800852cf9ddc28"),
    "matrix": ("5eec15151e280b89a9770473e2aec117c18bda8e846184889641d6702c835838",
                "b13192c6e375b7691be1f1e1d1f0e7b2169e6c1c3116e147e458e9758088b385"),
    "paged": ("f8a0e4bcecb0f0688d1d3ca26eab8dc79eb21d1ceba4f25532fcec625b28a6c1",
                "f60dfbedabdcb51c1a7816de2308c341f686c23701520ebf25955af40e31e574"),
    "bundled": ("2c7c687947a6ca3f46b15568b9cc6e3de8e6d8fd7e7b6b8d241234d01e94b09c",
                "b010f91573c72a1984f9a9f285b3ee150c46857d3857fc5dc3e5af7fa5753c68"),
    "tiled": ("34caa15f72273e49e61bcbc2f3a67627312f942047f554da3dbfa9d7fdd1c231",
                "bfddbbec9d3dbeafde9f28def55b4ea13b8c4a0c9519033e67eaeb90f3ea9404"),
    "hollow": ("1d097794c3a1625a01a945d8377443db99b6220e9e52127d164dc1bce4b9238a",
                "36c0a97c9220829b6339e2d5aec290083031aafe76494b04751b1895be7aa11b"),
    "empty_batch": ("6b7688b338ab5113708d095e88124ddb851b2a5bc384e738108e5ceee34675c4",
                "982695395cce7b1c18d4fcd928c26f7c8dc1daa653949995b6d1ed06596c7f5c"),
    "ragged": ("256a64d4d401c5050d0fd9f62b518007b68e514c39641993462453c7a6325694",
                None),
    "access": ("8e3eb4573eaeb0dbf54f72340145cfd193300d12b0a3670b2449352a9a5271ef",
                "a82b237ed279e27b4bfd09f70689a6688988890e3d0197e66edcc9168bfd021b"),
    "actions": ("81b8aad1b64ee2419428cc1490d125c96956e9facf1211654e7a3b015a8e5be5",
                "94e0211be0e9eb33f688e81d2beb7a1a6b0feb829bdea8e3d22777b301c62009"),
    "different_rows": ("7a5fd65b0732a6148688d9d923a31df3b728347ffd67c8e88f0e73d9f98d6650",
                None),
    "row_fold": ("1fefe22ef4675d851a43f388b50735dc691fa07c9e395273e36a28bfbb549f63",
                "f8f984137a7b0d69fbfd7696217bf7e6695e92d21c68a1dc7b4cde4f23328c92"),
    "grid": ("af5f55ba727b0b3ecf2fdd4bc11bd27e9d66fc9f3826a5d40e1aa61bd8016d1f",
                "a291b7c4a5b40ab127e37c34432cf94e730790eebb3db21f4cb0aa1d99b54233"),
    "many": ("4939e7cbf07c529839b007ac6d96eb6f5dd1529fb350b13e54bc85b14654ab6f",
                "3ffa375a09808a4947312aae139ff519a7fd06248dc2416cf0a078da7158fffe"),
    "no_rows": ("cdac567a88abe4bfd244f5ab1c8861735e2e81a3b149221f6b7097451d767fcf",
                "fb8289b1662f381c2ae9f0f01d96fa858e81e05168007c32d3d5e019f2cc8d7c"),
    "ordered": ("7ce275bbc63438259994ed3279d7dc798449110edef36448844689f36b98772b",
                "b5d6f0382761bf6d9e0074f0cc2b2b7df0a9bd664bc9c0f5f0bbe5f7032f708a"),
    "page": ("838bb048e011425d6fd91cefced8240a0101d12f2862847c1489c7d42e8b4ae9",
                "211b269a9df2f4451f51a4b8285767c00e312da9c6ec531e6cd213d5aa21724b"),
    "plan": ("9611ca03fe67bbd0902cb8a009ec7fcc5c96a6e2a2ed9bcea7af70a8c97949c7",
                "5bb93f2f8ae1cf24071141a38439c6c7e11eb0da8c0a5a718414486fbc3f65ae"),
    "row_repeat": ("d51c8f6f2d9d568a8dac48df717f4aa398449ba458ace14d3a4fb6de42fe1e91",
                "3ee5b44cbe877397fba7302248ad12665967d44e755b70bcbfcb850417e2863a"),
    "too_many": ("2fd0571ceac9307643293a9eac8a0b9c682a1b03caa290a15bb90211d5d6118f",
                None),
    "run16": ("13e8b499e8dafe2a188b12bec8af9a30016a7ce0e1f2005e9c67c614e74e3c5a",
                "aaedd6a5d3160ec1cd3c4e3386ec3142b62d2916d6a764b2ca651f19bab51d06"),
    "run17": ("1ac8bcba6923adf88c37c48e53e60331e19f4ebfa2afb295d7bf76585014dd93",
                "931e61a48d7e99ea3c853c67112bd279d8d65badcfe4d83098502fd327ecc276"),
    "run255": ("576f0e24c3a59387d78240c564a843c0159b3bc90d14b4060d318bb3de067027",
                "1928072a19f54525f912360e5e2c65624aaf45c05d43c3b94eeb0074bd0d5ff4"),
    "run256": ("5a491ba6f8d8ae8b77f969296c85210123495dc00589d7c5a12ccc90252f4c82",
                "97bb2ca335bab1c68a251c1a7002ca6faa19a19d6d4cbc68b8da4d73c5b44dcd"),
    "run257": ("2552445d480a2965a360ddc673303e80fe930de68ef927e116a91eb8d94dda7a",
                "ffcb3bc33b42ba7344107186fe30b6af97f0faff70dd9f8da6c9ee7fda0c1fa9"),
    "run4095": ("2381826bbe67767a74fb3f5ce31faf66d52ef8824ff3d322834a25df6fe517ea",
                "1d587df24a4e274d268d510aa8cdaf9ffa2618069dbc03c8d85e22f5b2f295fc"),
    "boundary": ("4b2d681753bac7a59fefa8b5b0a95f6ffa7eee93feaf678617c3a1d590953985",
                "49343181abcf6a369eb143ee325c133d9c2b99a2f51c4bd15b08883e36b4d605"),
    "checked": ("d72d8178ab50d14481eef34b3a15b102c1e8c2328c36762055412507984a5923",
                "1bc25e347d944ad110ea9e0cb083f9050c9bdde5eca23fed31580aa187f19d44"),
    "empty": ("efb9167b0808415da97fdca152fe6538a35a4b21e69ee19b391a4a9928e9d9c8",
                "d2efb1d25519a8fe997ef1feb32e2710a0896894c84fc68d28bcd75c6ed61b73"),
    "incompatible": ("286b742d58e761db6025a145b5eea8e2e63da3c260ac93eca957ecd5f3407d00",
                None),
    "looped": ("3d5fe1a599f618ba4b46cb295edc369d834d49816d86835fefed486ae5082459",
                "c477dd1b7cf13596dee65ba83761f46b385e1fd8cf6c304134316cdb407b167d"),
    "nested_run": ("a322ee3c29ed437f90d312319afe8dfff730b9f7d2763fa73b4e7bdc652754d4",
                "0846c054c997aa647e7a421efae350bb95183f6bed6a203ee0e36f3bf7d7bf51"),
    "overflow": ("f5857f1feec71da1b0936c2e0bf5a8b12e1734128e6811bbd02c9300291e367a",
                None),
    "packet": ("542adfba4fab21ef494032cbb7034a7188d4fb9b53983c9c889d7c62ed00f0c4",
                "abbef4eada1ce7ac84f481281427f77e4e6ce7c9d1517f645fafd311831159fd"),
    "visit": ("e4f932fb7e58fe58c2c4a981e8852901ad772a3e49a47e851a71f6c4e7dc0a7e",
                "5aed18659e404cff7855e4a1dd6f9f426b5dec16a12e49723a1582fedb744df0"),
    "accounting": ("83b79d59031197e4d26892c015af656df628c6221c0ec700e1ee0a7975a3a833",
                   "905451ad4b55234371176174fa1f0f5225aae441d5668913bf5962599d2fab3b"),
    "address": ("7a482447891202947bbcca45026645a8634ef382d3f2440523fa1f6f808c8c5e",
                "034d58e71647049f7f205656374ca3bf8ceb08eaaf8d4d40c5f1e69095d43762"),
    "conflict": ("f8e03561175198daaa4a5f3ef3596760d66093a14a2f94f20cb9b6a973081ab5",
                None),
    "deep": ("5a7e7e68077a91a88767cfd68da449e29902b7a7f6b2d631229d705a195f8e32",
                "2da88878f64c650a8e52a586b71824181de3bc1cda28505cebac085577ae26b0"),
    "excess": ("36788eca8061d81642f5a4227ca9d87ff6d569149cfcb272b7ce4713bb2c34ed",
                None),
    "flags": ("cbe2772310db63d832fb81b3a9bda0fee071f1bb94ec6d661f1dc088559c7694",
                "aa199d7a6aadf4d130c5eb6d44710a1e01badd1317f7ddf04e7da77c50a311b2"),
    "folded": ("8796d2a01054ded8b1f6b232a0fd72e21c24a910612eacb4e22a80b0a71a9a39",
                "2847d855a1e5dab5f5c3a4d28ef9894b2ed745eb82475301fa8b0cf5631f917b"),
    "full": ("5fb855789aca569e2cb7125c70344348b54e5832730417605f9242b16999dbd8",
                "dde87ec2f6d9d75e4071bbf2315decf716bf0da442bb977554eccb529b263643"),
    "lookup": ("fbf1fd878f98afddbb2b1c9348c3bd760b87c8d9aa2fa19290a8d204f6bea655",
                "37dca5253cf397569a641c51e713fa2175d82fd414ff790f4a062a20811a3fc7"),
    "pairs": ("607b5edfcf38b5b4c45a833a6b00ba7ad451654698c7d563d72ab93c6b958cd8",
                "aacb1b4b47158d6b0d6ddff270bb3d549b685b0c6c83c24531e7c684a8771826"),
    "repeated": ("92486000a992107dcd3b63e1331c3b3805e24fdb450611c6b17501b92d08028d",
                "c16e6a4930cffd586d57397ad038b5267fb7cc84f88fab0b7abf42c2813a25f7"),
    "seed_pair": ("b668f995e6ab9aa6cf91c515dca6639718db1398549800c12ffa9fcac934b0a4",
                "f59b4afb748c2c89527a46c38d28c7cdf2554aa34e26c24f77720606392e8088"),
}


def oracle(name, a, b):
    if name in SNAPSHOTS:
        x, y, z, w = a & 255, b & 255, (a ^ b) & 255, (a+b) & 255
        if name == "projected":
            return x*31+y*17+z
        if name in ("capture_record", "capture_rows"):
            return y*31+x*17+z*5+x+(y if name == "capture_record" else 0)
        if name == "literal_gap":
            return y*31+x*17+z*5+y+x
        if name == "gap":
            return y*31+x*17+z*5+w
        if name == "rounds":
            return x*31+y*17+z*5+w
        if name == "alias":
            return x*31+y+z
        if name == "literals":
            return x*7+y+37+91
        if name == "branch":
            return x+w if a < b else y+z+w
        if name == "repeated_view":
            return x+y+z+w+4096 if b < 4096 else None
        raise ValueError(name)
    if name == "chain":
        first = value = a ^ b
        for _ in range(37):
            value = ((value+b) & MASK) ^ a
        return value+first
    if name == "swapped":
        return ((a & 255)*17+(b & 255))*11+23*17+19
    if name in SPECIALIZED:
        x = [a & 255, 19][b & 1]+2
        if name == "shared":
            return x*31+[23, b & 255][a & 1]+2
        y = [23, b & 255, 41][a % 3]+3
        return y*31+x if name == "inverted" else x*31+y
    if name == "sparse_byte":
        if not a or b >= 4096:
            return 256
        page, intra = divmod(b, a)
        return [61, 203][page] if page < 2 and intra < 257 else 256
    if name == "source_byte":
        return (a & 255) if b < 1024 else (17 if b < 2048 else 256)
    if name == "matrix":
        return [[a & 255, 17], [b & 255, 29]][b][a]+4 if a < 2 and b < 2 else None
    if name in ("paged", "bundled"):
        value = ((b if b & 1 else a) & 255)+4098
        return value+(a if name == "bundled" else 0) if b < 4096 else None
    if name == "tiled":
        return (a & 255)+4353 if a < 257 and b < 4096 else None
    if name == "hollow":
        return a if b < 2 else None
    if name == "empty_batch":
        return a+b
    if name == "ordered":
        x, y = (b, a) if b & 1 else (a, b)
        return x*17+y+2
    if name == "access":
        if b >= 2:
            return None
        x, y = (b, a) if b else (a, b)
        return a+b+x*7+y
    if name == "grid":
        x, y = (b, a) if a & 1 else (a, b)
        return (y if b & 1 else x)+y
    if name == "row_fold":
        return (a+b*3)*11+b+a*3
    if name == "no_rows":
        return a+b
    if name == "many":
        return a+b if b < 14 else None
    if name in ("row_repeat", "page"):
        n = 4096 if name == "row_repeat" else 257
        return a+n if b < n else None
    if name == "actions":
        form, spaces = ([129, b & 255], b) if b & 1 else ([a & 255, 31], a)
        return 2+spaces+form[a & 1]
    if name == "plan":
        if b >= 3:
            return None
        op = [a, b, 9][b]
        return op+(8 if op in (5, 9) else 0)
    if name == "visit":
        return 2+b+[a & 255, 31, 129, b & 255][a & 3]
    if name == "empty":
        return a+b+(8 if a in (5, 9) else 0)
    if name == "checked":
        return 10+[a & 255, 0, 255][b] if b < 3 else None
    if name == "packet":
        return min(a, b)+(a ^ b)+[2, 3, 5, 7][b & 3]+(a & 255)
    if name == "nested_run" or name.startswith("run"):
        length = 4096 if name == "nested_run" else int(name[3:])
        return a+(a ^ 31)+(a & 255)+length if b < length else None
    if name == "looped":
        return b*31+a+(a ^ b)
    if name == "boundary":
        return a+b
    if name == "accounting":
        pages = (b+a-1)//a if a else 0
        capacity = pages*a
        return None if capacity > MASK else capacity ^ pages ^ b ^ 1
    if name == "address":
        if a == 0 or b >= 4096:
            return b
        page, intra = divmod(b, a)
        return page*8192+intra
    if name == "pairs":
        return (a ^ b)*(b+19)+a+b+(b ^ 19)
    if name == "deep":
        return (a ^ b)*23+a+b
    if name == "seed_pair":
        return (a & 15)+(b & 255)
    if name == "folded":
        return b*7+a
    if name == "flags":
        return min(a & 255, b & 255)
    if name == "lookup":
        return [a & 255, 17, 255, b & 255][b & 3]
    if name == "full":
        return (a & 255)+(b & 255)+((a ^ b) & 255)
    if name == "repeated":
        return (a & 255)+4096 if b < 4096 else None
    raise ValueError(name)


def verify(name, exe, label=None):
    rng = random.Random(42)
    edges = [0, 1, 2, 3, 7, 15, 16, 127, 128, 255, 256, 4095, 4096, 2**63, MASK]
    cases = [(a, b) for a in edges for b in edges]
    cases.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(256))
    cases.extend((rng.randrange(2048), rng.randrange(4096)) for _ in range(256))
    if name == "sparse_byte":
        cases.extend((a, b) for a in (0, 1, 256, 257, 512, 1024, MASK)
                     for b in (0, 1, 256, 257, 511, 512, 513, 1024, 4095, 4096, MASK))
    if name == "source_byte":
        cases.extend((a, b) for a in (0, 255, 256, MASK)
                     for b in (0, 1023, 1024, 1025, 2047, 2048, MASK))
    if name in ("paged", "bundled", "tiled"):
        cases.extend((a, b) for a in (0, 255, 256, 257, MASK)
                     for b in (0, 1, 2, 4094, 4095, 4096, MASK))
    if name == "empty":
        cases.extend((op, b) for op in (5, 9) for b in (0, MASK))
    if name in ("page", "many", "plan", "actions", "grid"):
        cases.extend((a, b) for a in (5, 9, MASK, 256)
                     for b in (0, 1, 2, 3, 13, 14, 255, 256, 257, 258))
    if name.startswith("run"):
        length = int(name[3:])
        cases.extend((MASK, i) for i in (length-1, length, length+1))
    for a, b in cases:
        value = oracle(name, a, b)
        reply = subprocess.run([exe], input=struct.pack("<QQ", a, b), capture_output=True, timeout=3)
        want = (2, b"") if value is None else (0, struct.pack("<Q", value & MASK))
        if (reply.returncode, reply.stdout) != want:
            raise ValueError((name, a, b, reply, want))
    for size in range(16):
        reply = subprocess.run([exe], input=bytes(size), capture_output=True, timeout=3)
        if reply.returncode != 1 or reply.stdout:
            raise ValueError((name, size, reply))
    print(label or name, len(cases), "comparisons, 16 short inputs refused", flush=True)


def check_runtime(runtime, name, raw, code, cache):
    vm, library = runtime
    here = ROOT / "tools/native_image"
    libs = ["--library", ROOT / "src", "--library", vm / "src", "--library", library,
            "--step-budget", "10000000"]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "args"
        path.write_text(json.dumps([seq(raw), seq(raw[8:40])]))
        cmd = ["mncs-gen10", "call", here / "emit.mncs", *libs,
               "--module", "mncs.compiler.native_image.v1", "--function", "emit", "--args", path]
        call = json.loads(subprocess.check_output(cmd, timeout=180))["call"]
        actual = bytes(x["byte"]["value"] for x in call["returned"][0]["sequence"]["values"])
        if actual != code:
            raise ValueError((name, "call mismatch"))
    cmd = ["mncs-gen10", "run-app", here / "filter.json", *libs, "--", raw[8:40].hex()]
    env = dict(os.environ, MNCS_NATIVE_APPLICATION_CACHE_DIR=str(cache))
    app = subprocess.run(cmd, input=raw, capture_output=True, timeout=180, env=env)
    if len(raw) > 1024:
        if app.returncode <= 0 or app.stdout or b"stdin exceeds the 1024-byte bound" not in app.stderr:
            raise ValueError((name, "application input bound", app))
        outcome = "input refused"
    elif len(code) > 1024:
        if (app.returncode, app.stdout, app.stderr) != (4, b"", b"E"):
            raise ValueError((name, "application output bound", app))
        outcome = "output refused"
    else:
        if app.returncode or app.stdout != code:
            raise ValueError((name, "application mismatch", app))
        outcome = "matched"
    print(name, "call matched, run-app", outcome, flush=True)


def check_wide(runtime, name, raw, code, cache):
    cli, vm, library = runtime
    cmd = [cli.resolve(), "run-app", ROOT / "tools/native_image/wide_filter.json",
           "--library", ROOT / "src", "--library", vm / "src", "--library", library,
           "--step-budget", "10000000", "--"]
    env = dict(os.environ, MNCS_NATIVE_APPLICATION_CACHE_DIR=str(cache))
    pin = raw[8:40].hex()

    def verify(data, status, diagnostic, expected_pin=pin):
        reply = subprocess.run([*cmd, expected_pin], input=data, capture_output=True,
                               timeout=300, env=env)
        valid_error = diagnostic in reply.stderr if len(data) > 4096 else reply.stderr == diagnostic
        if reply.returncode != status or reply.stdout != (b"" if status else code) or not valid_error:
            raise ValueError((name, len(data), status, reply.returncode, reply.stderr[:500]))

    verify(raw, 0, b"")
    if name == "actions":
        verify(raw[:51], 2, b"A")
        verify(raw, 3, b"P", "0"*64)
        verify(raw[:-1]+bytes([raw[-1]^1]), 4, b"E")
        verify(raw.ljust(4096, b"X"), 4, b"E")
        verify(raw.ljust(4097, b"X"), 2, b"stdin exceeds the 4096-byte bound")
    print(name, "wide run-app matched", len(raw), len(code), flush=True)


def compact_image(raw):
    """Independently repack a wide control without changing operands."""
    functions, blocks, count = struct.unpack_from("<3H", raw, 40)
    if count & 0x8000:
        raise ValueError("expected wide control")
    pos = 52+14*functions+24*blocks
    out = bytearray(raw[:pos])
    struct.pack_into("<H", out, 44, count | 0x8000)
    for i in range(functions):
        struct.pack_into("<H", out, 56+14*i, 256)
    for _ in range(count):
        op, dst, a, b, c, subop, intent, aux, bound, at, n, ty, imm = struct.unpack_from("<12HQ", raw, pos)
        out.extend(struct.pack("<8B5H", op, dst, a, b, c, intent, subop, n, aux, bound, at, ty, imm))
        pos += 32
    out.extend(raw[pos:])
    out[8:40] = sha256(out[40:]).digest()
    return out


def check_compact(raw, emit, code, root):
    # Offsets below refer to the pinned reader's two functions,
    # 16 blocks, 24 compact instructions and 71 argument slots.
    blocks, ins, args = 80, 464, 896

    def reseal(data):
        data[8:40] = sha256(data[40:]).digest()
        return emit(data)

    # Rename the top two IDs without changing data flow. Slot 255
    # must work as a wire ID even though it is not a physical slot.
    sparse = bytearray(raw)
    sparse[ins+22*18+1] = sparse[ins+23*18+2] = 254
    sparse[ins+23*18+1] = sparse[blocks+14*24+10] = 255
    if reseal(sparse) != code:
        raise ValueError("sparse compact renaming changed executable")
    for pos, value in [(ins+22*18+2, 67), (ins+23*18+2, 82),
                       (blocks+14*24+10, 255), (blocks+11*24+10, 36),
                       (args+4*2, 9), (args+64*2, 56), (args+70*2, 255),
                       (blocks+14*24, 250), (56, 65), (70, 65)]:
        bad = bytearray(raw)
        if pos in (56, 70):
            struct.pack_into("<H", bad, pos, value)
        else:
            bad[pos] = value
        if reseal(bad):
            raise ValueError(("invalid compact operand", pos, value))

    # Insert dead results before the entry's call and after each
    # selected body. Preserve aggregate call arguments, condition,
    # outgoing parameters and the projected return value.
    for block, extra, before in ((0, 55, 1), (0, 55, 0), (8, 57, 0),
                                 (14, 55, 0), (14, 56, 0)):
        data = bytearray(raw)
        data[44] += extra
        header = blocks+block*24
        end = data[header+4]+data[header+6]
        data[header+6] += extra
        for later in range(block+1, 16):
            data[blocks+later*24+4] += extra
        literal = raw[ins+2*18:ins+3*18]
        pos = ins+18*(end-before)
        data[pos:pos] = b"".join(bytes([1, 100+i])+literal[2:] for i in range(extra))
        result = reseal(data)
        if not result:
            raise ValueError(("dead definitions exhausted frame", block, extra))
        exe = root / f"long-block-{block}-{extra}-{before}"
        exe.write_bytes(result)
        exe.chmod(0o500)
        for offset, want in ((0, 45), (1024, 17), (2048, 256)):
            record = struct.pack("<QQ", 45, offset)
            if subprocess.check_output([exe], input=record, timeout=3) != struct.pack("<Q", want):
                raise ValueError(("lost terminal operand", block, extra, offset))
    print("compact sparse IDs, 10 invalid operands and long blocks passed", flush=True)


def check_long_chain(files, emit, root, constructor):
    source = root / "chain.mncs"
    target = "mncs:0.2:function:mncs.compiler.live.native_pressure::chain"
    template = (ROOT / "tests/fixtures/native_pressure.mncs").read_text()
    body, marker, _ = template.partition("    return v74 +% v0;")
    if not marker:
        raise ValueError("chain fixture changed")
    for n, pin in [(111, "ca371016f028208ac2535793a0a89444ab7fc62917b02e24bce03d8184af959e"),
                   (128, "2a92c2b47ad21244897ca55443756e40c41cb0042802c74477bd6bcd2bde418f")]:
        ops = "".join(f"    let v{i}: u64 = v{i-1} " + ("+% b" if i % 2 else "^ a")
                      + ";\n" for i in range(75, n - 1))
        source.write_text(body + ops + f"    return v{n-2} +% v0;\n}}\n")
        path = root / f"chain{n}.bin"
        subprocess.run([files.resolve(), target, path, source], check=True,
                       stdout=subprocess.PIPE, timeout=180)
        data = path.read_bytes()
        if data[8:40].hex() != pin or sha256(data[40:]).hexdigest() != pin or data[44] != n:
            raise ValueError(("long chain image changed", n))
        code = emit(data)
        if not code or len(code) > 4096:
            raise ValueError(("long chain emission", n))
        exe = root / f"chain{n}"
        if constructor:
            subprocess.run([constructor.resolve(), source, target, pin, exe],
                           env={"PATH": ""}, check=True, timeout=90)
            if exe.read_bytes() != code:
                raise ValueError(("standalone chain differs", n))
        else:
            exe.write_bytes(code)
        exe.chmod(0o700)
        for a in (0, 1, 123, 1 << 63, MASK):
            for b in (0, 456, MASK):
                first = value = a ^ b
                for i in range(1, n - 1):
                    value = (value + b) & MASK if i % 2 else value ^ a
                result = subprocess.check_output([exe], input=struct.pack("<QQ", a, b), timeout=3)
                if result != struct.pack("<Q", (value + first) & MASK):
                    raise ValueError(("wrong chain result", n, a, b))
        # Move both inputs to slots 15 and 16 (+120 and +128). The
        # latter must never be encoded as a negative disp8. Keep all 17
        # parameters live through the first instruction.
        wide = bytearray(data)
        for off in (54, 68):
            struct.pack_into("<H", wide, off, 17)
        base = start(data)
        for i in range(n):
            pos = base + 18*i
            for field in (1, 2, 3):
                wide[pos + field] += 15
        wide[76] += 15
        wide[8:40] = sha256(wide[40:]).digest()
        expanded = emit(wide)
        if not expanded:
            raise ValueError(("mixed displacement chain refused", n))
        exe.write_bytes(expanded)
        record = bytes(15*8) + struct.pack("<QQ", 123, 456)
        if subprocess.check_output([exe], input=record, timeout=3) != struct.pack(
                "<Q", 22062 if n == 111 else 25011):
            raise ValueError(("mixed displacement chain", n))
        print(n, "arithmetic instructions,", len(code), "ELF bytes, 16 cases", flush=True)


def check_pressure(raw, emit, root):
    # The pinned chain has a single entry block and a failure block.
    # Rewrite the arithmetic into a reduction over 63 or 64 parameters.
    # All parameters are live at the first operation, whose destination
    # must be disjoint from every input in this allocation convention.
    base = start(raw)

    def reseal(data):
        data[8:40] = sha256(data[40:]).digest()
        return emit(data)

    for n in (63, 64):
        data = bytearray(raw)
        for offset in (54, 68):
            struct.pack_into("<H", data, offset, n)
        for i in range(76):
            pos = base + i*18
            src = 0 if i == 0 else n+i-1
            rhs = i+1 if i+1 < n else src
            data[pos+1:pos+4] = bytes((n+i, src, rhs))
            data[pos+6] = 1
        data[76] = n+75
        code = reseal(data)
        if n == 64:
            if code:
                raise ValueError("65 simultaneous words admitted")
            continue
        exe = root / "reduction"
        exe.write_bytes(code)
        exe.chmod(0o500)
        record = struct.pack("<63Q", *range(63))
        result = subprocess.check_output([exe], input=record, timeout=3)
        if result != struct.pack("<Q", sum(range(63)) << (76-62)):
            raise ValueError("lost reduction argument")
    for i, field, value in [(65, 2, 68), (70, 3, 255), (72, 1, 2), (0, 2, 2)]:
        data = bytearray(raw)
        data[base+i*18+field] = value
        if reseal(data):
            raise ValueError(("invalid lifetime", i, field, value))
    print("64/65 simultaneous words checked, four invalid lifetimes refused", flush=True)


def check_generic_pages(files, root, emit, args):
    source = ROOT / "tests/fixtures/native_generic_pages.mncs"
    provider = ROOT / "src/compiler/source.mncs"
    target = "mncs:0.2:function:mncs.compiler.live.native_generic_pages::source_byte"
    path = root / "reader.bin"
    subprocess.run([files.resolve(), target, path, provider, source], check=True,
                   stdout=subprocess.PIPE, timeout=180)
    raw = path.read_bytes()
    # The compact reader uses wire IDs through 82 across 16 blocks.
    if (raw[8:40].hex() != "d8678d699741a31061b21e850f9416ca7d3bc3a2cd7ba8d960b65d96f18776ae"
            or sha256(raw[40:]).digest() != raw[8:40]
            or struct.unpack_from("<3H", raw, 40) != (2, 16, 0x8000+24)):
        raise ValueError("specialized byte_at_global differs from concrete control")
    code = emit(raw)
    if sha256(code).hexdigest() != "2e5e6e05cf2ad27970bc4e1128762baeea543484902e59fd016ca271a8981d3c":
        raise ValueError("compact reader ELF mismatch")
    exe = root / "generic-reader"
    if args.constructor:
        subprocess.run([args.constructor.resolve(), source, target, raw[8:40].hex(), exe, provider],
                       check=True, env={"PATH": ""}, timeout=180)
        if exe.read_bytes() != code:
            raise ValueError("standalone compact reader mismatch")
    else:
        exe.write_bytes(code)
        exe.chmod(0o500)
    if args.wide_runtime:
        check_wide(args.wide_runtime, "generic-reader", raw, code, root / "wide-cache")
    verify("source_byte", exe, "generic-reader")
    check_compact(raw, emit, code, root)
    for invalid in ("<2>", "<2,1024,1>", "<1,1024>"):
        bad = root / "invalid.mncs"
        bad.write_text(source.read_text().replace("<2,1024>", invalid))
        out = root / "invalid.bin"
        reply = subprocess.run([files.resolve(), target, out, provider, bad],
                               capture_output=True, timeout=180)
        if reply.returncode != 1 or out.exists() or reply.stdout:
            raise ValueError((invalid, reply))
    print("compact byte_at_global matched, three invalid specializations refused", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", type=Path)
    parser.add_argument("emitter", type=Path)
    parser.add_argument("--constructor", type=Path)
    parser.add_argument("--proven-emitter", type=Path,
                        help="also verify range lowering against every named return oracle")
    parser.add_argument("--runtime", nargs=2, type=Path, metavar=("VM_REPO", "LIBRARY"))
    parser.add_argument("--wide-runtime", nargs=3, type=Path, metavar=("CLI", "VM_REPO", "LIBRARY"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def emit(image, emitter=args.emitter):
            request = root / "request"
            request.write_bytes(struct.pack("<Q", len(image))+image+struct.pack("<Q", 32)+image[8:40])
            return subprocess.check_output([emitter.resolve(), request], timeout=10)

        def verify_proven(name, label, image, original):
            if not args.proven_emitter:
                return
            code = emit(image, args.proven_emitter)
            if bool(code) != bool(original) or len(code) > len(original):
                raise ValueError((label, "range lowering changed admission or grew"))
            if code == original:
                return  # The pinned executable already exercises these bytes.
            control = root / ("proven-" + label)
            control.write_bytes(code)
            control.chmod(0o500)
            verify(name, control, control.name)

        check_long_chain(args.files, emit, root, args.constructor)
        check_generic_pages(args.files, root, emit, args)
        for name, (pin, elf) in PINS.items():
            providers = []
            if name.startswith("capture_"):
                module = "native_capture_gap"
            elif name in ("literal_gap", "literal_full"):
                module = "native_literal_gap"
            elif name in ("gap", "projected", "crowded"):
                module = "native_gap"
            elif name in SNAPSHOTS:
                module = "native_snapshots"
            elif name == "chain":
                module = "native_pressure"
            elif name in SPECIALIZED:
                module = "native_specialized"
            elif name == "sparse_byte":
                module = "native_generic_pages"
                providers = [ROOT / "src/compiler/source.mncs"]
            elif name == "source_byte":
                module = "native_source_pages"
                providers = [ROOT / "src/compiler/source.mncs"]
            elif name in ("matrix", "paged", "bundled", "tiled", "ragged", "hollow", "empty_batch", "uneven_pages"):
                module = "native_matrix"
            elif name in ("ordered", "access", "row_fold", "grid", "no_rows", "many",
                        "too_many", "different_rows", "row_repeat", "page"):
                module = "native_rows"
            elif name in ("actions", "plan"):
                module = "native_actions"
                providers = [ROOT / "src/compiler/c11_codec_walk.mncs"]
            elif name in ("address", "accounting"):
                module = "native_address"
                providers = [ROOT / "src/compiler/source.mncs"]
            elif name in ("visit", "empty", "checked"):
                module = "native_codec"
                providers = [ROOT / "src/compiler/c11_codec_walk.mncs"]
            elif name.startswith("run") or name in ("packet", "nested_run", "looped", "boundary", "overflow", "incompatible"):
                module = "native_nested"
            else:
                module = "native_returns"
            source = ROOT / "tests/fixtures" / (module+".mncs")
            entry = name
            if name.startswith("run"):
                entry = "nested_run"
                text = source.read_text().replace(";4096", ";"+name[3:])
                source = root / (name+".mncs")
                source.write_text(text)
            target = f"mncs:0.2:function:mncs.compiler.live.{module}::{entry}"
            path, exe = root / (name+".bin"), root / name
            subprocess.run([args.files.resolve(), target, path, *providers, source],
                           check=True, stdout=subprocess.PIPE, timeout=180)
            raw = path.read_bytes()
            if raw[8:40].hex() != pin or sha256(raw[40:]).hexdigest() != pin:
                raise ValueError((name, "image digest"))
            if name in SPECIALIZED:
                functions, blocks, count = struct.unpack_from("<3H", raw, 40)
                offset = 52+14*functions+24*blocks
                calls = [struct.unpack_from("<H", raw, pos+14)[0]
                         for pos in range(offset, offset+32*count, 32) if raw[pos] == 13]
                expected = (2, [1, 1]) if name == "shared" else (3, [1, 2])
                if (functions, calls) != expected:
                    raise ValueError((name, functions, calls))
            code = emit(raw)
            verify_proven(name, name, raw, code)
            if args.constructor:
                result = subprocess.run([args.constructor.resolve(), source, target, pin, exe, *providers],
                                        env={"PATH": ""}, timeout=180)
                if result.returncode != (4 if elf is None else 0):
                    raise ValueError((name, "constructor status", result.returncode))
            elif code:
                exe.write_bytes(code)
                exe.chmod(0o500)
            if elf is None:
                if name in SNAPSHOTS:
                    image = compact_image(raw)
                    packed = emit(image)
                    verify_proven(name, "compact-" + name, image, packed)
                    if packed:
                        raise ValueError((name, "compact snapshot overflow admitted"))
                if code or exe.exists():
                    raise ValueError((name, "unexpected publication"))
                print(name, "refused", flush=True)
                continue
            if sha256(code).hexdigest() != elf or exe.read_bytes() != code:
                raise ValueError((name, "ELF mismatch"))
            if args.wide_runtime and name in SNAPSHOTS + ("chain", "sparse_byte", "source_byte", "matrix", "bundled", "tiled", "actions", "grid", "page", "no_rows"):
                check_wide(args.wide_runtime, name, raw, code, root / "wide-cache")
            if args.runtime and name in ("actions", "grid", "page", "no_rows"):
                check_runtime(args.runtime, name, raw, code, root / "app-cache")
            verify(name, exe)
            if name == "chain":
                check_pressure(raw, emit, root)
            if name in SNAPSHOTS + ("distinct", "swapped", "ordered", "row_fold", "looped", "grid",
                        "matrix", "bundled", "source_byte", "nested_run", "flags", "pairs"):
                image = compact_image(raw)
                packed = emit(image)
                verify_proven(name, "compact-"+name, image, packed)
                if not packed:
                    raise ValueError((name, "compact control refused"))
                control = root / ("compact-"+name)
                control.write_bytes(packed)
                control.chmod(0o500)
                verify(name, control, "compact-"+name)

        profiles = [args.emitter]
        if args.proven_emitter:
            profiles.append(args.proven_emitter)
        # Reseal call kind changes, conflicting record widths and field
        # tags, an invalid return slot and a call back into the caller.
        refused = 0
        for name, mutations in {
            # Future views, redefined slots, wrong aggregate tags and
            # missing projections must still fail on the retry path.
            "rounds": [(2, 4, 11), (4, 2, 2), (14, 22, 5)],
            "alias": [(1, 14, 2), (1, 22, 5)],
            "repeated_view": [(10, 4, 2), (10, 4, 63)],
            # An ordinal inside a flattened payload is not a source
            # field. Also reject scalar/aggregate and record/sequence swaps.
            "matrix": [(6, 14, 5), (6, 22, 8), (7, 22, 5), (8, 22, 4)],
            "tiled": [(2, 24, 0), (2, 24, 4097), (3, 22, 6)],
            "bundled": [(0, 22, 8), (2, 22, 4), (13, 22, 5)],
            "empty_batch": [(2, 22, 8)],
            "ordered": [(0, 22, 4), (6, 14, 2), (6, 16, 1), (6, 22, 4),
                        (7, 22, 130), (7, 6, 0), (15, 18, 1)],
            "row_repeat": [(1, 24, 0), (1, 24, 4097), (1, 20, 2), (2, 22, 4)],
            "grid": [(4, 22, 4), (4, 22, 5), (7, 22, 8)],
            "packet": [(17, 22, 4), (17, 22, 1027), (18, 14, 3), (20, 22, 4),
                       (26, 14, 3), (28, 22, 5), (33, 22, 17)],
            "nested_run": [(4, 22, 5), (8, 14, 3)],
            "boundary": [(2, 14, 16), (4, 14, 16), (2, 22, 1027)],
            "address": [(1, 22, 4), (1, 22, 1027), (17, 20, 3), (21, 20, 3),
                        (22, 32, 21), (1, 14, 0)],
            "flags": [(0, 22, 17), (1, 22, 1027), (2, 22, 130)],
            "pairs": [(0, 22, 4), (11, 14, 1), (10, 22, 1027)],
        }.items():
            for index, field, value in mutations:
                raw = bytearray((root / (name+".bin")).read_bytes())
                struct.pack_into("<H", raw, start(raw)+32*index+field, value)
                raw[8:40] = sha256(raw[40:]).digest()
                if any(emit(raw, tool) for tool in profiles):
                    raise ValueError((name, index, field, value))
                refused += 1
        raw = bytearray((root / "address.bin").read_bytes())
        raw[52+2*14+3*24+10] = 63
        raw[8:40] = sha256(raw[40:]).digest()
        if any(emit(raw, tool) for tool in profiles):
            raise ValueError("dead return slot")
        print(refused+1, "incompatible or malformed returns refused")

        # Keep both projections on the penultimate Pair. Expanding the
        # unused final scalar to a Pair must independently fail the frame
        # budget (50 words instead of 48), even though both reads are valid.
        raw = bytearray((root / "boundary.bin").read_bytes())
        pos = start(raw)
        struct.pack_into("<H", raw, pos+4*32+4, 4)
        struct.pack_into("<H", raw, pos+4*32+14, 1)
        raw[8:40] = sha256(raw[40:]).digest()
        if not all(emit(raw, tool) for tool in profiles):
            raise ValueError("48-word control refused")
        struct.pack_into("<H", raw, pos+6*32+17*2, 2)
        raw[8:40] = sha256(raw[40:]).digest()
        if any(emit(raw, tool) for tool in profiles):
            raise ValueError("oversized nested snapshot")
        print("48-word control admitted and 50-word expansion refused")


if __name__ == "__main__":
    main()
