{ config, lib, pkgs, ... }:
let
  cfg = config.voiceSupport;
  start = pkgs.writeShellApplication {
    name = "voice-support-start";
    runtimeInputs = [ pkgs.docker pkgs.tailscale pkgs.coreutils ];
    text = ''
      address="$(tailscale ip -4)"
      test -n "$address"
      exec docker run --rm --name voice-support --pull=missing \
        --user 3000:3000 --cap-drop ALL --security-opt no-new-privileges \
        --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
        --publish "$address:10900:10900" \
        --publish 127.0.0.1:10901:8099 \
        --mount type=bind,src=${cfg.dataDir},dst=/data \
        ${cfg.image} --ui-port 8099
    '';
  };
in
{
  options.voiceSupport = {
    enable = lib.mkEnableOption "shared Home Assistant wake verification and arbitration";
    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/voice-support";
      description = "Persistent model cache and settings; wake debug recording stays opt-in.";
    };
    image = lib.mkOption {
      type = lib.types.str;
      default = "ghcr.io/ohf-voice/app-voice-support-standalone:0.4.0@sha256:58c9cd2f45862dbfd705d9c54322ed204ff179846d3a43600b481c5fbfad3f96";
      description = "Immutable amd64 standalone Voice Support image; no Supervisor or GPU needed.";
    };
  };
  config = lib.mkIf cfg.enable {
    virtualisation.docker.enable = true;
    systemd.tmpfiles.rules = [ "d ${cfg.dataDir} 0700 3000 3000 -" ];
    systemd.services.voice-support = {
      description = "Shared Home Assistant Voice Support";
      after = [ "docker.service" "tailscaled.service" "network-online.target" ];
      wants = [ "docker.service" "tailscaled.service" "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        ExecStart = lib.getExe start;
        ExecStop = "${lib.getExe pkgs.docker} stop --time 10 voice-support";
        Restart = "always";
        RestartSec = 10;
        TimeoutStopSec = 30;
      };
    };
    # Docker publishes only on the Tailscale IP. No LAN/public firewall opening.
    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ 10900 ];
  };
}
