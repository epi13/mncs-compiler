"""Run with the admitted raw parameter_liveness::mask executable as argv[1]."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from parameter_transport import flist, project_parameters


def linked(rows):
    node = {"$v": 0, "$p": None}
    for row in reversed(rows):
        node = {"$v": 1, "$p": {"head": row, "tail": node}}
    return node


class Projection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.request = Path(tmp.name) / "input"

    def mask(self, roots, edges):
        words = [len(roots), *roots, len(edges), *edges]
        self.request.write_bytes(struct.pack(f"<{len(words)}Q", *words))
        return subprocess.check_output([executable, self.request], timeout=30)

    def test_bounds_and_cycles(self):
        mask = self.mask([8191], [7*8192+2, 2*8192+7, 8191*8192+7, 3*8192+3])
        self.assertEqual(len(mask), 1024)
        self.assertEqual(int.from_bytes(mask, "little"), (1 << 8191) | 132)
        self.assertEqual(self.mask([8192], []), b"")
        self.assertEqual(self.mask([], [8192**2]), b"")
        chain = [i*8192+i+1 for i in reversed(range(1024))]
        self.assertEqual(self.mask([0], chain), b"")

    def test_packed_arms(self):
        from native_vm_artifact import _WireItems
        self.check_arms(lambda rows: _WireItems(reversed(rows)))

    def test_both_arms(self):
        self.check_arms(linked)

    def check_arms(self, linked):
        def args(*ids):
            return linked([dict(value=i) for i in ids])

        def block(index, ids, tag, payload):
            return dict(id=index, parameters=linked([dict(id=i) for i in ids]),
                        instructions=linked([]), is_error_path=False, has_failure_target=False,
                        terminator={"$v": tag, "$p": payload})

        branch = dict(condition=0, then_target=1, then_arguments=args(1, 2),
                      else_target=1, else_arguments=args(2, 1))
        blocks = [block(0, [0, 1, 2, 3], 2, branch), block(1, [4, 5], 0, dict(value=5))]
        fn = dict(blocks=linked(blocks), bounded_iterations=linked([]))
        value = dict(functions=linked([fn]))
        self.assertEqual(project_parameters(value, executable, self.request), 1)
        self.assertEqual(len(flist(blocks[0]["parameters"])), 4)
        self.assertEqual(flist(blocks[1]["parameters"]), [dict(id=5)])
        self.assertEqual(branch["then_arguments"], args(2))
        self.assertEqual(branch["else_arguments"], args(1))
        self.assertEqual(project_parameters(value, executable, self.request), 0)


if __name__ == "__main__":
    executable = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
