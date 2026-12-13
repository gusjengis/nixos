{ inputs, system, lib, ... }:
let
  pkgs = import inputs.nixpkgs-system { inherit system; };
  material = import ./materialize.nix { inherit pkgs; };
  syncSource = pkgs.runCommand "session-sleep-sync" { nativeBuildInputs = [ pkgs.python3 ]; } ''
    mkdir -p "$out"
    cp ${./sync.py} "$out/sync.py"
    cp ${./test_sync.py} "$out/test_sync.py"
    PYTHONDONTWRITEBYTECODE=1 python3 "$out/test_sync.py"
  '';
  sync = pkgs.writeShellScript "session-sleep-sync" ''
    exec ${pkgs.python3}/bin/python ${syncSource}/sync.py \
      ${pkgs.python3}/bin/python ${material}/runtime.py \
      ${pkgs.util-linux}/bin/runuser -u gusjengis -- \
      ${pkgs.openssh}/bin/ssh -F /dev/null -T \
      -i /home/gusjengis/.config/secrets/ssh/fleet_ed25519 \
      -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 \
      -o ServerAliveInterval=5 -o ServerAliveCountMax=2 \
      gusjengis@t470 'sudo -n podman exec -i homeassistant python3 -'
  '';
in
{
  imports = [ "${material}/module.nix" ];
  sessionSchedule = import ./schedule.nix;
  # Both activation and minute-by-minute reconciliation go through the same
  # existing adoption gate. Offline HA must not disable local enforcement.
  system.activationScripts.sessionPolicy.text = lib.mkForce "${sync}";
  systemd.services.r6a1.serviceConfig.ExecStartPre = [ sync ];
}
