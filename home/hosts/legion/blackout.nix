{ pkgs, repoRoot, ... }:
let
  knownHosts = pkgs.writeText "kitchen-t470-host" ''
    t470 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBGlpEbkmAuLkd0aJkEI1NmEATmtn3PwTftd34Lv2glt
  '';
  python = pkgs.python3.withPackages (ps: [ ps.paho-mqtt ]);
in {
  # Keep T470's loopback-only broker private. No LAN listener on either end.
  systemd.user.services.kitchen-mqtt = {
    Unit.Description = "Kitchen display private MQTT connection";
    Install.WantedBy = [ "default.target" ];
    Service = {
      ExecStart = "${pkgs.openssh}/bin/ssh -F /dev/null -NT -o BatchMode=yes -o IdentitiesOnly=yes -i %h/.config/secrets/ssh/fleet_ed25519 -o HostKeyAlias=t470 -o UserKnownHostsFile=${knownHosts} -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -o StreamLocalBindUnlink=yes -o ConnectTimeout=8 -o ServerAliveInterval=10 -o ServerAliveCountMax=2 -L %t/kitchen-mqtt.sock:127.0.0.1:1883 gusjengis@100.70.167.46";
      Restart = "always";
      RestartSec = 5;
    };
  };
  home.packages = [ (pkgs.writeShellScriptBin "kitchen-blackout" ''
    exec ${python}/bin/python -u "${repoRoot}/home/hosts/legion/blackout.py"
  '') ];
}
