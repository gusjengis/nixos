{ pkgs }:
let
  cache = import ./build-cache.nix { inherit pkgs; };
in
cache.make (
  pkgs.stdenv.mkDerivation {
    pname = "fleet-make-cache-check";
    version = "1";
    dontUnpack = true;
    preConfigure = ''
      export CCACHE_NAMESPACE=fleet-make-cache-check
      export CCACHE_STATSLOG="$TMPDIR/ccache-stats"
      echo 'int answer(void) { return 42; }' > unit.c
      echo 'int value() { return 42; }' > unit.cpp
      cat > Makefile <<'MAKE'
      all: generated.h unit.o cpp.o
      generated.h:
      	printf '#define GENERATED 1\n' > $@
      unit.o: unit.c generated.h
      	$(CC) -include generated.h -c unit.c -o $@
      cpp.o: unit.cpp generated.h
      	$(CXX) -include generated.h -c unit.cpp -o $@
      install: all
      	mkdir -p $(out)
      	cp generated.h unit.o cpp.o $(out)/
      MAKE
    '';
    doCheck = true;
    checkPhase = ''
      runHook preCheck
      test -s generated.h && test -s unit.o && test -s cpp.o
      # Exercise the same source twice, not merely an existing store output.
      make -B "CC=$CC" "CXX=$CXX"
      ccache_stats=$(${pkgs.ccache}/bin/ccache --print-log-stats)
      echo "$ccache_stats"
      echo "$ccache_stats" | awk '$1 == "direct_cache_hit" && $2 >= 2 { hit=1 } END { exit !hit }'
      runHook postCheck
    '';
    makeFlags = [ "out=${builtins.placeholder "out"}" ];
    postInstall = ''
      ${pkgs.ccache}/bin/ccache --show-log-stats > "$out/ccache.txt"
    '';
  }
)
