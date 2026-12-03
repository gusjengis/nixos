{ pkgs }:
let
  native = pkgs.pkgsBuildBuild;
  buildCpu = pkgs.stdenv.buildPlatform.parsed.cpu.name;
  dispatch = native.writeShellScriptBin "bindgen" ''
    host=0
    nextTarget=0
    for arg in "$@"; do
      if (( nextTarget )); then
        case "$arg" in ${buildCpu}-*) host=1 ;; esac
        nextTarget=0
      fi
      case "$arg" in
        --target=${buildCpu}-*|-target=${buildCpu}-*) host=1 ;;
        --target|-target) nextTarget=1 ;;
      esac
    done
    if (( host )); then
      # The normal cross bindgen wrapper appends ARM libc/C++ flags even
      # when Chromium asks it to generate bindings for an x86 host tool.
      export NIX_CFLAGS_COMPILE="''${NIX_CFLAGS_COMPILE_FOR_BUILD-}"
      exec ${native.rust-bindgen}/bin/bindgen "$@"
    fi
    exec ${pkgs.buildPackages.rust-bindgen}/bin/bindgen "$@"
  '';
in
native.symlinkJoin {
  name = "chromium-cross-rust-tools";
  paths = [ dispatch pkgs.buildPackages.rustfmt ];
}
