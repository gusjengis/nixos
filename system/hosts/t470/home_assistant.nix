{
  config,
  pkgs,
  lib,
  inputs,
  ...
}:

let
  # Vendor pure-Python dictionaries/libraries for the image's Python 3.12.
  # No runtime pip installs or network access. wrapt uses its Python fallback.
  romanizePackages = with pkgs.python3Packages; [ pykakasi pypinyin jaconv deprecated wrapt ];
  romanize = pkgs.runCommand "kokoro-romanize" { } ''
    mkdir -p "$out"
    ${lib.concatMapStringsSep "\n" (package: ''
      cp -rL ${package}/${pkgs.python3.sitePackages}/* "$out/"
    '') romanizePackages}
    cp ${./kokoro-romanize/romanize.py} "$out/romanize.py"
    cp ${./kokoro-romanize/server.py} "$out/server.py"
  '';
  voiceSources = {
    "components/conversation/chat_log.py" = "bec3451f19ff659a7fac90656e6784115e22686854ca607f1d9795c399029773";
    "components/assist_pipeline/run.py" = "0d5d3c777e5cf5e521c8fe0f46c623ff5b2f276dada2c3f37bf0141400aebb06";
    "components/media_player/llm.py" = "c78028f5704c1f5c500f5e444e9b1d5bc61043a983b97ca664ca4d1310d08615";
    "components/assist_pipeline/default_pipeline.py" = "9d5e0a0b5c59679f9c67f560c65117e5939f6dfeb0eca6b3ec82e4c31bda1fb1";
    "components/conversation/agent_manager.py" = "c34eeb112b0f2008129dd4a2e1ab5f1ebff8333df56f0e681a3eeba059aa8f72";
    "components/media_player/intent.py" = "5537b5dc7c587e078e46c51d248f71c54f890baebbc080c83e7cf6251c3b0a76";
    "helpers/intent.py" = "ab7e54893c1d68da0171c66653f0f59137e5910e1c0cb80d65cb2fa3be50098d";
  };
  voiceFiles = builtins.attrNames voiceSources;
  voice = pkgs.runCommand "ha-voice-confirm" { nativeBuildInputs = [ pkgs.patch ]; } ''
    mkdir -p "$out"
    cd "$out"
    ${lib.concatMapStringsSep "\n" (file: let
      source = pkgs.fetchurl {
        url = "https://raw.githubusercontent.com/home-assistant/core/2026.12.2/homeassistant/${file}";
        sha256 = voiceSources.${file};
      };
    in ''install -Dm644 ${source} ${file}'') voiceFiles}
    patch -p0 --fuzz=0 < ${./voice-confirm/confirm.patch}
    patch -p0 --fuzz=0 < ${./assistant-dashboard/telemetry.patch}
    cat ${./ha-music-search/saved_mix.py} >> components/media_player/llm.py
    cp ${./voice-confirm/voice_confirm.py} voice_confirm.py
  '';
  # Match the immutable HA image below; upgrading requires rebasing this patch.
  musicBrowserSource = pkgs.fetchurl {
    url = "https://raw.githubusercontent.com/home-assistant/core/2026.12.2/homeassistant/components/music_assistant/media_browser.py";
    sha256 = "8015e571b20214956ee9ac124513f76b556b0ed6cfa7976d6742938eadf7a79b";
  };
  musicBrowser = pkgs.runCommand "ha-music-library-first" {
    nativeBuildInputs = [ pkgs.patch ];
  } ''
    mkdir -p "$out"
    cp ${musicBrowserSource} "$out/media_browser.py"
    chmod u+w "$out/media_browser.py"
    patch --fuzz=0 "$out/media_browser.py" ${./ha-music-search/library-first.patch}
  '';
in
{
  options = {
    homeAssistant.enable = lib.mkEnableOption "enables hyprland";
  };

  config = lib.mkIf config.homeAssistant.enable {
    virtualisation.oci-containers = {
      backend = "podman";
      containers.kokoro = {
        # Models and voice embeddings are bundled; no cloud/downloads at runtime.
        image = "docker.io/nordwestt/kokoro-wyoming@sha256:5071dfe6a7c2c599c51677da698aebecdf8bd8dbab2d5345e99bb50d878a33f9";
        ports = [ "127.0.0.1:10210:10210" ];
        volumes = [ "${romanize}:/opt/romanize:ro" ];
        environment = {
          PYTHONPATH = "/opt/romanize:/app";
          WRAPT_DISABLE_EXTENSIONS = "true";
        };
        cmd = [ "/opt/romanize/server.py" "--voice" "af_heart" "--speed" "1.2" ];
        extraOptions = [ "--entrypoint=/usr/bin/python3" "--cap-drop=ALL" "--security-opt=no-new-privileges" ];
      };
      containers.homeassistant = {
        volumes = [
          "home-assistant:/config"
          "/run/dbus:/run/dbus:ro"
          "${./assistant-dashboard}:/config/custom_components/assistant_dashboard:ro"
          "${musicBrowser}/media_browser.py:/usr/src/homeassistant/homeassistant/components/music_assistant/media_browser.py:ro"
        ] ++ map (file: "${voice}/${file}:/usr/src/homeassistant/homeassistant/${file}:ro")
          (voiceFiles ++ [ "voice_confirm.py" ]);
        environment.TZ = "America/Los_Angeles";
        # Explicit release and immutable digest: upgrades happen deliberately.
        image = "ghcr.io/home-assistant/home-assistant:2026.12.2@sha256:43ce996bc9aa97a742da4b48b864875d2c8254cf2ff5836abbcb091ed9e629ac";
        extraOptions = [
          "--network=host"
          # Required for Bluetooth management and automatic adapter recovery.
          "--cap-add=NET_ADMIN"
          "--cap-add=NET_RAW"
        ];
      };
    };

    hardware.bluetooth = {
      enable = true;
      powerOnBoot = true;
    };

    systemd.services."podman-homeassistant" = {
      after = [ "bluetooth.service" ];
      wants = [ "bluetooth.service" ];
    };

    networking.firewall.allowedTCPPorts = [
      8123 # webU
      5580 # matter
    ];

    networking.firewall.allowedUDPPorts = [
      5353 # mDNS / Zeroconf
      1900 # SSDP / UPnP
    ];

    services.matter-server.enable = true;
    nixpkgs.config.permittedInsecurePackages = [
      "openssl-1.1.1w" # supposedly matter needs this
    ];
  };
}
