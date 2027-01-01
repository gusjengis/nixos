{ config, lib, pkgs, ... }:
let
  cfg = config.gladosTts;
  binary = pkgs.fetchurl {
    url = "https://github.com/R2D2FISH/glados-tts/releases/download/v2.0.0-preview.1/glados-wyoming-x86_64-linux";
    sha256 = "290b3b7cc215fc5b53d13c0beea15bbb488de068d9edfc5e64b548b8065dcb51";
  };
  engine = pkgs.runCommand "glados-wyoming-2.0.0-preview.1" { } ''
    install -Dm755 ${binary} "$out/bin/glados-wyoming"
  '';
  python = pkgs.python3.withPackages (p: [
    p.wyoming p.sentence-stream p.pykakasi p.pypinyin
  ]);
  adapter = pkgs.runCommand "glados-speech-adapter" { } ''
    mkdir -p "$out"
    cp ${./glados-tts/server.py} "$out/server.py"
    cp ${../t470/kokoro-romanize/romanize.py} "$out/romanize.py"
  '';
  start = pkgs.writeShellApplication {
    name = "glados-tts-start";
    runtimeInputs = [ pkgs.tailscale pkgs.coreutils ];
    text = ''
      address="$(tailscale ip -4)"
      test -n "$address"
      exec ${python}/bin/python -B ${adapter}/server.py --host "$address"
    '';
  };
  hardening = {
    DynamicUser = true;
    NoNewPrivileges = true;
    ProtectSystem = "strict";
    ProtectHome = true;
    PrivateTmp = true;
    PrivateDevices = true;
    ProtectKernelTunables = true;
    ProtectKernelModules = true;
    ProtectControlGroups = true;
    RestrictAddressFamilies = [ "AF_INET" "AF_INET6" "AF_UNIX" ];
    LockPersonality = true;
    Restart = "on-failure";
    RestartSec = 5;
  };
in
{
  options.gladosTts.enable = lib.mkEnableOption "voice-only GLaDOS TTS trial on Alpha";
  config = lib.mkIf cfg.enable {
    systemd.services.glados-tts-engine = {
      description = "GLaDOS voice-only synthesis engine";
      after = [ "network.target" ];
      serviceConfig = hardening // {
        ExecStart = "${engine}/bin/glados-wyoming --uri tcp://127.0.0.1:10212 --preset deadpan";
        # Preview AVX2 kernels have limited real-hardware validation.
        Environment = "GLADOS_KERNEL=avx";
        MemoryDenyWriteExecute = true;
      };
    };
    systemd.services.glados-tts = {
      description = "GLaDOS Wyoming TTS with existing speech pronunciation";
      after = [ "glados-tts-engine.service" "tailscaled.service" "network-online.target" ];
      requires = [ "glados-tts-engine.service" ];
      wants = [ "tailscaled.service" "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = hardening // {
        ExecStart = lib.getExe start;
      };
    };
    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ 10211 ];
  };
}
