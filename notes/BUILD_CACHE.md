# Customized fleet builds

`home/packages/build-cache.nix` attaches caching only to customized derivations.
It preserves their compiler and runtime dependencies. Chromium's GN wrapper is
applied to the browser derivation, not the outer launcher. Hyprland consumers
share `pkgs.fleetHyprlandPackages` so wrappers do not pull a second uncached fork.

Chromium's `cc_wrapper` enters `mkChromiumDerivation` through its GN attribute
set. Changing `overrideAttrs.gnFlags` is insufficient: nixpkgs has already
embedded the original value into `configurePhase`. A post-configure gate checks
both `args.gn` and actual Ninja compiler rules before any long compilation.
Make compiler assignments use `makeFlagsArray`; string flags split compiler
commands containing spaces into unintended Make targets.

## Routing

Selected derivations require `fleet-compile`, advertised only by Omega. If Omega
is unavailable, they wait/fail rather than compiling on the low-RAM Mac. Other
packages retain normal substitution/local fallback. Omega's ARM builder has the
same feature as a **mandatory** feature: untagged ARM work cannot accidentally
enter QEMU. The Mac is explicitly allowed to use this remote ARM builder.

Customized ARM programs are **cross-first**, using x86 compilers on Omega.
`pkgs.fleetBuilds.select` applies this consistently to Chromium, Hyprland and
plugins, hyprpicker, Strata, Vicinae, FreeRDP, tmux, rjmatrix, wallpaperctl and
OpenCode V1/V2. `home/packages/arm-cross.nix` uses each project's pinned dependency
set and shares the production patch constructors. Other packages retain native
ARM binary-cache coverage.

`home/packages/arm-fallbacks.nix` is the only opt-in to QEMU compilation. Each
entry requires nonempty `reason` and `evidence` fields documenting a reproduced
cross-build blocker and attempted remediation. A pending/failed cross build
does **not** automatically fall back. The initial fallback table is empty.
Keep a working activated generation until replacements build and pass native
Mac runtime checks; evaluating a target is not proof it builds or runs.

Every customized package has an `.#arm-cross-NAME` target. Build the suite with
`--keep-going --max-jobs 0` so independent failures are visible and compilation
stays on Omega. The first Chromium cross closure required 486 derivations; the
initial full suite required about 1,454. Cross dependencies have different
store paths from native ARM packages and may need a substantial one-time build.
Hyprglass may use QEMU to run its small ARM test executables, but its compilers
remain x86; this is not QEMU compilation.

The previous native-ARM/QEMU configuration remains recoverable from `7cc05c63`;
rolling back build selection must not change custom patches or runtime config.

## Persistent storage

Omega provisions `/var/cache/nix-compiler`, exposes only that path to sandboxes,
and grants access to `root:nixbld` (not world-writable). ccache uses up to 150 GiB.
sccache uses a dedicated Redis backend capped at 2 GiB RAM, with snapshots on
disk. These caches survive store GC. Harmonia remains the
signed binary cache for finished outputs.

ccache normalizes the temporary build root. GCC uses a stable package seed
instead of nixpkgs' changing output hash, without disabling compiler/header
validation or ignoring flags. Compiler upgrades and dependency changes can
still invalidate entries. x86 and ARM objects are distinct.

sccache's local backend supports only one server per cache directory and creates
private files unsuitable for different Nix build users. Rust builds instead use
Redis through a group-restricted Unix socket exposed inside sandboxes. Redis
has no TCP listener; no sandbox networking exception is needed. Independent
sandbox-local sccache servers can share it safely and stop on build exit. The
2 GiB bound limits competition with Omega's inference service; increase it only
after measuring eviction pressure and available RAM.

## Verification

On a configured fleet client:

```sh
nix build -L .#checks.x86_64-linux.compiler-cache
nix build -L .#checks.aarch64-linux.compiler-cache
nix build -L .#checks.x86_64-linux.compiler-cache-make
nix build -L .#checks.aarch64-linux.compiler-cache-make
nix build .#checks.x86_64-linux.arm-cross-routing
nix build -L --keep-going --max-jobs 0 .#arm-cross-chromium .#arm-cross-tmux
```

Both probes require Omega and assert real C/C++ and Rust cache hits inside a
Nix sandbox. A second derivation/build should also reuse persisted entries.
The Make probes run the standard build/install phases, require generated
headers and C/C++ objects, then force recompilation and assert both cache hits.
For realistic performance, measure a small source patch rebuild: an ordinary
second `nix build` merely reuses the finished store output and does not exercise
compiler caching. Full links, unpacking, generators and tests still run.

Handy is unmodified 0.10.2 from the independently locked `nixpkgs-handy` input;
both Linux architectures were verified available on cache.nixos.org. Its
upstream modifier-release fix replaces the old Rust source override.

Deploy system routing on Omega and clients before running `rehome`. Use the
ordinary `rebuild` / `rehome` commands. First source builds populate cold caches
and can still take hours; do not interpret that as a warm-cache benchmark.
