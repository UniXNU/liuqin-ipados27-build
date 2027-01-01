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

## Branch-local series fix after run #3

Run #3 reached the XNU patch stage and applied the arch/soc/os series plus the first 14
board patches. `patches/xnu-12377/series` then re-applied two patches that core's arm64e
series already carries, so `git apply` failed:

- `sheng-wifi-association-event.patch` — same diff as core `native-wifi-association-event.patch`
  (only adds a prose header); fails at `bsd/kern/kern_event.c:8912`.
- `memwired-booter-size-accounting.patch` — byte-identical to core's patch of the same name;
  fails at `osfmk/arm/machine_routines_common.c:1274`.

Both lines are commented out in the branch `patches/xnu-12377/series`; the patch files stay in
the tree. The full 126-patch plan was then replayed with `git apply` against xnu-12377.121.6
(`ac9718f`) and applies with zero failures.

## Run #4: compile reached tvOS XNU objects, ArmDTPlatform platform mismatch

After the series fix, run #4 applied all 126 patches, built the XNU bootstrap pass and compiled
kernel objects. It stopped at `component-ArmDTPlatform`:

- `ld: building for 'tvOS', but linking in object file (libfirehose_kernel.a[...]) built for 'iOS'`
- `ArmDTPlatform: deployment (3, 1769472), expected (2, 1769472)`

Cause: the overlay made the XNU build emit Mach-O platform 3 (tvOS), while UniXNU's prebuilt
archives (`libfirehose_kernel.a`) and `scripts/kernel_target.py` require iOS-platform objects
(platform 2, iOS 27.0.0 = 0x1B0000). Fix: keep `-DXNU_TARGET_OS_TV` so the kernel compiles the
tvOS-target code paths, but restore `-miphoneos-version-min=27.0` / `-Wl,-ios_version_min,27.0`
in `build-xnu-4k-baseline.sh` and `build-fileset-release-reference.py`. This matches how the
existing macOS target works in UniXNU (same iOS-platform kernel, different XNU target define).

## Run #5: placeholder root policy unblocks ShengUfs compile

Run #5 applied all patches, built the XNU bootstrap records, the corecrypto-14 archives,
ArmDTPlatform, ArmCpu, libpthread and VirtioMmioBlock, then stopped at `component-ShengUfs`:

`build-sheng-source-storage.py: error: no policy directory for 24K312`

ShengUfs/SourceStorage is built by `build-sheng-source-storage.py`, which requires an
owner-signed root policy for the selected OS build. The real tvOS 27.3 APFS root image belongs
to M3, so M2 adds a clearly labeled compile-only placeholder policy:
`scripts/policies/tvos-27.3-24K312/OS/{manifest.header.bin,trusted-key.bin,verification.json}`.
It signs a 16 KiB all-zero placeholder file with a throwaway RSA-3072 owner key using the
VerifiedRoot `tools/manifest.py`; the C verifier checked the signature and all 4 blocks.
The tvOS profile `[root]` UUID/digest and `[payload.adt].root_match_volume_uuid` point at that
placeholder, `configs/liuqin_tvos27_defconfig` selects only the single `OS` policy
(`CONFIG_XNU_SOURCE_STORAGE_POLICIES="OS"`), and the tvOS override of `kernel.archives` passes
`--policy-dir scripts/policies/tvos-27.3-24K312` instead of the iPadOS policy directory.

**This kernel candidate is for compile/prelink verification only; it is not bootable to the
real tvOS root until M3 builds the actual root image, signs it with the installation owner key,
and replaces the placeholder `[root]` values and policy directory.**

## Run #6: stale per-runner XNU records

Run #6 ran on `unixnu-macos-02` and stopped in `component-ArmDTPlatform` with
`ArmDTPlatform: deployment (3, 1769472), expected (2, 1769472)`. Cause: this runner still had
`build/xnu` compile records from run #4 (built before the target-flag fix). Since
`startup.o.json` and the fake-root headers existed, the kernel step skipped the bootstrap pass and
reused the old tvOS-platform records; `build-arm-driver.py` correctly rejected platform 3.

The workflow now removes `$WORK/tree/build/xnu`, `build/sheng-source-storage` and `build/sheng-ufs`
before `unixnu build kernel`, so cached self-hosted runners always regenerate compile records with
the current target flags. The placeholder policy from the previous section is unchanged.

## Run #7: storage policy accepted; Wi-Fi sources missing

Run #7 on `unixnu-macos-01` cleared the stale XNU objects, reran the bootstrap pass with the
fixed tvOS target flags, and then built every archive through `component-AppleKeyStoreState`
(corecrypto-14 x2, ArmDTPlatform, ArmCpu, libpthread, VirtioMmioBlock, **ShengUfs with the
placeholder tvOS root policy**, RamBlock, Adreno740 kits/accelerator, AppleKeyStoreState).

