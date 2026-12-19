{
  config,
  lib,
  pkgs,
  ...
}:

let
  resolvConf = pkgs.writeText "music-assistant-resolv.conf" "nameserver 1.1.1.1\nnameserver 8.8.8.8\noptions edns0\n";
  # Match the source overlays and frontend to the official stable image.
  musicAssistantImage = "ghcr.io/music-assistant/server@sha256:bc5fc89e943cd4821ee8af1c810a426c95121d9021cc4d8c7fd1105463bf84cc";

  serverSrc = pkgs.fetchzip {
    url = "https://codeload.github.com/music-assistant/server/tar.gz/refs/tags/2.11.1";
    extension = "tar.gz";
    hash = "sha256-so0c6DNJlSKA27KbiibabHTnHbnTzruoKL+/tIF4AVU=";
  };
  providerSrc = pkgs.fetchzip {
    url = "https://codeload.github.com/sproft/ytmusic-free-provider/tar.gz/refs/tags/v1.3.0";
    extension = "tar.gz";
    hash = "sha256-JlIYlA483uukYYUMVaK4HeoAIU1DdfYUnqnsaS81+dI=";
  };
  musicAssistantFork = pkgs.runCommand "music-assistant-2.11.1-custom" {
    nativeBuildInputs = [ pkgs.patch ];
  } ''
    mkdir -p "$out/music_assistant/providers"
    cp -r ${serverSrc}/music_assistant/{controllers,helpers,constants.py} "$out/music_assistant/"
    cp -r ${providerSrc}/ytmusic_free "$out/music_assistant/providers/"
    chmod -R u+w "$out"
    patch --fuzz=0 -d "$out" -p1 < ${./ma-library/server.patch}
    patch --fuzz=0 -d "$out/music_assistant/providers" -p1 < ${./ma-library/provider.patch}
  '';

  wholeLibrary = pkgs.runCommand "ma-whole-library" {
    nativeBuildInputs = [ pkgs.patch ];
  } ''
    mkdir -p "$out/music" "$out/player_queues"
    cp ${musicAssistantFork}/music_assistant/controllers/music/controller.py "$out/music/controller.py"
    cp ${musicAssistantFork}/music_assistant/controllers/player_queues/media_resolver.py "$out/player_queues/media_resolver.py"
    chmod -R u+w "$out"
    patch --fuzz=0 -d "$out" -p1 < ${./ma-library/whole-library.patch}
  '';

  frontendSrc = pkgs.fetchzip {
    url = "https://codeload.github.com/music-assistant/frontend/tar.gz/refs/tags/2.17.405.post1";
    extension = "tar.gz";
    hash = "sha256-vEfhv288acx2O5T3oz5EXiywnS7BKn1V2bwnLT+D9j8=";
  };

  # The frontend the server ships is a Python package that is really just the built bundle,
  # so building the fork's bundle and mounting it over that package swaps the UI out. It is
  # the 2.17.405.post1 bundle the pinned image carries, plus playing a whole listing from a
  # track's play button and preserving linked-item-first search results.
  musicAssistantFrontend = pkgs.stdenv.mkDerivation (finalAttrs: {
    pname = "music-assistant-frontend";
    version = "2.17.405.post1-library-context-queue";
    patches = [ ./ma-library/frontend.patch ];
    src = frontendSrc;

    nativeBuildInputs = [
      pkgs.nodejs
      pkgs.pnpm
      pkgs.pnpmConfigHook
    ];

    pnpmDeps = pkgs.fetchPnpmDeps {
      inherit (finalAttrs) pname version src;
      fetcherVersion = 4;
      hash = "sha256-QlQSywngjdtR6pDDFN+l6pu6R8ous9hyRnX69rowP1s=";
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
      # Distinguish this release from the previous equal-sized Nix HTML files.
      printf '\n<!-- music-assistant-2.11.1-custom -->\n' >> "$out/index.html"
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
