# Range constructor bootstrap inputs

These eight unmodified MNCS modules are private to the isolated constructor
replay. All use the [Apache 2.0 license](../../LICENSE). The constructor
receipt pins their bytes and position in the source closure.

* `std/{application,hex}.mncs` and the two UTF-8 modules recovered by
  applying `utf8.patch` to the bootstrap library come from
  [mncs-stdlib](https://github.com/epi13/mncs-stdlib/tree/6006ca2dd34b58bb40a0d4ee2b78bc23cc71addc/library/std).
* `src/vm/{types,bytecode,dag,loader}.mncs` come from
  [mncs-vm](https://github.com/epi13/mncs-vm/tree/ca2666682315892c5f38ec2b9f04093af2e60111/src/vm).

Combine these with the existing bootstrap library only inside the fresh
tree. Make changes upstream and refresh the closure and build evidence
together. Applications continue to select their own libraries.
