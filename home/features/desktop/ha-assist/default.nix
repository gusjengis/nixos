{ config, lib, pkgs, ... }:
let
  cfg = config.assistSatellite;
  bridge = config.assistSpeechBridge;
  python = pkgs.python3.withPackages (p: [ p.requests ]);
  bridgePython = pkgs.python3.withPackages (p: [ p.aiohttp p.wyoming ]);
  audioPython = pkgs.python3.withPackages (p: [ p.pulsectl p.websockets ]);
  computer = pkgs.fetchurl {
    url = "https://raw.githubusercontent.com/fwartner/home-assistant-wakewords-collection/189531f347d758c632012985493b8c8a38e7cbd6/en/computer/computer_v2.tflite";
    sha256 = "1l647cccl81wxgwm82hkpqprw4lwnnl35msh7ahvgxsvjmjb67a1";
  };
  wakeManifest = pkgs.writeText "computer.json" (builtins.toJSON {
    type = "openWakeWord";
    wake_word = "Computer";
    model = "computer_v2.tflite";
    openWakeWord.probability_cutoff = cfg.threshold;
  });
  image = "ghcr.io/ohf-voice/linux-voice-assistant@sha256:122c6ebf06f7329211c17c19a79d610167e46b75335be60906277368362aa4b9";
  # Source revision embedded in the pinned image; patch barge-in and wake pre-roll.
  upstreamSource = "https://raw.githubusercontent.com/OHF-Voice/linux-voice-assistant/a9363adc83906b06fe9829e9a89f37b4922293fb/linux_voice_assistant";
  upstreamMain = pkgs.fetchurl {
    url = "${upstreamSource}/__main__.py";
    hash = "sha256-JZTZSiF90SNSYVDEzliO/DDgHOdOkzYL5ajcuZQyOrY=";
  };
  upstreamPipeline = pkgs.fetchurl {
    url = "${upstreamSource}/pipeline/standard.py";
    hash = "sha256-SVXAKaJ8xotQAG3L08JJ/qgelGm8HbQ1sn7b0zGbZ4M=";
  };
  interruptSource = pkgs.runCommand "assist-satellite-wake-interrupt" {
    nativeBuildInputs = [ pkgs.patch ];
  } ''
    mkdir -p "$out/linux_voice_assistant/pipeline"
    cp ${upstreamMain} "$out/linux_voice_assistant/__main__.py"
    cp ${upstreamPipeline} "$out/linux_voice_assistant/pipeline/standard.py"
    chmod u+w "$out/linux_voice_assistant/"{__main__.py,pipeline/standard.py}
    cd "$out"
    patch -p1 < ${./wake-interrupt.patch}
    patch -p1 < ${./wake-buffer.patch}
  '';
  startSatellite = pkgs.writeShellApplication {
    name = "assist-satellite-run";
    runtimeInputs = [ pkgs.docker pkgs.tailscale pkgs.coreutils ];
    text = ''
      state="${config.xdg.stateHome}/assist-satellite"
      mkdir -p "$state"/{configuration,downloaded,custom/openwakeword,sounds}
      chmod 700 "$state" "$state/configuration"
      install -m 644 ${computer} "$state/custom/openwakeword/computer_v2.tflite"
      install -m 644 ${wakeManifest} "$state/custom/openwakeword/computer.json"
      address="$(tailscale ip -4)"
      exec docker run --rm --name assist-satellite --pull=missing \
        --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
        --publish "$address:6053:6053" --publish 127.0.0.1:6055:6055 \
        --mount "type=bind,src=$XDG_RUNTIME_DIR/pulse,dst=/run/pulse,readonly" \
        --mount "type=bind,src=$state/configuration,dst=/app/configuration" \
        --mount "type=bind,src=$state/downloaded,dst=/app/wakewords/downloaded" \
        --mount "type=bind,src=$state/custom,dst=/app/wakewords/custom" \
        --mount "type=bind,src=$state/sounds,dst=/app/sounds/custom" \
        --mount "type=bind,src=${interruptSource}/linux_voice_assistant/__main__.py,dst=/app/linux_voice_assistant/__main__.py,readonly" \
        --mount "type=bind,src=${interruptSource}/linux_voice_assistant/pipeline/standard.py,dst=/app/linux_voice_assistant/pipeline/standard.py,readonly" \
        --env PULSE_SERVER=unix:/run/pulse/native --env PULSE_COOKIE=/tmp/pulse-cookie \
        --env 'PULSE_PROP=application.id=org.home-assistant.voice node.name=home-assistant-voice' \
        ${lib.optionalString (cfg.speaker != "") "--env PULSE_SINK=${lib.escapeShellArg cfg.speaker}"} \
        --env CLIENT_NAME=${lib.escapeShellArg cfg.name} \
        --env MAC_ADDRESS=${lib.escapeShellArg cfg.macAddress} \
        --env HOST=0.0.0.0 --env PERIPHERAL_HOST=0.0.0.0 \
        --env ENABLE_ZEROCONF=0 --env ENABLE_ENCRYPTION=1 --env LVA_COMPOSE_VERSION=2 \
        --env ENABLE_SENDSPIN_BRIDGE=0 --env AUDIO_INPUT_DEVICE=${lib.escapeShellArg cfg.microphone} \
        --env WAKE_MODEL='Internal - OWW - Alexa' --env LISTEN_DURING_WAKE_SOUND=1 \
        ${image}
    '';
  };
  client = pkgs.writeShellApplication {
    name = "ha-assist";
    runtimeInputs = [ pkgs.pipewire pkgs.mpv pkgs.libnotify ];
    runtimeEnv = {
      ASSIST_MIC = cfg.microphone;
      ASSIST_DEVICE_ID = cfg.deviceId;
      ASSIST_SATELLITE = cfg.entityId;
      ASSIST_ASR = "http://alpha:8765/transcribe";
      ASSIST_HA = "http://t470:8123";
      ASSIST_TTS = "tts.kokoro";
    };
    text = ''exec ${python}/bin/python -u ${./assist.py} "$@"'';
  };
