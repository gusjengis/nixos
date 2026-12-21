{ config, pkgs, repoRoot, ... }:
let
  directory = "${repoRoot}/home/hosts/pc/office-display";
  python = pkgs.python3.withPackages (ps: [ ps.paho-mqtt ]);
  knownHosts = pkgs.writeText "office-t470-host" ''
    t470 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBGlpEbkmAuLkd0aJkEI1NmEATmtn3PwTftd34Lv2glt
  '';
in {
  home.packages = [
    (pkgs.writeShellScriptBin "office-display" ''
      exec ${python}/bin/python -u "${directory}/controller.py" "$@"
    '')
  ];
  xdg.configFile."office-display".source = config.lib.file.mkOutOfStoreSymlink directory;

  # Match Legion: broker remains loopback-only, reached over the private tailnet.
  systemd.user.services.office-mqtt = {
    Unit.Description = "Office display private MQTT connection";
    Install.WantedBy = [ "default.target" ];
    Service = {
      ExecStart = "${pkgs.openssh}/bin/ssh -F /dev/null -NT -o BatchMode=yes -o IdentitiesOnly=yes -i %h/.config/secrets/ssh/fleet_ed25519 -o HostKeyAlias=t470 -o UserKnownHostsFile=${knownHosts} -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -o StreamLocalBindUnlink=yes -o ConnectTimeout=8 -o ServerAliveInterval=10 -o ServerAliveCountMax=2 -L %t/office-mqtt.sock:127.0.0.1:1883 gusjengis@100.70.167.46";
      Restart = "always";
      RestartSec = 5;
    };
  };
  systemd.user.services.office-display = {
    Unit = {
      Description = "Office OLED black overlay and idle/presence arbitration";
      After = [ "graphical-session.target" "office-mqtt.service" ];
      Wants = [ "office-mqtt.service" ];
      PartOf = [ "graphical-session.target" ];
    };
    Service = {
      ExecStart = "${pkgs.quickshell}/bin/qs -p ${directory}/shell.qml";
      ExecStopPost = "${pkgs.fleetHyprlandPackages.hyprland}/bin/hyprctl eval 'hl.config({cursor={invisible=false}})'";
      Environment = "PATH=${config.home.profileDirectory}/bin:/run/current-system/sw/bin";
      Restart = "always";
      RestartSec = 2;
    };
    Install.WantedBy = [ "graphical-session.target" ];
  };
  systemd.user.services.office-hypridle = {
    Unit = {
      Description = "Office display hypridle (normal media inhibition)";
      After = [ "graphical-session.target" "office-display.service" ];
      Wants = [ "office-display.service" ];
      PartOf = [ "graphical-session.target" ];
    };
    Service = {
      ExecStart = "${pkgs.hypridle}/bin/hypridle -c ${directory}/hypridle.conf";
      Environment = "PATH=${config.home.profileDirectory}/bin:/run/current-system/sw/bin";
      Restart = "always";
      RestartSec = 2;
    };
    Install.WantedBy = [ "graphical-session.target" ];
  };
}
