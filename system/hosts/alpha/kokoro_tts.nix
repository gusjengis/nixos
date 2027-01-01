{ config, lib, pkgs, ... }:
let
  cfg = config.kokoroTts;
  # Preserve the existing speech-only Japanese/Chinese pronunciation adapter.
  source = ../t470/kokoro-romanize;
  packages = with pkgs.python3Packages; [ pykakasi pypinyin jaconv deprecated wrapt ];
  adapter = pkgs.runCommand "kokoro-speech-adapter" { } ''
    mkdir -p "$out"
    ${lib.concatMapStringsSep "\n" (package: ''
      cp -rL ${package}/${pkgs.python3.sitePackages}/* "$out/"
    '') packages}
    cp ${source}/romanize.py ${source}/server.py ${source}/chunking.py "$out/"
  '';
  start = pkgs.writeShellApplication {
    name = "kokoro-tts-start";
    runtimeInputs = [ pkgs.docker pkgs.tailscale pkgs.coreutils ];
    text = ''
      address="$(tailscale ip -4)"
      test -n "$address"
      exec docker run --rm --name kokoro --pull=missing \
        --cap-drop ALL --security-opt no-new-privileges \
        --publish "$address:10210:10210" \
        --mount type=bind,src=${adapter},dst=/opt/romanize,readonly \
        --env PYTHONPATH=/opt/romanize:/app \
        --env PYTHONDONTWRITEBYTECODE=1 \
        --env WRAPT_DISABLE_EXTENSIONS=true \
        --entrypoint /usr/bin/python3 \
        docker.io/nordwestt/kokoro-wyoming@sha256:5071dfe6a7c2c599c51677da698aebecdf8bd8dbab2d5345e99bb50d878a33f9 \
        /opt/romanize/server.py --voice bm_george --speed 1.2
    '';
  };
in
{
  options.kokoroTts.enable = lib.mkEnableOption "shared Kokoro speech output on Alpha";
  config = lib.mkIf cfg.enable {
    virtualisation.docker.enable = true;
    systemd.services.kokoro-tts = {
      description = "Shared Kokoro text-to-speech (George)";
      after = [ "docker.service" "tailscaled.service" "network-online.target" ];
      wants = [ "docker.service" "tailscaled.service" "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        ExecStart = lib.getExe start;
        ExecStop = "${lib.getExe pkgs.docker} stop --time 10 kokoro";
        Restart = "always";
        RestartSec = 10;
        TimeoutStopSec = 30;
      };
    };
    # Wyoming has no authentication: publish on the encrypted tailnet only.
    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ 10210 ];
  };
}
