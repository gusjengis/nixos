{ inputs }:
let
  # Use each project's pinned dependency set, but run its compiler/build tools
  # on x86_64. Never select inputs.*.packages.aarch64-linux here: that silently
  # reinstates emulated ARM compilation.
  mkCross =
    nixpkgs: overlays:
    import nixpkgs {
      localSystem = "x86_64-linux";
      crossSystem = "aarch64-unknown-linux-gnu";
      config.allowUnfree = true;
      overlays = overlays ++ [
        (final: prev: {
          buildCache = import ./build-cache.nix { pkgs = final; };
          hyprpaper = if final.stdenv.buildPlatform.canExecute final.stdenv.hostPlatform
          then prev.hyprpaper
          else final.buildCache.cmake (prev.hyprpaper.overrideAttrs (old: {
            buildInputs = (old.buildInputs or [ ]) ++ [ final.hyprwire ];
            postPatch = (old.postPatch or "") + ''
              substituteInPlace CMakeLists.txt \
                --replace-fail 'pkg_get_variable(WAYLAND_SCANNER_PKGDATA_DIR wayland-scanner pkgdatadir)' \
                  'set(WAYLAND_SCANNER_PKGDATA_DIR "${final.buildPackages.wayland-scanner}/share/wayland")'
            '';
          }));
          hyprtoolkit = if final.stdenv.buildPlatform.canExecute final.stdenv.hostPlatform
          then prev.hyprtoolkit
          else final.buildCache.cmake (prev.hyprtoolkit.overrideAttrs (old: {
            postPatch = (old.postPatch or "") + ''
              substituteInPlace CMakeLists.txt \
                --replace-fail 'pkg_get_variable(WAYLAND_SCANNER_PKGDATA_DIR wayland-scanner pkgdatadir)' \
                  'set(WAYLAND_SCANNER_PKGDATA_DIR "${final.buildPackages.wayland-scanner}/share/wayland")'
            '';
          }));
          pythonPackagesExtensions = (prev.pythonPackagesExtensions or [ ]) ++ final.lib.optionals
            (toString nixpkgs == toString inputs.nixpkgs) [
            (_: pyPrev: {
              dbus-python = if pyPrev.dbus-python.stdenv.buildPlatform.canExecute pyPrev.dbus-python.stdenv.hostPlatform
              then pyPrev.dbus-python.overrideAttrs (old: {
                # pygobject's preConfigure hook queries g-ir-scanner even in
                # this native build-tool closure. Keep checks; supply the tool.
                nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [
                  final.buildPackages.gobject-introspection
                ];
              })
              else pyPrev.dbus-python;
            })
          ];
        })
      ];
    };
  pkgs = mkCross inputs.nixpkgs [ ];
  hyprPkgs = mkCross inputs.hyprland.inputs.nixpkgs [
    inputs.hyprland.overlays.hyprland-packages
    inputs.hyprland.overlays.hyprland-extras
  ];
  hyprland = hyprPkgs.buildCache.cmake (
    hyprPkgs.hyprland.overrideAttrs (old: {
      patches = (old.patches or [ ]) ++ [
        ../features/desktop/hyprland/tearing-start.patch
        ../features/desktop/hyprland/portable-layer-render.patch
        ../features/desktop/hyprland/portable-pass-render.patch
      ];
    })
  );
  pickerPkgs = mkCross inputs.hyprpicker.inputs.nixpkgs [
    inputs.hyprpicker.overlays.hyprpicker-with-deps
  ];
  strataPkgs = mkCross inputs.strata.inputs.nixpkgs [ ];
  vicinaePkgs = mkCross inputs.vicinae.inputs.nixpkgs [
    inputs.vicinae.inputs.numen.overlays.default
    (final: prev:
    let
      build = final.buildPackages;
      # Upstream's nested native build inherits the ARM compiler environment.
      # Build only its small generator with an explicit native stdenv instead.
      highlightingIndexer = build.stdenv.mkDerivation {
        pname = "katehighlightingindexer";
        inherit (prev.kdePackages.syntax-highlighting) version src;
        nativeBuildInputs = [
          build.cmake
          build.ninja
          build.perl
          build.kdePackages.extra-cmake-modules
          build.qt6.qttools
        ];
        buildInputs = [ build.qt6.qtbase ];
        cmakeFlags = [ "-DKSYNTAXHIGHLIGHTING_USE_GUI=OFF" "-DBUILD_TESTING=OFF" ];
        dontWrapQtApps = true;
        buildPhase = ''
          runHook preBuild
          cmake --build . --target katehighlightingindexer --parallel "$NIX_BUILD_CORES"
          runHook postBuild
        '';
        installPhase = ''
          runHook preInstall
          install -Dm755 bin/katehighlightingindexer "$out/bin/katehighlightingindexer"
          runHook postInstall
        '';
        requiredSystemFeatures = [ "fleet-compile" ];
      };
    in {
      qt6 = if final.stdenv.buildPlatform.canExecute final.stdenv.hostPlatform
      then prev.qt6
      else prev.qt6.overrideScope (_: qtPrev: {
        qtdeclarative = final.buildCache.cmake (qtPrev.qtdeclarative.overrideAttrs (old: {
          # nixpkgs points this at Qt6ShaderTools, not Qt6ShaderToolsTools.
          # Qt then silently omits Quick because native qsb cannot be found.
          cmakeFlags = builtins.filter
            (flag: !final.lib.hasPrefix "-DQt6ShaderToolsTools_DIR=" flag)
            (old.cmakeFlags or [ ]) ++ [
              "-DQt6ShaderToolsTools_DIR=${build.qt6.qtshadertools}/lib/cmake/Qt6ShaderToolsTools"
              "-DQt6QuickTools_DIR=${build.qt6.qtdeclarative}/lib/cmake/Qt6QuickTools"
              "-DFEATURE_quick=ON"
            ];
        }));
      });
      kdePackages = prev.kdePackages.overrideScope (_: kdePrev: {
        qtkeychain = kdePrev.qtkeychain.overrideAttrs (old: {
          # Translation generators execute on the build platform, not ARM.
          cmakeFlags = (old.cmakeFlags or [ ]) ++ [
            "-DQt6LinguistTools_DIR=${final.buildPackages.qt6.qttools}/lib/cmake/Qt6LinguistTools"
          ];
        });
        syntax-highlighting = (kdePrev.syntax-highlighting.override {
          # Tools and their CMake configs live in out. The native dev output
          # propagates x86 Qt libraries and collides with the ARM Qt setup.
          # Keep the mismatch guard; expose only the host tool output.
          qttools = final.buildPackages.qt6.qttools.out;
        }).overrideAttrs (old: {
          cmakeFlags = (old.cmakeFlags or [ ]) ++ [
            "-DQt6QmlTools_DIR=${final.buildPackages.qt6.qtdeclarative}/lib/cmake/Qt6QmlTools"
            "-DQt6QuickTools_DIR=${final.buildPackages.qt6.qtdeclarative}/lib/cmake/Qt6QuickTools"
            "-DKATEHIGHLIGHTINGINDEXER_EXECUTABLE=${highlightingIndexer}/bin/katehighlightingindexer"
          ];
        });
        layer-shell-qt = kdePrev.layer-shell-qt.overrideAttrs (old: {
          # Qt's ARM Qml package requires native code generators at configure
          # time; QT_HOST_PATH points only at qtbase, not qtdeclarative.
          cmakeFlags = (old.cmakeFlags or [ ]) ++ [
            "-DQt6QmlTools_DIR=${final.buildPackages.qt6.qtdeclarative}/lib/cmake/Qt6QmlTools"
            "-DQt6QuickTools_DIR=${final.buildPackages.qt6.qtdeclarative}/lib/cmake/Qt6QuickTools"
          ];
        });
      });
    })
  ];
  opencodePkgs = mkCross inputs.opencode-v2.inputs.nixpkgs [ ];
  legacyPkgs = mkCross inputs.opencode.inputs.nixpkgs [ ];
  vicinae =
    remoteOnly:
    import ../features/desktop/vicinae/package.nix {
      pkgs = vicinaePkgs;
      inherit remoteOnly;
      upstream = (vicinaePkgs.callPackage "${inputs.vicinae}/nix/vicinae.nix" {
        numen = vicinaePkgs.numen.override {
          withRepl = false;
          # stdenv skips cross checks and their nativeCheckInputs, but numen
          # computes BUILD_TESTS from this argument before that adjustment.
          # Keep CMake consistent; do not require host Catch2 for an ARM lib.
          doCheck = false;
        };
      }).overrideAttrs (old: {
        nativeBuildInputs = map (input:
          if (input.pname or "") == "qttools"
          then vicinaePkgs.buildPackages.qt6.qttools.out
          else input
        ) old.nativeBuildInputs;
        cmakeFlags = (old.cmakeFlags or [ ]) ++ [
          "-DQt6QmlTools_DIR=${vicinaePkgs.buildPackages.qt6.qtdeclarative}/lib/cmake/Qt6QmlTools"
          "-DQt6QuickTools_DIR=${vicinaePkgs.buildPackages.qt6.qtdeclarative}/lib/cmake/Qt6QuickTools"
          "-DQt6LinguistTools_DIR=${vicinaePkgs.buildPackages.qt6.qttools}/lib/cmake/Qt6LinguistTools"
          "-DQt6ShaderToolsTools_DIR=${vicinaePkgs.buildPackages.qt6.qtshadertools}/lib/cmake/Qt6ShaderToolsTools"
        ];
      });
    };