in
{
  options = {
    assistSatellite = {
      enable = lib.mkEnableOption "native Home Assistant voice satellite (Linux Voice Assistant)";
      name = lib.mkOption { type = lib.types.str; default = "Desktop Voice Assistant"; };
      macAddress = lib.mkOption {
        type = lib.types.str;
        description = "Stable, unique locally administered MAC identity for this satellite.";
      };
      microphone = lib.mkOption { type = lib.types.str; default = "auto"; };
      speaker = lib.mkOption {
        type = lib.types.str;
        default = "";
        description = "Physical PulseAudio sink for voice output, bypassing desktop effects; empty uses the default.";
      };
      deviceId = lib.mkOption { type = lib.types.str; default = ""; };
      entityId = lib.mkOption { type = lib.types.str; default = ""; };
      threshold = lib.mkOption { type = lib.types.numbers.between 0.01 1.0; default = 0.5; };
    };
    assistSpeechBridge = {
      enable = lib.mkEnableOption "loopback Wyoming speech-to-text bridge to Alpha Parakeet";
    };
  };
  config = lib.mkMerge [
    (lib.mkIf cfg.enable {
      home.packages = [ client ];
      # QuickShell subscribes only on machines with a local satellite.
      xdg.configFile."assist-satellite/events".source = lib.getExe pkgs.websocat;
      systemd.user.slices.voice.Unit.Description = "Desktop-independent voice assistant";
      systemd.user.services.assist-satellite = {
        Unit = {
          Description = "Native Home Assistant voice satellite";
          After = [ "pipewire-pulse.service" "network-online.target" ];
          Wants = [ "pipewire-pulse.service" ];
        };
        Service = {
          Slice = "voice.slice";
          ExecStart = lib.getExe startSatellite;
          ExecStop = "${lib.getExe pkgs.docker} stop --time 10 assist-satellite";
          Restart = "on-failure";
          RestartSec = 5;
          TimeoutStopSec = 20;
        };
        Install.WantedBy = [ "default.target" ];
      };
      systemd.user.services.assist-sendspin-duck = {
        Unit = {
          Description = "Duck existing Sendspin player for satellite speech and alarms";
          After = [ "assist-satellite.service" "pipewire-pulse.service" ];
        };
        Service = {
          Slice = "voice.slice";
          Environment = [ "PYTHONPATH=${./.}" "PAPLAY=${pkgs.pulseaudio}/bin/paplay" ]
            ++ lib.optional (cfg.speaker != "") "PULSE_SINK=${cfg.speaker}";
          ExecStart = "${audioPython}/bin/python -u ${./audio_duck.py}";
          Restart = "on-failure";
          RestartSec = 3;
        };
        Install.WantedBy = [ "default.target" ];
      };
    })
    (lib.mkIf bridge.enable {
      systemd.user.services.assist-speech-bridge = {
        Unit = { Description = "Parakeet Wyoming speech-to-text bridge"; After = [ "network-online.target" ]; };
        Service = {
          ExecStart = "${bridgePython}/bin/python -u ${./speech_bridge.py}";
          Restart = "on-failure";
          RestartSec = 5;
          NoNewPrivileges = true;
          PrivateTmp = true;
        };
        Install.WantedBy = [ "default.target" ];
      };
    })
  ];
}
