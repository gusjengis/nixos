{ pkgs }:

let
  # Unrelated repository edits must not invalidate an hours-long browser build.
  sourceFile = name: builtins.path { path = ./. + "/${name}"; inherit name; };
in
# Patch the browser derivation inside Chromium's scope, before the Widevine
# copy and launcher are constructed. Patching the outer package only changes
# the launcher and never rebuilds Chromium itself.
pkgs.chromium.override {
  enableWideVine = true;
  newScope = scope: pkgs.newScope (scope // {
    mkChromiumDerivation = build:
      pkgs.buildCache.chromium ((scope.mkChromiumDerivation (base:
        let attrs = if builtins.isFunction build then build base else build;
        in attrs // {
          # common.nix embeds GN flags in configurePhase before mkDerivation;
          # overrideAttrs.gnFlags cannot change those already-rendered commands.
          gnFlags = (attrs.gnFlags or { }) // {
            cc_wrapper = "${pkgs.buildPackages.ccache}/bin/ccache";
          } // pkgs.lib.optionalAttrs (!pkgs.stdenv.buildPlatform.canExecute pkgs.stdenv.hostPlatform) {
            rust_bindgen_root = "${import ./cross-bindgen.nix { inherit pkgs; }}";
          };
        })).overrideAttrs (old: {
        patches = (old.patches or [ ]) ++ [
          (sourceFile "macos-theme.patch")
          (sourceFile "quickshell-menu.patch")
          (sourceFile "page-context-menu.patch")
          (sourceFile "macos-titlecase.patch")
          (sourceFile "macos-native-provider.patch")
        ];
        postPatch = (old.postPatch or "") + ''
          cp ${sourceFile "menu_runner_impl_quickshell.h"} ui/views/controls/menu/menu_runner_impl_quickshell.h
          cp ${sourceFile "menu_runner_impl_quickshell.cc"} ui/views/controls/menu/menu_runner_impl_quickshell.cc
          cp ${sourceFile "native_chrome_color_mixer_macos_port.cc"} chrome/browser/ui/color/mac/native_chrome_color_mixer_mac.cc
          cp ${sourceFile "macos_palette.inc"} chrome/browser/ui/color/macos_palette.inc
        '' + pkgs.lib.optionalString (!pkgs.stdenv.buildPlatform.canExecute pkgs.stdenv.hostPlatform) ''
          # Dawn compiles and runs a Go source generator on the build host.
          # Confine native compiler settings to that action, not the browser.
          mv third_party/dawn/tools/generate-sources-gn.py third_party/dawn/tools/generate-sources-gn-host.py
          cat > third_party/dawn/tools/generate-sources-gn.py <<'PY'
          import os
          import pathlib
          import sys
          env = os.environ.copy()
          env.update(CC="${pkgs.pkgsBuildBuild.stdenv.cc}/bin/cc", CXX="${pkgs.pkgsBuildBuild.stdenv.cc}/bin/c++", CGO_ENABLED="1")
          for key in ("NIX_CFLAGS_COMPILE", "NIX_LDFLAGS"):
              env[key] = env.get(key + "_FOR_BUILD", "")
          script = pathlib.Path(__file__).with_name("generate-sources-gn-host.py")
          os.execve(sys.executable, [sys.executable, str(script), *sys.argv[1:]], env)
          PY
        '';
        # Compile the bridge first so an API mismatch fails before the long
        # browser build, rather than near its end.
        preBuild = (old.preBuild or "") + ''
          ninja -C out/Release -j$NIX_BUILD_CORES obj/chrome/browser/ui/color/mixers/native_chrome_color_mixer_mac.o
          ninja -C out/Release -j$NIX_BUILD_CORES obj/ui/views/views/menu_runner_impl_quickshell.o
        '';
      }));
  });
}