It stopped at `archive-14-build-liuqin-ath11k`: `RuntimeError: Linux ath11k PCI sources required
at .../tree`. The iPadOS workflow fetches two external source trees that the tvOS job did not yet
provision: `UniXNU/Ath12kWifi` at `61c3fac122ccfdc54c4adc70eae93c545918928c` and a sparse checkout
of `gregkh/linux` tag `v7.0.14`. The tvOS workflow now fetches the same pinned inputs and exports
`LIUQIN_ATH12K_SHARED` / `LIUQIN_LINUX_ATH11K` to the build step.

## Run #8: ath11k built; Legacy display ABI placeholder

Run #8 provisioned the pinned Ath12kWifi/Linux sources, built `archive-14-build-liuqin-ath11k`
successfully, and stopped at `archive-15-build-liuqin-gop-display-27`: the builder currently
accepts only the reviewed iPadOS 27 (24A446) and macOS 27.3 (26C5035r) Legacy display/USB/AES
fixtures.

For M2 compile/prelink only, the workflow now sets `LIUQIN_ALLOW_IPADOS_ABI_PLACEHOLDER=1` and
the builder reuses `legacy-display-24A446.json` for tvOS 24K312 with an explicit warning and
`abi_fixture_placeholder: true` / `abi_valid_for_boot: false` in its build report. Those original
class layouts and fixed collection addresses belong to the iPadOS 24A446 kernelcache, not tvOS
24K312. **M3/M4 must generate a tvOS 24K312 fixture (class layout, vtable slots/diversities,
original bindings, USB/AES ABIs) from the tvOS kernelcache before any boot attempt.**

## Run #9: display ABI placeholder accepted; legacy DPU source patch obsolete

Run #9 passed the tvOS 24K312 guard using the compile-only iPadOS 24A446 display fixture and
stopped in the same builder before compiling: `NativeLegacyDisplay.cpp DPU patch target missing`.
The pinned core revision (`042e974`) checks out `GopFramebuffer` `9c23b508`, which already has
the newer dynamic/multi-layer DPU backend (`NativeDpuBackendOps` / `flipLayers`); the old
single-pipe `kVig[2]` patch block is gone. The builder now skips that legacy DPU patch when the
newer backend is present, while still requiring every anchor for older trees.

## Run #10: legacy DPU patch skipped; newer GopFramebuffer needs queuedAfter helper

Run #10 reached `NativeLegacyDisplay.cpp` compilation with the new multi-layer backend. The
compile failed only because the newer source calls `queuedAfter(request)` from the generated
`OriginalLegacyFramebufferABI.h`; the original iPadOS fixture already carries the request queue
`next` offset (`R['next']`), so the generated ABI header now provides that inline helper using
that offset (matching the queue helper contract in GopFramebuffer's test FSM).

## Run #11: NativeLegacyDisplay compiles; placeholder fixture set extended to HID/USB/AES

Run #11 compiled and audited `NativeLegacyDisplay` with the newer multi-layer backend, then
stopped in the same builder because it also loads per-build `hid-device-24K312.json`,
`usb-xdci-24K312.json`, `usb-xhci-24K312.json` and `software-aes-24K312.json` (only the
24A446 fixtures are shipped). The compile-only placeholder path now selects ALL five 24A446
fixtures together (display, HID, XDCI, XHCI, software AES) and still records
`abi_fixture_placeholder=true`, `abi_valid_for_boot=false` in the build report. These are
ABI/layout stand-ins for tvOS 24K312, not a boot-qualified table.

## Run #12: display builder + HID/USB/AES fixtures pass; RELEASE reference needs idle sleep hooks

Run #12 completed `archive-15-build-liuqin-gop-display-27` (all five ABI fixtures placeholder-selected,
objects compiled/audited, archive built) and reached `archive-16-build-fileset-release-reference.py --lto`.
Its first RELEASE link had the expected unavailable forced exports plus missing `arm64_platform_*_hook`
symbols referenced by the bluos ArmCpu driver. The comparison-link stub pattern only covered bring-up
symbols, so the retry still failed on `arm64_platform_idle_enter_hook`, `arm64_platform_idle_resume_hook`
and `arm64_platform_sleep_hook`. The overlay extends the non-running comparison-kernel stub list with
`arm64_platform_[a-z0-9_]+_hook` (same intent as device `patches/unixnu/0002`, modernized for the
current main script). This is a link-only stub for the prelink layout reference, not a runtime hook.

## Run #13: RELEASE reference passes; full kernel link needs weak defaults for newer submodules

