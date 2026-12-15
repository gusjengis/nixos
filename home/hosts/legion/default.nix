{ config, lib, pkgs, repoRoot, ... }:
let
  desktop = ../../features/desktop;
  display = "${repoRoot}/home/hosts/legion";
  inherit (pkgs.fleetHyprlandPackages) hyprland;
  wallpaper = pkgs.fleetBuilds.select "wallpaperctl" (import (desktop + "/wallpaper/package.nix") { inherit pkgs hyprland; });
in
{
  imports = [ ./blackout.nix ];
  laptop.enable = false;
  desktopEnv.enable = false;
  desktopContexts.enable = false;
  personalDesktop.enable = false;
  dev.enable = false;
  gaming.enable = false;
  bambu.enable = false;
  windowsVm.enable = false;

  programs.chromium.extensions = lib.mkForce [ ];
  home.sessionVariables.LD_LIBRARY_PATH = "/run/opengl-driver/lib";
  home.packages = [
    hyprland pkgs.hyprpaper pkgs.quickshell wallpaper pkgs.font-awesome
    (pkgs.callPackage ../../packages/sf-pro.nix { })
    (pkgs.writeShellApplication {
      name = "session-env-sync";
      runtimeInputs = [ pkgs.dbus ];
      text = builtins.readFile (desktop + "/hyprland/session-env-sync.sh");
    })
  ];
  xdg.dataFile."quickshell/clock.frag.qsb".source = pkgs.runCommand "legion-clock.frag.qsb" {
    nativeBuildInputs = [ pkgs.qt6.qtshadertools ];
  } ''
    qsb --qt6 -o "$out" ${./quickshell/clock.frag}
  '';
  xdg.configFile."hypr".source = config.lib.file.mkOutOfStoreSymlink "${display}/hypr";
  xdg.configFile."quickshell".source = config.lib.file.mkOutOfStoreSymlink "${display}/quickshell";

  programs.bash.initExtra = lib.mkBefore ''
    if [[ -z $WAYLAND_DISPLAY && -z $TMUX && $(tty) == /dev/tty1 ]]; then
      export HYPRLAND_NO_RT=1
      finish-boot-splash --prepare
      exec start-hyprland
    fi
  '';
}