in
{
  chromium = import ../features/applications/chromium/package.nix { inherit pkgs; };
  tmux = import ../features/terminal/tmux/package.nix { inherit pkgs; };
  inherit hyprland;
  hyprglass = hyprPkgs.buildCache.make (
    hyprPkgs.callPackage ../features/desktop/hyprland/glass/package.nix {
      pkgs = hyprPkgs;
      inherit hyprland;
    }
  );
  borders = hyprPkgs.buildCache.cmake (
    hyprPkgs.callPackage ../features/desktop/hyprland/borders.nix { inherit hyprland; }
  );
  hyprpicker = pickerPkgs.buildCache.cmake (pickerPkgs.hyprpicker.overrideAttrs (old: {
    postPatch = (old.postPatch or "") + ''
      substituteInPlace CMakeLists.txt \
        --replace-fail 'hyprwayland-scanner>=0.4.0)' ')' \
        --replace-fail 'find_package(PkgConfig REQUIRED)' \
          'find_package(hyprwayland-scanner 0.4.0 REQUIRED)
      find_package(PkgConfig REQUIRED)' \
        --replace-fail 'pkg_get_variable(WAYLAND_SCANNER_DIR wayland-scanner pkgdatadir)' \
          'set(WAYLAND_SCANNER_DIR "${pickerPkgs.buildPackages.wayland-scanner}/share/wayland")'
    '';
  }));
  strata = import ../features/desktop/strata/package.nix {
    pkgs = strataPkgs;
    inherit inputs;
    upstream = strataPkgs.callPackage "${inputs.strata}/package.nix" { };
  };
  vicinae = vicinae false;
  vicinae-remote = vicinae true;
  freerdp = import ../features/remote/windows-vm/package.nix { inherit pkgs; };
  rjmatrix = import ../features/terminal/rjmatrix/package.nix { inherit pkgs inputs; };
  wallpaperctl = import ../features/desktop/wallpaper/package.nix { inherit pkgs hyprland; };
  opencode-legacy = (import ../features/agents/opencode/legacy-package.nix {
    upstream = legacyPkgs.callPackage "${inputs.opencode}/nix/opencode.nix" {
      node_modules = legacyPkgs.callPackage "${inputs.opencode}/nix/node_modules.nix" {
        rev = inputs.opencode.shortRev;
      };
    };
  }).overrideAttrs (old: {
    # The ARM dependency tree supplies modules embedded in the target binary,
    # but Vite/Rollup and other build tools execute on x86. Merge missing host
    # packages and links without replacing any target modules. Reuse the
    # upstream native fixed-output tree instead of changing its locked hash.
    postConfigure = (old.postConfigure or "") + ''
      chmod -R u+w node_modules packages/*/node_modules
      cp -R --update=none ${inputs.opencode.packages.x86_64-linux.default.node_modules}/. .
      patchShebangs node_modules packages/*/node_modules
    '';
    postPatch = old.postPatch + ''
      substituteInPlace packages/opencode/script/build.ts \
        --replace-fail 'item.arch !== process.arch' 'item.arch !== "arm64"' \
        --replace-fail 'target: name.replace(pkg.name, "bun") as any,' \
          'target: name.replace(pkg.name, "bun") as any, executablePath: "${inputs.opencode.inputs.nixpkgs.legacyPackages.aarch64-linux.bun}/bin/bun",'
    '';
    requiredSystemFeatures = [ "fleet-compile" ];
  });
  opencode = (import ../features/agents/opencode/v2/package.nix {
    opencode = inputs.opencode-v2;
    system = "aarch64-linux";
    pkgs = opencodePkgs;
  }).overrideAttrs (old: {
    env = (old.env or { }) // {
      OPENCODE_TARGET = "linux-arm64";
      BUN_COMPILE_EXECUTABLE = "${inputs.opencode-v2.inputs.nixpkgs.legacyPackages.aarch64-linux.bun}/bin/bun";
    };
    postConfigure = (old.postConfigure or "") + ''
      chmod -R u+w node_modules packages/*/node_modules
      cp -R --update=none ${(import ../features/agents/opencode/v2/package.nix {
        opencode = inputs.opencode-v2;
        system = "x86_64-linux";
      }).node_modules}/. .
      patchShebangs node_modules packages/*/node_modules
    '';
    postPatch = old.postPatch + ''
      substituteInPlace packages/cli/script/build.ts \
        --replace-fail 'const release = process.env.BUN_COMPILE_RELEASE' \
          'if (process.env.BUN_COMPILE_EXECUTABLE) return process.env.BUN_COMPILE_EXECUTABLE; const release = process.env.BUN_COMPILE_RELEASE'
    '';
    requiredSystemFeatures = [ "fleet-compile" ];
  });
}