Run #13 passed `archive-16-build-fileset-release-reference` (with arm64 platform hook stubs) and
reached the final full kernel link. The pinned newer `GopFramebuffer`/`RamBlock`/`ArmCpu`/`Adreno740`
reference 20 optional `weak_import` hooks not provided by this device branch (17 display/backlight/
standby/vblank/GPU-scheduler hooks, `native_ufs_store_readv`, and the vblank/GPU hooks). arm64e
cannot leave weak imports undefined in a static kernel link. In the compile-only placeholder path
the display archive now also carries hidden weak zero defaults for exactly these 20 symbols and
the build report lists them under `placeholder_weak_stubs`. These are link-only stand-ins, not
runtime board implementations; M4 must replace them with real implementations or matching device
drivers before boot qualification.

## Run #14: weak defaults close 20 of 32 final-link symbols; 12 regular imports remain

Run #14 (`53116667596`, `unixnu-macos-03`) passed `archive-15-build-liuqin-gop-display-27`
with the 20 compile-only weak zero defaults and the cached RELEASE comparison reference.
The final `mach.development.bcm2837` link then showed the full 32-symbol gap: the 20
`weak_import` hooks are now resolved, but 12 regular imports remain in the same three
pinned archives: `arm64_platform_idle_enter_hook`/`_resume_hook` and
`native_external_display_active` from `ArmCpu.o`, three `native_aks_*` entries from
`NativeKeyStoreEvents.late.o`, five `native_dpu_*_ubwc*/set_scanout_slot` entries from the
multi-layer `NativeLegacyDisplay.late.o`, and `native_legacy_surface_copy_value`.

The tvOS compile-only weak-default object now also defines hidden weak zero defaults for
these 12 symbols (32 total, reported under `placeholder_weak_stubs`). This remains strictly
compile/link-only: the zero defaults are not board semantics and cannot boot; M4 must replace
all 32 with real implementations before any device run.

## Run #15: full kernel link passes; fileset prelink needs a smaller native code footprint

Run #15 (`53118125474`, `unixnu-macos-04`) passed the final full kernel link with all 32
compile-only weak defaults. The builder produced the native `mach.development.bcm2837` kernel,
and the fileset prelink matched the RELEASE comparison reference through the pairing/statistics
phase. It then stopped in `XnuPrelink/fileset_layout.py`:

```
ValueError: Native code would collide with collection data:
code_end=0xfffffff00aa48000 > data_va=0xfffffff00a904000 (excess=0x144000)
```

The original tvOS fileset has 55 retained kexts under the 32-root closure (their last
`__TEXT_EXEC` end is `0xfffffff009f2e3a8`), leaving about `0x9d4000` bytes between the
aligned native-code start and `__DATA`. The non-LTO DEVELOPMENT native kernel (`__TEXT_EXEC` +
`__KLD`) is `0xb18000` bytes, exceeding that by `0x144000` (1.3 MiB). The native kernel should
be dead-stripped/optimized like Apple's kernel; the final-build make invocation now enables LTO
by default (`XNU_KERNEL_BUILD_LTO` default `1`, previously hard-coded `BUILD_LTO=0`). This
affects only the native kernel size; the RELEASE comparison reference already builds with LTO.

## Run #16: LTO bootstrap link needs the iOS deployment target in LTO linker flags

Run #16 (`53119883844`, `unixnu-macos-02`) reached the LTO bootstrap link but failed with
`ld: building for macOS, but linking in object file built for iOS, file 'nonlto.o'`.
XNU's default `LDFLAGS_KERNEL_LTO` carries only `-Wl,-mllvm,-inline-threshold=100`; unlike the
RELEASE reference builder, our final make invocation did not pass the platform deployment
target into the LTO link, so ld chose a macOS target for the bitcode output. The make invocation
now passes `LDFLAGS_KERNEL_LTO="$XNU_MIN_VERSION_FLAG=$IOS_VERSION -Wl,-mllvm,-inline-threshold=100"`
(the same form the reference builder uses). The actual LTO compile and code-size check remain to
be validated.

## Run #17: LTO bootstrap produced justlto.o/nonltolink.filelist; core helpers assumed non-LTO

Run #17 (`53120504914`, `unixnu-macos-02`) confirmed the deployment target fix: the bootstrap
pass reached the LTO intermediate link and produced `justlto.o`, then stopped at the expected
missing custom archives for `justlto.o` references (`boot_log_checkpoint`, `corecrypto_kext_start`,
`native_legacy_display_*`, `native_ram_block_*`, `native_source_storage_start`,
`native_verified_block_*`, `sheng_boot_watchdog_policy`). The job ended immediately because
the core `unixnu/kernel.py` bootstrap readiness check requires `link.filelist`, which LTO does
not write, so `raise` rethrew before archive building. Also core `scripts/xnu_symbols.py` used by
the source-corecrypto and libpthread archive builders reads only `link.filelist`.

