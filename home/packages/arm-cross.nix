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
        (final: _: {
          buildCache = import ./build-cache.nix { pkgs = final; };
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
      patches = (old.patches or [ ]) ++ [ ../features/desktop/hyprland/portable-layer-render.patch ];
    })
  );
  pickerPkgs = mkCross inputs.hyprpicker.inputs.nixpkgs [
    inputs.hyprpicker.overlays.hyprpicker-with-deps
  ];
  strataPkgs = mkCross inputs.strata.inputs.nixpkgs [ ];
  vicinaePkgs = mkCross inputs.vicinae.inputs.nixpkgs [
    inputs.vicinae.inputs.numen.overlays.default
  ];
  opencodePkgs = mkCross inputs.opencode-v2.inputs.nixpkgs [ ];
  legacyPkgs = mkCross inputs.opencode.inputs.nixpkgs [ ];
  vicinae =
    remoteOnly:
    import ../features/desktop/vicinae/package.nix {
      pkgs = vicinaePkgs;
      inherit remoteOnly;
      upstream = vicinaePkgs.callPackage "${inputs.vicinae}/nix/vicinae.nix" {
        numen = vicinaePkgs.numen.override { withRepl = false; };
      };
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
  hyprpicker = pickerPkgs.buildCache.cmake pickerPkgs.hyprpicker;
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
    postPatch = old.postPatch + ''
      substituteInPlace packages/cli/script/build.ts \
        --replace-fail 'const release = process.env.BUN_COMPILE_RELEASE' \
          'if (process.env.BUN_COMPILE_EXECUTABLE) return process.env.BUN_COMPILE_EXECUTABLE; const release = process.env.BUN_COMPILE_RELEASE'
    '';
    requiredSystemFeatures = [ "fleet-compile" ];
  });
}
