{
  config,
  lib,
  pkgs,
  ...
}:

let
  resolvConf = pkgs.writeText "music-assistant-resolv.conf" "nameserver 1.1.1.1\nnameserver 8.8.8.8\noptions edns0\n";
  # Pin the official 2.10.3 stable image and overlay our fork of the same commit on top of
  # it, so the baked dependencies (music-assistant-models, aiohttp, yt-dlp, ...) are exactly
  # the ones the fork was built and tested against.
  musicAssistantImage = "ghcr.io/music-assistant/server@sha256:885872224fa541c0faefc936625c939ba705a00e89c180f89e877f58448ea5d5";

  # Music Assistant 2.10.3 plus the YouTube Music Free provider, plain YouTube links, and
  # play_media's start_index (which the custom frontend below needs).
  musicAssistantFork = pkgs.fetchFromGitHub {
    owner = "gusjengis";
    repo = "mass-server";
    rev = "a11d94edcb226fe02d3d914ee86a0bc131c44aaf";
    hash = "sha256-vsmDJ26sfthxktA7DCaC7Qit3GtkRgK/HZA/TfrFgWQ=";
  };

  wholeLibrary = pkgs.runCommand "ma-whole-library" {
    nativeBuildInputs = [ pkgs.patch ];
  } ''
    mkdir -p "$out/music" "$out/player_queues"
    cp ${musicAssistantFork}/music_assistant/controllers/music/controller.py "$out/music/controller.py"
    cp ${musicAssistantFork}/music_assistant/controllers/player_queues/media_resolver.py "$out/player_queues/media_resolver.py"
    chmod -R u+w "$out"
    patch --fuzz=0 -d "$out" -p1 < ${./ma-library/whole-library.patch}
  '';

  frontendSrc = pkgs.fetchFromGitHub {
    owner = "gusjengis";
    repo = "frontend";
    rev = "fe69691a00eaa450663064fe8a443ed56f31ddaa";
    hash = "sha256-UtG+392cPj/mSDxXSI/QVo3ev0WWddSOCqaz/7X31Xw=";
  };

  # The frontend the server ships is a Python package that is really just the built bundle,
  # so building the fork's bundle and mounting it over that package swaps the UI out. It is
  # the 2.17.297 bundle the pinned image carries, plus playing a whole listing from a
  # track's play button and preserving linked-item-first search results.
  musicAssistantFrontend = pkgs.stdenv.mkDerivation (finalAttrs: {
    pname = "music-assistant-frontend";
    version = "2.17.297-library-context-queue";
    src = frontendSrc;

    nativeBuildInputs = [
      pkgs.nodejs
      pkgs.pnpm
      pkgs.pnpmConfigHook
    ];

    pnpmDeps = pkgs.fetchPnpmDeps {
      inherit (finalAttrs) pname version src;
      fetcherVersion = 4;
      hash = "sha256-cfrOczBGPcaENfXJkuXNrtqyzJ4Gttvz4wyEeH22A1g=";
    };

    buildPhase = ''
      runHook preBuild
      pnpm build
      runHook postBuild
    '';

    # vite writes the bundle straight into the layout the Python package uses
    # (index.html + assets/ beside __init__.py), which is what gets mounted.
    installPhase = ''
      runHook preInstall
      mkdir -p "$out"
      cp -r music_assistant_frontend/. "$out/"
      runHook postInstall
    '';
  });

  sitePackages = "/app/venv/lib/python3.14/site-packages";
  serverPackage = "${sitePackages}/music_assistant";
  serverMounts = [
    "-v ${musicAssistantFork}/music_assistant/constants.py:${serverPackage}/constants.py:ro"
    "-v ${wholeLibrary}/music/controller.py:${serverPackage}/controllers/music/controller.py:ro"
    "-v ${wholeLibrary}/player_queues/media_resolver.py:${serverPackage}/controllers/player_queues/media_resolver.py:ro"
    "-v ${./ma-library/collection_tracks.py}:${serverPackage}/helpers/collection_tracks.py:ro"
    "-v ${musicAssistantFork}/music_assistant/controllers/player_queues/controller.py:${serverPackage}/controllers/player_queues/controller.py:ro"
    "-v ${musicAssistantFork}/music_assistant/controllers/player_queues/queue_loader.py:${serverPackage}/controllers/player_queues/queue_loader.py:ro"
    "-v ${musicAssistantFork}/music_assistant/helpers/uri.py:${serverPackage}/helpers/uri.py:ro"
    "-v ${musicAssistantFork}/music_assistant/providers/ytmusic_free:${serverPackage}/providers/ytmusic_free:ro"
  ];
in
{
  options = {
    musicAssistant.enable = lib.mkEnableOption "enables Music Assistant";
  };

  config = lib.mkIf config.musicAssistant.enable {
    virtualisation.docker.enable = true;

    systemd.services.musicassistant = {
      description = "Music Assistant";
      after = [
        "docker.service"
        "network-online.target"
      ]
      ++ lib.optionals config.tailscale.enable [ "tailscaled.service" ];
      wants = [
        "docker.service"
        "network-online.target"
      ]
      ++ lib.optionals config.tailscale.enable [ "tailscaled.service" ];
      wantedBy = [ "multi-user.target" ];

      serviceConfig = {
        Type = "simple";
        Restart = "always";
        RestartSec = 10;
        ExecStartPre = "-${lib.getExe pkgs.docker} rm -f musicassistant";
        ExecStart = "${lib.getExe pkgs.docker} run --name=musicassistant --rm --pull=missing --network=host --privileged -v music-assistant:/data -v ${resolvConf}:/etc/resolv.conf:ro ${lib.concatStringsSep " " serverMounts} -v ${musicAssistantFrontend}:${sitePackages}/music_assistant_frontend:ro -e TZ=America/Los_Angeles ${musicAssistantImage}";
        ExecStop = "${lib.getExe pkgs.docker} stop musicassistant";
        ExecStopPost = "-${lib.getExe pkgs.docker} rm -f musicassistant";
      };
    };

    networking.firewall.allowedTCPPorts = [
      8095 # web UI
    ];

    networking.firewall.allowedUDPPorts = [
      5353 # mDNS / Zeroconf
      1900 # SSDP / UPnP
    ];

    # Sendspin protocol port, for the quickshell Sendspin player running on
    # desktop hosts (home/features/media/sendspin.nix). Tailnet-only, since
    # those hosts reach t470 over Tailscale rather than a shared LAN.
    networking.firewall.interfaces."tailscale0".allowedTCPPorts = [
      8927 # Sendspin
    ];
  };
}