The tvOS overlay now carries two small overrides used only by the tvOS workflow:
- `scripts/unixnu/kernel.py`: accept `link.filelist` or `nonltolink.filelist` in the bootstrap catch.
- `scripts/xnu_symbols.py`: in LTO mode read `nonltolink.filelist` objects plus `justlto.o`
  (file or directory of `.o`) to recover kernel defined names for archive namespace/collision audits.

With these, the bootstrap pass should complete its records, archives build, and the final LTO
kernel link can include the archives and meet the fileset layout budget.

## Run #18: LTO bootstrap is accepted; archive compile recipes must drop `-flto`

Run #18 (`53121376788`, `unixnu-macos-02`) accepted the LTO bootstrap pass (overlay
`kernel.py` + `xnu_symbols.py` worked; corecrypto's plain and namespaced archives built).
It then stopped at `component-ArmDTPlatform`: `ArmDTPlatform: not an arm64e object`.
The archive builders replay the recorded XNU compile command from
`build/xnu/ios-obj/.../IOPlatformExpert.cpo.json` (and `startup.o.json`, `kern_exec.o.json`,
`bsd_init.o.json`, `prng_random.o.json`) but demand a native arm64e Mach-O object. With LTO
those records contain `-flto -DBUILT_LTO=1`, so clang emits LLVM bitcode and every replayed
compile fails the object audit (display/GPU/UFS/adreno builders all read the same records).

The tvOS overlay `scripts/unixnu/kernel.py` now strips `-flto`, `-flto=*` and
`-DBUILT_LTO=1` from every recorded compile command after the bootstrap pass and before archive
builders run. The kernel itself stays LTO; only separately compiled archive objects are native
arm64e Mach-O (same as the non-LTO builds) and link into the LTO kernel.

## Run #19: LTO record stripping works; stale bitcode pre-audit in Sheng source drivers

Run #19 (`53122256903`, `unixnu-macos-03`) validated the record sanitizer: after the expected
LTO bootstrap link stop, the log recorded `stripped LTO-only flags from 1044 compile records for
native archive builders`, and archives 01–14 (corecrypto plain/namespace, ArmDTPlatform, ArmCpu,
libpthread, VirtioMmioBlock, ShengUfs, sheng-source-storage, RamBlock, Adreno firmware/kits/
accelerator, AppleKeyStoreState, liuqin-ath11k) all built natively. It then stopped inside
`scripts/build-sheng-source-drivers.py`: before compiling its own sources, that script audits two
objects left by the LTO bootstrap (`IOPlatformExpert.cpo` and `startup.o`) with
`target.check_object`; both are LLVM bitcode, so the audit failed with
`Kernel compilation recipe: not an arm64e object`.

The tvOS overlay now also carries `scripts/build-sheng-source-drivers.py` (only the tvOS
workflow applies it). Its pre-audit skips an existing object whose first four bytes are LLVM
bitcode (`BC C0 DE` raw or `DE C0 17 0B` wrapper) and prints why; every freshly compiled source
object is still audited by `target.check_object` as before. The bootstrap bitcode objects remain
consumed only through `justlto.o`; the sanitized records produce native arm64e objects.

## Run #20: full LTO kernel links; export-all `-rdynamic` defeats dead_strip

Run #20 (`53123435282`, `unixnu-macos-04`) completed all archive builders (including
`archive-15-build-liuqin-gop-display-27` and `archive-16-build-fileset-release-reference`) and
built the full LTO kernel (`mach.development.bcm2837.unstripped.noctf`, `built kernel at ...`).
The fileset prelink then reached `Layout` and reported a larger native footprint than the
non-LTO kernel: `code_end=0xfffffff00ab8c000`, `excess=0x288000` (non-LTO run #15 was
`0x144000`). LTO reduced the native symbol count (`32944` vs `55807`), but DEVELOPMENT LTO's
`LDFLAGS_NOSTRIP_FLAG = -rdynamic` exports every global symbol, so the final link's
`-dead_strip` cannot discard functions that were inlined or are unreferenced.

