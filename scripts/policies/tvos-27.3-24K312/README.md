# tvOS 27.3 (24K312) M2 placeholder root policy

This directory is a **compile-only placeholder**, not a policy for the real tvOS 27.3 OS root.

`build-sheng-source-storage.py` refuses to build the liuqin ShengUfs/SourceStorage archive
without an owner-signed root policy for the selected build. The real tvOS APFS OS root image is
an M3 deliverable and does not exist yet, so M2 signs a 16 KiB all-zero placeholder file
(`root-os-placeholder.img`, 4 blocks) with a throwaway owner key and records its real digest/UUID
here. The C verifier checked the RSA signature and all 4 blocks (`verification.json`).

- volume UUID: `62241326-E4B5-5090-8F93-7850FF7BBFC9`
- image sha256: `4fe7b59af6de3b665b67788cc2f99892ab827efae3a467342b3bb4e3bc8e5bfe`
- trusted key sha256: `b09921db0b7bc85f2d0d41b5771209dcc39f7d330b254087833775bc1ae7f52f`

The private key is not committed. M3 must build the real tvOS root image, sign it with the
installation owner key, and replace `[root]` fields and this directory before any boot/payload use.
