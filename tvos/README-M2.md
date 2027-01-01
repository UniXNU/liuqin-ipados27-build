# liuqin tvOS 27.3 — M2 cloud build branch

Branch `tvos27-m2` of `UniXNU/liuqin-ipados27-build` is a kernel-build staging branch for
Xiaomi Pad 6 Pro (`liuqin`, SM8475) native Apple tvOS 27.3 (AppleTV14,1 / J255AP / 24K312).
It does not modify `main` or the existing iPadOS/macOS branches.

## What this branch adds

- `configs/liuqin_tvos27_defconfig` — same proven liuqin Format-2 kernel recipe as iPadOS 27.
- `board.toml` — `os_overrides."tvos-27.3-24K312"` selects the tvOS defconfig/fragments, the
  audited 32-bundle tvOS root closure, and omits `payload.root_policies` for this kernel-only stage.
- `feeds.toml` — adds the sparse `Sm8550Platform` component feed (`kits/Sm8550Platform` inside
  `UniXNU-sm8550-common`), required by current core's component preflight for Adreno740.
- `tvos/overlay/` — the tvOS 27.3 profile (from M1) plus tvOS target support in
  `scripts/build-xnu-4k-baseline.sh` and `scripts/build-fileset-release-reference.py`.
- `.github/workflows/tvos27-m2.yml` — manual workflow; on repositories owned by `UniXNU` it runs on
  the organization self-hosted macOS runner (`unixnu`), checks out `UniXNU/UniXNU` at the M1-qualified
  main revision, applies the overlay, downloads/verifies the synthetic IPSW, then runs
  `unixnu defconfig` and `unixnu build kernel --os tvos-27.3-24K312`.

## Outputs

The workflow uploads text logs (`unixnu-liuqin-tvos27-m2-logs-*`) and, on success, the
prelinked kernel candidate (`kernel/kernel.macho`, `.json`, `.map.json`) as
`unixnu-liuqin-tvos27-m2-kernel-*`.

## Still TODO after M2

- M3: build the real tvOS 27.3 APFS OS root image and its owner root policies; replace all-zero
  `[root]` placeholders in the profile; derive the tvOS `early_security_init` address.
- M4: DTB/ADT/payload integration, fastboot-boot-only validation on the device (no flashing).
