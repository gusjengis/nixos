{
  pkgs,
  inputs,
  upstream,
  dependencyPkgs ? pkgs,
}:
let
  source = inputs.strata-source;
  manifest = builtins.fromTOML (builtins.readFile "${source}/Cargo.toml");
in
pkgs.buildCache.rust (
  upstream.overrideAttrs (old: {
    version = manifest.package.version;
    src = source;
    patches = (old.patches or [ ]) ++ [
      ./finder-toolbar.patch
      ./wallpaper-tint.patch
      ./desktop-affinity.patch
    ];
    cargoDeps = dependencyPkgs.rustPlatform.importCargoLock {
      lockFile = "${source}/Cargo.lock";
    };
    postPatch = ''
      cp ${./wallpaper-tint.rs} src/ui/wallpaper_tint.rs
      substituteInPlace src/finder.css src/ui/compositor_glass.rs \
        --replace-fail '@finder_content' 'var(--finder-content, @finder_content)'
      substituteInPlace src/finder.css \
        --replace-fail 'background-color: #303030;' 'background-color: var(--finder-footer, #303030);'
    '';
    STRATA_BUILD_COMMIT = source.rev;
    STRATA_UPDATER = "disabled";
    STRATA_TRUSTED_COMMAND_PATH = dependencyPkgs.lib.makeBinPath [
      dependencyPkgs.bubblewrap
      dependencyPkgs.ffmpeg
      dependencyPkgs.ffmpegthumbnailer
      dependencyPkgs.imagemagick
      dependencyPkgs.libraw
      dependencyPkgs.squashfsTools
      dependencyPkgs.util-linux
      dependencyPkgs.coreutils
      dependencyPkgs.fontconfig
      dependencyPkgs.xdg-utils
    ];
  })
)
