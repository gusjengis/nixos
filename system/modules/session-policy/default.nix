{ config, inputs, system, lib, ... }:
let
  pkgs = import inputs.nixpkgs-system { inherit system; };
  material = import ./materialize.nix { inherit pkgs; };
  voiceAudioSource = pkgs.runCommand "session-voice-audio" { nativeBuildInputs = [ pkgs.python3 ]; } ''
    mkdir -p "$out"
    cp ${./voice_audio.py} "$out/voice_audio.py"
    cp ${./test_voice_audio.py} "$out/test_voice_audio.py"
    PYTHONDONTWRITEBYTECODE=1 python3 "$out/test_voice_audio.py"
  '';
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
  options.sessionSchedule.voiceAudio = lib.mkEnableOption "nighttime voice-exempt stream muting instead of globally muting speakers";
  config = {
    sessionSchedule = import ./schedule.nix;
    # Both activation and minute-by-minute reconciliation go through the same
    # schedule adoption. Offline HA must not disable local enforcement.
    system.activationScripts.sessionPolicy.text = lib.mkForce "${sync}";
    systemd.services.r6a1.serviceConfig.ExecStartPre = [ sync ];
    systemd.user.services.assist-night-audio = lib.mkIf config.sessionSchedule.voiceAudio {
      description = "Mute desktop audio at night without silencing Home Assistant";
      requires = [ "pipewire-pulse.service" ];
      after = [ "pipewire-pulse.service" ];
      serviceConfig = {
        Type = "notify";
        Environment = [ "PW_DUMP=${pkgs.pipewire}/bin/pw-dump" "PW_CLI=${pkgs.pipewire}/bin/pw-cli" ];
        ExecStart = "${pkgs.python3.withPackages (p: [ p.pulsectl ])}/bin/python -u ${voiceAudioSource}/voice_audio.py";
        Restart = "on-failure";
        RestartSec = 1;
        Slice = "voice.slice";
        RuntimeDirectory = "assist-night-audio";
        RuntimeDirectoryPreserve = "restart";
        TimeoutStartSec = 8;
        TimeoutStopSec = 5;
      };
    };
  };
}
