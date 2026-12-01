{ pkgs }:
let
  inherit (pkgs) lib;
  root = "/var/cache/nix-compiler";
  sccache = "${pkgs.buildPackages.sccache}/bin/sccache";
  cache =
    kind: drv:
    drv.overrideAttrs (
      old:
      {
        # Only Omega advertises this feature. Never fall back to a large local
        # compilation on a laptop when the server is unavailable.
        requiredSystemFeatures = lib.unique ((old.requiredSystemFeatures or [ ]) ++ [ "fleet-compile" ]);
        env =
          (old.env or { })
          // {
            CCACHE_DIR = "${root}/ccache";
            CCACHE_MAXSIZE = "150G";
            CCACHE_COMPRESS = "1";
            CCACHE_UMASK = "007";
            CCACHE_COMPILERCHECK = "content";
            # nixpkgs otherwise seeds GCC with the derivation's output hash, turning
            # every patch edit into a miss for every translation unit. A stable seed
            # keeps deterministic compilation without ignoring compiler options.
            NIX_OUTPATH_USED_AS_RANDOM_SEED = "fleet-${old.pname or "compile"}";
            # Unix sockets work across sandbox network namespaces. Redis owns all
            # shared entries; independent sandbox servers never race over a local
            # sccache directory or inherit another nixbld user's private files.
            SCCACHE_REDIS_ENDPOINT = "redis+unix://localhost${root}/redis.sock";
            SCCACHE_IDLE_TIMEOUT = "0";
          }
          // lib.optionalAttrs (kind == "rust") {
            RUSTC_WRAPPER = "${sccache}";
            CARGO_INCREMENTAL = "0";
          };
        preConfigure =
          (old.preConfigure or "")
          + ''
            test -w ${root}/ccache || {
              echo "Compiler cache unavailable; deploy Omega's build-farm configuration first." >&2
              exit 1
            }
            export CCACHE_BASEDIR="$NIX_BUILD_TOP"
            export CCACHE_TEMPDIR="$TMPDIR/ccache-tmp"
            mkdir -p "$CCACHE_TEMPDIR"
          ''
          + lib.optionalString (kind == "rust") ''
            test -S ${root}/redis.sock
            export SCCACHE_DIR="$TMPDIR/sccache"
            fleetStopSccache() {
              ${sccache} --show-stats || true
              ${sccache} --stop-server || true
            }
            exitHooks+=(fleetStopSccache)
            failureHooks+=(fleetStopSccache)
          '';
      }
      // lib.optionalAttrs (kind == "cmake") {
        cmakeFlags = (old.cmakeFlags or [ ]) ++ [
          "-DCMAKE_C_COMPILER_LAUNCHER=${pkgs.buildPackages.ccache}/bin/ccache"
          "-DCMAKE_CXX_COMPILER_LAUNCHER=${pkgs.buildPackages.ccache}/bin/ccache"
        ];
      }
      // lib.optionalAttrs (kind == "make") {
        preBuild = (old.preBuild or "") + ''
          export CC="${pkgs.buildPackages.ccache}/bin/ccache $CC"
          export CXX="${pkgs.buildPackages.ccache}/bin/ccache $CXX"
          # String makeFlags is split by stdenv: a compiler command containing
          # spaces becomes separate Make targets and skips the default target.
          # Shell arrays preserve each complete variable assignment.
          makeFlagsArray+=("CC=$CC" "CXX=$CXX")
        '';
      }
      // lib.optionalAttrs (kind == "chromium") {
        # GN flags must enter mkChromiumDerivation, not overrideAttrs: nixpkgs
        # has already embedded them into configurePhase. Fail before the long
        # build if either the flag or actual generated compiler wrapper is lost.
        postConfigure = (old.postConfigure or "") + ''
          grep -F '${pkgs.buildPackages.ccache}/bin/ccache' out/Release/args.gn
          grep -F '${pkgs.buildPackages.ccache}/bin/ccache' out/Release/toolchain.ninja
        '';
      }
    );
in
{
  cmake = cache "cmake";
  make = cache "make";
  rust = cache "rust";
  chromium = cache "chromium";
}