The tvOS build script now links the LTO DEVELOPMENT kernel like the RELEASE reference:
`LDFLAGS_NOSTRIP_FLAG=` (no export-all `-rdynamic`) and
`LDFLAGS_KERNEL_ONLY_CONFIG_DEVELOPMENTARM64=-Wl,-exported_symbols_list,$ROOT/.../all-kpi.exp`
(Apple's KPI export list, generated by the XNU build). The final LTO link already appends
`-Wl,-dead_strip,-no_dead_strip_inits_and_terms`.

The workflow's artifact paths were also corrected to `UniXNU/out/...`, and a diagnostic
`unixnu-liuqin-tvos27-m2-rawkernel-*` artifact uploads the built raw kernel and `prelink.log`
when the kernel step fails, so a remaining layout overrun can be analyzed without another
blind rebuild.

## Run #21: RELEASE KPI export list has unavailable entries; filter against built objects

Run #21 (`53125779961`, `unixnu-macos-03`) failed in the LTO link with
`Undefined symbols ... referenced from: <initial-undefines>` for entries in Apple's generated
`all-kpi.exp` that this configuration does not compile (SPTM gen3dart, IOMMU/DART, UAT helpers
and similar). The RELEASE comparison reference has the same issue and solves it in its private
copy by deleting export entries no built object defines (run #20 log:
`removed 67 unavailable forced exports; linking again`).

The tvOS overlay `scripts/unixnu/kernel.py` now filters `all-kpi.exp` after the archive builders
and before the final kernel link: it collects defined external symbols from the PRE_LTO
`justlto.o` native objects plus `nonltolink.filelist` objects with `xcrun nm -gUj`, keeps export
entries that exist (wildcard entries use `fnmatch`), removes the rest, and records them in
`omitted-unavailable-kpi-exports.json`. Fresh archive objects built after LTO bootstrap are not
needed for the KPI symbols; the final link still applies `-dead_strip` with the real KPI list.

## Run #22: KPI-filtered LTO dead_strip link succeeds, still over layout by 0x208000

Run #22 (`53127936714`, `unixnu-macos-01`) passed the export filter
(`removed 165 unavailable entries from all-kpi.exp for LTO dead_strip link`) and the full LTO
links. The prelink layout now reports `code_end=0xfffffff00ab0c000`, `excess=0x208000` (2.03
MiB over `data_va=0xfffffff00a904000`): dead stripping reduced the LTO footprint by only
`0x7c000` (0xc58000 -> 0xc08000), still larger than the non-LTO kernel's 0xb18000 / excess
0x144000. The LTO route is therefore not smaller for this DEVELOPMENT configuration.

Run #23 switches the default back to non-LTO (`BUILD_LTO=0`), where the final link rule does not
append dead_strip automatically. The build script now passes
`LDFLAGS_KERNEL_ONLY_CONFIG_DEVELOPMENTARM64=-Wl,-dead_strip,-no_dead_strip_inits_and_terms -Wl,-exported_symbols_list,<all-kpi.exp>`
so only KPI exports are retained and unreferenced native functions/data are stripped; the
export-list filter reads `link.filelist` when no `justlto.o` exists. The aim is to cut well over
the 0x144000 (1.27 MiB) non-LTO excess, without the LTO code-size regression.

The workflow artifact paths now use `${{ steps.check.outputs.work }}` (the runner's actual
cache output directory) for both the diagnostic raw kernel/prelink log upload and the final
kernel candidate upload.

## Run #23: non-LTO dead_strip raw kernel builds; layout still over by 0xe0000

Run #23 (`53133259406`, trigger `6de9da732b4d6c78fc0dad2fe055149220a2fba5`,
`unixnu-macos-03`) switched the default back to non-LTO (`XNU_KERNEL_BUILD_LTO=0`). The
overlay `kernel.py` filter read `link.filelist`, removed 174 unavailable entries from
`all-kpi.exp`, and the final DEVELOPMENT link with `-Wl,-dead_strip` plus the filtered KPI
export list produced a raw kernel (26,777,912 bytes; artifact
`unixnu-liuqin-tvos27-m2-rawkernel-2`, saved as `mach.development.bcm2837.unstripped.noctf`).
Prelink matching passed on the first pass (native 52,202 functions / 1,489 diversities;
second pass 19,818 / 916; kext-facing targets 2,552 of 2,837), but the fileset layout still
collided:

- `code_end=0xfffffff00a9e4000 > data_va=0xfffffff00a904000`, `excess=0xe0000` (0.875 MiB).
- Native start is `0xfffffff007004000`, `__TEXT_EXEC` size `0xab0000` (`__text` 0xaabee4
  bytes), `__KLD` size `0x4000`; native footprint `0xab4000`.
- Last kept kext `__TEXT_EXEC` end is `com.apple.driver.mDNSOffloadUserClient-Embedded`
  at `0xfffffff009f2e3a8` (aligned `0xfffffff009f30000`); `com.apple.kec.corecrypto`
  (`0xfffffff009ebe700..0xfffffff009f2abb0`) and `com.apple.filesystems.apfs`
  (`0xfffffff009d54760..0xfffffff009e96024`) dominate the tail. The 32 roots expand to a
  55-kext closure; removing non-essential roots cannot free enough space without dropping
  security-critical kexts (corecrypto/apfs/sandbox), so shrink the native kernel instead.

Run #23's workflow fix for uploading from `${{ steps.check.outputs.work }}` worked: the raw
kernel artifact is now available locally in `rawkernel-run23` for section/function analysis.
The layout budget for the current roots requires an end kept kext at or below
`0xfffffff009e4ffff` (aligned start at or below `0xfffffff009e50000`), i.e. the native
`__TEXT_EXEC` + `__KLD` footprint must shrink by at least 0xe0000 bytes.

