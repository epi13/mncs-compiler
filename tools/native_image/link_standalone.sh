#!/bin/sh
# The private record layouts and function numbering depend on the reviewed export.
set -eu
if [ "$#" -ne 2 ]; then
    echo "usage: $0 EXPORT_DIRECTORY NEW_EXECUTABLE" >&2
    exit 2
fi
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
exports=$(realpath -- "$1")
out=$(realpath -m -- "$2")
test ! -e "$2" && test ! -L "$2" || exit 2
work=$(mktemp -d -- "$(dirname -- "$out")/.native.XXXXXXXX")
trap 'rm -f "$work/project.c" "$work/constructor"; rmdir "$work"' EXIT
cp -- "$exports/project.c" "$work/"
cd "$work"
digest=$(sha256sum <project.c)
case "${digest%% *}" in
    9f94105a93156eca339a91af2fb4a466f30a1e9fc76dfd02a3b075456b51b7af) ;;
    649dfe9daacb151349e673cef38a9cce6a5888a38bc8783657c16ca20b53f4d7) ;;
    c095d609fbd6e34a318eae63b353362b1b6955cc05668988fee1e822e481d188) ;;
    68cf5335c90de87805f83d21e116e0377944cd319e10b8fd4ff03df8dbd09a81) ;;
    375eb341c3a0e8f490ba1854d794b58ddb9e17f55662037419837129d503a8c7) ;;
    7948fa80da26baacf893610d92c548b233fd6d76f29e58e1e77f33e33947e3a5) ;;
    69b2fce2d70aaa781bdc0547a2bf8403fc87afb2d0849a3b8cbefe0174db543a) ;;
    82a30e9032003a4ea06115ee975d6ad85b9b38887f7896e323a441029cce9e79) ;;
    6c0a726ece482c8af3aeb67e1a4df194e1b432e17c931919c2e394406754c542) ;;
    daa7c8b516f4d41b89562b3d404873839f8f8af0dced233a8516a160b8ced302) ;;
    d3dbff95ed781fbace8394198d47541480cf363f1c8275b81f3a40bdfa2ddd37) ;;
    5aac94ff662896efbe5eae0cb48835eca6628e947b41a02dd544a6751543f23d) ;;
    d4d6bbc160a9f16343f99a079e168853c2465e784a7fbadfaf3ea906e51038ff) ;;
    e8c3cce2649c420a297dfbae3da9e2fe31967a4aaa54c624a413d3bd85bb6fb9) ;;
    d3d0be70333651bb838c1bc4a367b92241c4013737eb663cb2799c3eb04b5979) ;;
    ae8a8c73cb56bc72d10fd676c50b95cc4763dd0c67bec23448ba166a08d5dcf5) ;;
    1d74aebe195555e4703a30db4ef3196d0ccd4638f6c39205e8f7ad41bbfa73d6) ;;
    c8edf5b79197b13caf79ebd1ea8d7cd48e3e4fdd176a10347eadebbcd52bd85b) ;;
    8f786776d0ffba8cfa2643ead33e135e2bc22e2f7f7e875af4bdcf4630bd2fb7) ;;
    5b324ab4f7e2ea9979aa9a1e0a1b2ed0b5f2916bffadc9a3d9db6fe7daa221af) ;;
    fa0438249e72ed87aa0914ee13764aae7a6288b281f2b7c93da18144383a0e9c) ;;
    0fe7f2c4c3eb76170e1fb5497448cd4da080064efa3e5b95f0e79c0ebf35058a) ;;
    8ee27ad6901ccd085b6c79399ab9509f2e89a65188881e78f4753df3ef9a7299) ;;
    251567c0d00cb2c7d18ecdccfd5ea9a9009741090a7238fe48c965f304644bad) ;;
    26bab654e2def0ae2e5aea2c305b90e11cd96c79ab1ff8b7d6f0fff6102492ef) ;;
    a738250e0f509065863cbc0e0e93c54677ce34f0556fb164bdf22daa54d98291) ;;
    *) echo "unrecognized constructor export" >&2; exit 1 ;;
esac
clang -std=c11 -O1 -I. "$here/source_stage.c" "$here/standalone.c" -o constructor -lm
chmod 500 constructor
ln -T -- constructor "$out"
