{ pkgs }:
let
  cache = import ./build-cache.nix { inherit pkgs; };
in
cache.rust (
  pkgs.stdenv.mkDerivation {
    pname = "fleet-compiler-cache-check";
    version = "1";
    dontUnpack = true;
    nativeBuildInputs = [
      pkgs.ccache
      pkgs.rustc
    ];
    buildPhase = ''
      runHook preBuild
      export CCACHE_NAMESPACE=fleet-cache-check
      export CCACHE_STATSLOG="$TMPDIR/ccache-stats"
      echo 'int fleet_cache_check(void) { return 17391; }' > unit.c
      ccache "$CC" -c unit.c -o unit.o
      ccache "$CC" -c unit.c -o unit.o
      ccache --show-log-stats
      ccache --print-log-stats | awk '$1 == "direct_cache_hit" && $2 > 0 { hit=1 } END { exit !hit }'

      echo 'pub fn fleet_cache_check() -> u32 { 17391 }' > unit.rs
      mkdir rust-out
      "$RUSTC_WRAPPER" ${pkgs.rustc}/bin/rustc --crate-name fleet_cache_check \
        --crate-type rlib --emit=link,dep-info --out-dir rust-out unit.rs
      "$RUSTC_WRAPPER" ${pkgs.rustc}/bin/rustc --crate-name fleet_cache_check \
        --crate-type rlib --emit=link,dep-info --out-dir rust-out unit.rs
      sccache_stats="$("$RUSTC_WRAPPER" --show-stats --stats-format=json)"
      echo "$sccache_stats"
      echo "$sccache_stats" | ${pkgs.jq}/bin/jq -e '.stats.cache_hits.counts.Rust >= 1'
      runHook postBuild
    '';
    installPhase = ''
      mkdir -p "$out"
      ccache --show-log-stats > "$out/ccache.txt"
      printf '%s\n' "$sccache_stats" > "$out/sccache.json"
    '';
  }
)