## Run #24: shrink native kernel code with `-Oz`

Run #24 keeps the non-LTO dead_strip link and the same 32 prelink roots, but adds
`${XNU_OPT_FLAG--Oz}` to `EXTRA_CFLAGS` in `build-xnu-4k-baseline.sh` after the warning
flags. `CFLAGS_EXTRA` is the last flag group in both `CFLAGS` and the C++ recipe (the C++
recipe appends the full `CFLAGS` after `CXXFLAGS`), so clang's last `-O` wins and the
per-config `-O2` plus 1044 archive compile records replay with `-Oz`. Setting
`XNU_OPT_FLAG=` disables the optimization override. Expected effect: 10–30% reduction of
`__TEXT_EXEC` (currently 0xab0000), comfortably covering the 0xe0000 overrun without
dropping boot-critical kexts or touching the ABI placeholders. If this run still fails
layout, the next lever is disabling selected optional archive force-loads or reducing
debug-only kernel features, not the security kexts.

## Run #24: `-Oz` fixes the code budget; native `__DATA_CONST` collides with retained kext constants

Run #24 (`53135375354`, trigger `73952a945bdfe6d7c04b5b10e62e498ba751f880`,
`unixnu-macos-01`, about 35 minutes) applied `-Oz` to the non-LTO dead_strip build. The
raw kernel is 23,661,568 bytes (artifact `unixnu-liuqin-tvos27-m2-rawkernel-1`), and the
native segments are now:

- `__TEXT` 0x1f4000; `__TEXT_EXEC` 0x89c000 (was 0xab0000), `__KLD` 0x4000; code_end is
  `0xfffffff00a7d0000`, below `data_va=0xfffffff00a904000` (the budget passes).
- Native `__DATA_CONST` is 0x15c000 (vm `0xfffffff0071f8000`), `__DATA` 0x1f4000.

Prelink then progressed through matching (native 50,565 functions / 1,489 diversities;
second pass 19,864 / 916; kext-facing targets named 2,006/2,837 and 2,553/2,837) and
failed in `fileset_layout.Layout.validate()` with:

```
Native __DATA_CONST (0xfffffff007abc000..0xfffffff007c18000) overlaps a retained segment
```

`Layout` placed native `__DATA_CONST` at the start of root `__DATA_CONST`
(`0xfffffff007abc000`), but the first retained kext constant starts at
`0xfffffff007baced8` (`com.apple.driver.AppleA7IOP`), leaving only a `0xf0ed8` hole.
This check had never been reached before because earlier runs failed at the `code_end`
budget first.

Run #25 therefore adds an overlay copy of `kits/XnuPrelink/fileset_layout.py`
(`tvos/overlay/kits/XnuPrelink/fileset_layout.py`) with `Layout.place_data_const()`:
when native `__DATA_CONST` plus the `__LASTDATA_CONST` marker does not fit before the
first retained kext constant, the marker stays at the root `__DATA_CONST` start
(0x7abc000, preserving XNU fileset assertions) and the native constants are mapped in a
new read-only root segment `__NATIVE_DCONST` (16-character Mach-O segment-name limit),
allocated after the root `__KLDDATA`/`__BOOTDATA` mappings. Native `__DATA_CONST` still
moves via the inner kernel segment header, which XNU maps early RWNX and finalizes RNX
via `segDATACONSTB`; no XNU patch is required for this placement. The same layout
simulation with the run #24 raw kernel gives:

- native `__TEXT` 0xfffffff007008000 (0x2000 mapped), non-header rodata split to
  `__NATIVE_RODATA` 0xfffffff00bd14000 (0x1f4000);
- native `__DATA_CONST` 0xfffffff00b9c4000 (0x15c000) in root `__NATIVE_DCONST`;
  `__LASTDATA_CONST` 0xfffffff007abc000 (0x4000) at root `__DATA_CONST` start;
- native `__TEXT_EXEC` 0xfffffff009f30000 (0x89c000), `__KLD` 0xfffffff00a7cc000,
  `__LAST` 0xfffffff00a7d0000;
- native `__DATA` 0xfffffff00bb20000 (0x1f4000) in root `__NATIVE_DATA`;
  `__PRELINK_DATA` marker 0xfffffff00a904000 at root `__DATA` start.

The local full-emit simulation produced a structurally valid 82,853,888-byte fileset
(inner kernel header verified: `__DATA_CONST` at 0xfffffff00b9c4000, `__DATA` at
0xfffffff00bb20000, `__NATIVE_RODATA` at 0xfffffff00bd14000, all root mappings present
with correct protections). The simulation used a local approximate pairing and skipped
the original-branch adapter step; the organization runner run #25 uses the real
symbol-bearing reference pairing. `python3 -m unittest test_fileset_layout.py` passes
16/16 tests.

