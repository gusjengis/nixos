{
  pkgs,
  hyprland,
  sunFallbackLocation ? "47.25,-122.44",
}:
pkgs.buildCache.rust (
  pkgs.rustPlatform.buildRustPackage {
    pname = "wallpaperctl";
    version = "0.1.0";
    src = pkgs.lib.fileset.toSource {
      root = ./.;
      fileset = pkgs.lib.fileset.unions [
        ./Cargo.toml
        ./Cargo.lock
        ./src
      ];
    };
    cargoLock.lockFile = ./Cargo.lock;
    nativeBuildInputs = [ pkgs.makeWrapper ];
    postFixup = ''
      wrapProgram $out/bin/wallpaperctl \
        --prefix PATH : ${
          pkgs.lib.makeBinPath [
            hyprland
            pkgs.hyprpaper
            pkgs.imagemagick
          ]
        } \
        --set-default WALLPAPER_FALLBACK_LOCATION ${sunFallbackLocation}
    '';
  }
)
