{ config, lib, pkgs, repoRoot, ... }:
let
  hosts = pkgs.writeText "circadian-t470-host" ''
    t470 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBGlpEbkmAuLkd0aJkEI1NmEATmtn3PwTftd34Lv2glt
  '';
in {
  config = lib.mkIf (builtins.elem config.host.name [ "pc" "legion" "mac" "t480s" ]) {
    systemd.user.services.circadian = {
      Unit = {
        Description = "Home Assistant wallpaper and display cycle";
        PartOf = [ "graphical-session.target" ];
      };
      Service = {
        ExecStart = "${pkgs.python3}/bin/python ${repoRoot}/home/features/desktop/wallpaper/circadian.py";
        Environment = [
          "CIRCADIAN_HOSTS=${hosts}"
          "PATH=${lib.makeBinPath [ pkgs.openssh pkgs.hyprsunset ]}:%h/.nix-profile/bin:/run/current-system/sw/bin"
        ];
        Restart = "on-failure";
        RestartSec = 5;
      };
    };
  };
}