## Run #25: `__NATIVE_DCONST` layout passes; placeholder `.original` adapter targets fail

Run #25 (`53140866924`, job `164558091842`, `unixnu-macos-02`, trigger
`d74840e2c8c38f5bd6492216ae00e3e592a5de80`) confirmed the new
`tvos/overlay/kits/XnuPrelink/fileset_layout.py` deployment: matching passed (native
50,565 functions / 1,489 diversities; second pass 19,864 / 916; kext-facing targets
named 2,006/2,837 and 2,553/2,837), `Layout` completed without overlap, and
`place_kernel()` produced the new mappings. The run then failed in
`emit.rewrite_native_chains()` at `relocate_original_stubs()`:

```
ValueError: Original target is not retained executable code:
__ZN11IOHIDDevice10conformsToEjj.original -> 0xfffffff00a20ad34;
rebuild adapters without native-slide compensation
```

The 570 absolute `.original` symbols in the run #24/#25 native kernel all come from
the five compile-only iPadOS 27 (24A446) fixture adapter groups (202
IOMobileFramebufferLegacy + 10 `native_legacy_*`, 51 IOHIDDevice, 178 AppleUSBXHCI,
117 AppleUSBXDCI, 10 IOAESAccelerator and 2 IOAcceleratorES). Their targets are iPadOS 24A446 collection
addresses plus the iPadOS slide; in the tvOS 27.3 kernelcache those addresses fall in
unused holes of root `__TEXT_EXEC`, not in any retained tvOS kext `__TEXT_EXEC`
segment, so `relocate_original_stubs()` rejects them as required by its safety check.
This is an expected consequence of the compile-only ABI placeholder, not a layout
regression.

Run #26 keeps `LIUQIN_ALLOW_IPADOS_ABI_PLACEHOLDER=1` but changes
`scripts/build-liuqin-gop-display-27.py` in `PLACEHOLDER_ABI` mode: every original-call
adapter is emitted as a compile-only `bti c; ret` stub and no `.original` absolute
symbol is defined; data bindings (`gMetaClass`/vtable fixture symbols) are still
emitted as absolute fixture addresses, so this remains explicitly not boot-valid. The
report continues to record `abi_fixture=24A446`, `abi_fixture_placeholder=True`,
`abi_valid_for_boot=False`. The real tvOS 27.3 ABI fixture and original addresses
remain M3/M4 work.

## Run #26: placeholder display/HID/USB/AES stubs pass; IOAcceleratorES adapters remain

Run #26 (`53142652306`, job `164563688534`, `unixnu-macos-03`, trigger
`5dd17de807548be03a47b011b7132cb53124a296`) again passed matching and `Layout` with
the `__NATIVE_DCONST` placement, and the run #25 failure at
`__ZN11IOHIDDevice10conformsToEjj.original` was gone after the legacy placeholder
stubs were changed to `bti c; ret` (the display/HID/USB/AES fixture blocks no longer
define `.original` absolute symbols). Prelink then failed on the remaining core
accelerator adapter:

```
ValueError: Original target is not retained executable code:
__ZN15IOAcceleratorESC2EPK11OSMetaClass.original -> 0xfffffff00a14d990;
rebuild adapters without native-slide compensation
```

`scripts/build-adreno740-accelerator.py` (core script, not the device legacy script)
forces `BUILD=24A446` for non-macOS targets and reads
`scripts/data/ioaccelerator-base-abi-24A446.json`, whose `collection_slide` plus
fixture addresses produce the C2/D2 `.original` targets for `IOAcceleratorES`.

Run #27 adds an overlay `tvos/overlay/scripts/build-adreno740-accelerator.py` that
detects the tvOS 24K312 placeholder mode (`UNIXNU_IPSW_BUILD=24K312`,
`UNIXNU_XNU_TARGET != macosx`, `LIUQIN_ALLOW_IPADOS_ABI_PLACEHOLDER=1`) and emits the
constructor/destructor adapters as compile-only `bti c; ret` stubs without
`.original` absolute symbols; its build report records `abi_fixture=24A446`,
`abi_fixture_placeholder=True`, `abi_valid_for_boot=False`. The metaclass data symbol
remains a fixture absolute address (still compile-only, not boot-valid). With this,
all `.original` absolute adapters seen in the run #24/#25 native kernel (568 in the
legacy fixture blocks plus 2 IOAcceleratorES symbols, 570 total) are removed in tvOS
placeholder mode, so `relocate_original_stubs()` has no foreign targets to reject.

## Run #27: prelinked M2 candidate produced (compile-only)

