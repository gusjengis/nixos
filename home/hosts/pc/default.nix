# Main desktop.
{ pkgs, ... }:
{
  imports = [ ../../features/desktop/ha-assist ];

  laptop.enable = false;

  gaming.enable = true;
  bambu.enable = true;
  windowsVm.enable = true;
  mediaEditing.enable = true;

  home.packages = [
    pkgs.easyeffects
    pkgs.arduino
    pkgs.android-studio
    (pkgs.callPackage ../../features/applications/insta360-link/package.nix { })
  ];
}
