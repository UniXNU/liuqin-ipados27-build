# tvOS 27.3 (24K312) real APFS OS root policy (M3-A)

This directory is the owner-signed real root policy generated from the tvOS 27.3 OTA System
volume (AppleTV14,1 / J255AP, build 24K312). It replaces the M2 compile-only placeholder.

- volume UUID: `C3855C90-E556-473D-99FF-713E0D2893F1`
- image bytes: `25769803776` (24 GiB APFSX)
- image sha256: `b36876b6a49f62f459c1ff04d87c16c8664f7cca4312f2105e2c48d7f3f19739`
- blocks verified: `6291456` (every block checked by the C verifier)
- trusted key sha256: `d4da4bee87f3507a56d687058a7772eb8aeed91206337ead8b9ff8fdd396c5d8`
- full block table (OS.vroot / `hashes.bin`): 201,326,592 bytes,
  sha256 `5d8e1d51a76c31892ef5962024618fe77dbbe5eb64b467f65979b8804bb030f1`

Files:

- `OS/manifest.header.bin`: 544-byte signed policy header embedded in the boot payload's
  `VROOTB01` handoff (the full table stays in GitHub artifact
  `unixnu-liuqin-tvos27-m3a-vroot-1`, id 18450403549, as `hashes.bin`).
- `OS/trusted-key.bin`: 395-byte explicit owner trust anchor compiled into the kernel.
- `OS/verification.json`: C-verifier result (`real_c_signature_and_block_verification=true`,
  `original_image_modified=false`).

The private signing key is not committed. The root image itself was built host-only on the
self-hosted macOS runner and is not stored in git.