Run #27 (`53144429817`, job `164569267072`, runner `unixnu-macos-04`, trigger
`c6a98f6e59f63e2093456b4db6033cb422b1ac44`; created 13:22:14 UTC, completed
13:36:36 UTC) succeeded, including `Build kernel and prelink` (13:25:37–13:35:46
UTC) and `Upload kernel candidate and prelink record` (13:35:51–13:36:26 UTC). The
overlay Adreno placeholder stubs removed the last two IOAcceleratorES `.original`
targets and `relocate_original_stubs()` accepted the native kernel.

Prelink record (`prelink.log`, counts recorded by the runner): first matching pass
`original: 20779 functions, 4078 diversities`, `native: 19864 functions, 916
diversities`, functions `13661/20779`, kext-facing targets named `2006/2837`;
second pass functions `16544/20779`, kext-facing targets `2553/2837`; wrote
82,935,808 bytes; `unresolved closure references: 43; stubbed functions: 307;
runtime qualification: pending`.

Uploaded artifacts:

| Artifact | Member | Bytes | SHA-256 |
|---|---|---|---|
| `unixnu-liuqin-tvos27-m2-kernel-1` (id `18403819522`) | `kernel/kernel.macho` | 82,935,808 | `53b77f577310e54725f616c445d9a4084c15e21feb10d45beb6afab926c640b3` |
| same | `kernel/kernel.json` | 21,540 | `6b5a1e425b01176c1cdf4075c87383d7232ac16fe8256b082f9bc69ca14740a7` |
| same | `kernel/kernel.map.json` | 3,008,841 | `068b1b8a7d957704c81ce05ed86777b754bf1b2efb819b71e5b01b6eb85fff0f` |
| `unixnu-liuqin-tvos27-m2-logs-1` (id `18403598642`) | text logs zip | 65,382 | `3d92d508a218a54e2fa2b87737f44cb31deace3c7d451e513c15e9be16cd2144` |

Independent Mach-O parse of the uploaded candidate: outer magic `0xfeedfacf`,
`cputype=0x100000c` (`CPU_TYPE_ARM64`, subtype `0xc0000002` arm64e), filetype `12`
(`MH_FILESET`), 65 load commands / 48 fileset entries (`com.apple.kernel` at
`0xfffffff007008000`, file offset `0x4000`, plus 47 kext entries). Outer root
segments include `__NATIVE_DCONST` (`0xfffffff00b9d4000`, size `0x15c000`, RDONLY),
`__NATIVE_DATA` (`0xfffffff00bb30000`, `0x1f4000`, RW) and `__NATIVE_RODATA`
(`0xfffffff00bd24000`, `0x1f8000`, RDONLY). The inner `com.apple.kernel`
(`MH_EXECUTE`, 27 load commands) maps `__TEXT` at `0xfffffff007008000` (size
`0x2000`), `__TEXT_EXEC` at `0xfffffff009f30000` (`0x89c000`), `__DATA_CONST` at
`0xfffffff00b9d4000` (`0x15c000`), `__LASTDATA_CONST` at `0xfffffff007abc000`
(`0x4000`), `__DATA` at `0xfffffff00bb30000` (`0x1f4000`), and `__NATIVE_RODATA`
at `0xfffffff00bd24000` (`0x1f8000`). All match the recorded `statistics.segment_layout`.

`kernel.json`: `format=MH_FILESET`, `page_size=4096`, `candidate_written=true`,
`candidate_bytes=82935808`, `candidate_sha256` equals the file hash above,
`native_original_branches=[]`, `closure=55` entries, `missing=16` kext namespaces
(43 closure pointers unmapped), `stubbed=42` kext identifiers (307 stubbed
functions per `prelink.log`), `personalities_dropped=12`, `early_security_init={}`,
`mapping_complete=false`, `runtime_qualified=false`, `loadable=false`.

This is the M2 compile/prelink candidate only. The build logs confirm the
compile-only placeholder warnings still apply to the display/HID/USB/AES fixture
and the IOAcceleratorES adapter (`bti c; ret` original-call stubs, iPadOS 24A446
fixture data addresses, 32 weak default symbols). It must not be treated as a
boot-qualified tvOS kernel; no device boot was attempted in M2.

## Outputs

The workflow uploads text logs (`unixnu-liuqin-tvos27-m2-logs-*`) and, on success, the
prelinked kernel candidate (`kernel/kernel.macho`, `.json`, `.map.json`) as
`unixnu-liuqin-tvos27-m2-kernel-*`.

## Still TODO after M2

- M3: build the real tvOS 27.3 APFS OS root image and its owner root policies; replace all-zero
  `[root]` placeholders in the profile; derive the tvOS `early_security_init` address.
- M4: DTB/ADT/payload integration, fastboot-boot-only validation on the device (no flashing).
