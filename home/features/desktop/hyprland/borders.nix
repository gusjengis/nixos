{ pkgs, hyprland }:

pkgs.hyprlandPlugins.mkHyprlandPlugin {
  pluginName = "borders-plus-plus";
  version = "2026-12-19";
  inherit hyprland;
  src = (pkgs.fetchzip {
    url = "https://github.com/hyprwm/hyprland-plugins/archive/530e56f22efdf6aecb71693af49d250524a8cdf3.tar.gz";
    hash = "sha256-ehi8A4iDuxBJs3G8zwIRvY9o/jE2Gr4xT2SD0bMZoPk=";
  }) + "/borders-plus-plus";
  patches = [ ./borders-context-alpha.patch ];
  nativeBuildInputs = [ pkgs.cmake ];
  meta.license = pkgs.lib.licenses.bsd3;
}
