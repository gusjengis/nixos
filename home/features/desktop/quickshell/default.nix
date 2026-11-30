{
  config,
  pkgs,
  lib,
  inputs,
  repoRoot,
  ...
}:
let
  # hyprctl has to come from the same fork as the running compositor: its
  # `dispatch` takes Lua, which the nixpkgs build does not speak.
  hyprlandPackages = pkgs.fleetHyprlandPackages;
  hyprpickerPackage = pkgs.buildCache.cmake inputs.hyprpicker.packages.${pkgs.stdenv.hostPlatform.system}.hyprpicker;
  configRoot = "${repoRoot}/home/features/desktop/quickshell/config";
  desktopFiles = pkgs.writeShellApplication {
    name = "context-desktop-files";
    runtimeInputs = [ pkgs.python3 pkgs.glib ];
    text = ''
      exec python3 "${configRoot}/../desktop-files.py" "$@"
    '';
  };
  wallpaperDir = "${repoRoot}/home/features/desktop/wallpaper";
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  # Shared with the GTK theme module, which needs the same family for Thunar.
  sfPro = pkgs.callPackage ../../../packages/sf-pro.nix { };
  # Where the sun is computed from until wallpaper-locate has asked geoclue
  # once, or whenever geoclue has never answered. Around Tacoma: that is where
  # an IP lookup puts home, and tens of kilometres of error shift sunrise by
  # seconds.
  sunFallbackLocation = "47.25,-122.44";
  # The hot path (catalog/current/set/preview/random/next/restore) is a
  # compiled binary: it runs on every scroll step in the wallpaper picker, and
  # a Python interpreter plus a double directory scan was most of its latency.
  # Palette lookup here is cache-only (reads metadata.json); matugen itself is
  # only ever invoked by generate-palettes.py, which now lives in the
  # Wallpapers repo and is run by its scheduled GitHub Actions job.
  wallpaperctl = pkgs.buildCache.rust (pkgs.rustPlatform.buildRustPackage {
    pname = "wallpaperctl";
    version = "0.1.0";
    src = lib.fileset.toSource {
      root = ./../wallpaper;
      fileset = lib.fileset.unions [
        ./../wallpaper/Cargo.toml
        ./../wallpaper/Cargo.lock
        ./../wallpaper/src
      ];
    };
    cargoLock.lockFile = ./../wallpaper/Cargo.lock;
    nativeBuildInputs = [ pkgs.makeWrapper ];
    postFixup = ''
      wrapProgram $out/bin/wallpaperctl \
        --prefix PATH : ${
          lib.makeBinPath [
            hyprlandPackages.hyprland
            pkgs.hyprpaper
            # Samples the pixels behind the bar so it can react to wallpaper
            # brightness; see sample_bar_luminance in src/main.rs.
            pkgs.imagemagick
          ]
        } \
        --set-default WALLPAPER_FALLBACK_LOCATION ${sunFallbackLocation}
    '';
  });
  # Publishes curation.json and collects whatever the scheduled fetcher pushed.
  # Shared by the picker's Ctrl+D and the hourly timer below, which is why the
  # script itself takes a lock rather than relying on the callers.
  wallpaperSync = pkgs.writeShellApplication {
    name = "wallpaper-sync";
    runtimeInputs = [
      pkgs.coreutils
      pkgs.git
      pkgs.git-lfs
      pkgs.util-linux
    ];
    text = ''
      exec bash "${wallpaperDir}/wallpaper-sync.sh" "$@"
    '';
  };
  # Ctrl+D in the picker. Flips the hidden flag locally, then pushes in the
  # background so the keypress stays instant.
  wallpaperHide = pkgs.writeShellApplication {
    name = "wallpaper-hide";
    runtimeInputs = [
      pkgs.util-linux
      wallpaperSync
      wallpaperctl
    ];
    text = ''
      exec bash "${wallpaperDir}/wallpaper-hide.sh" "$@"
    '';
  };
  wallpaperFavorite = pkgs.writeShellApplication {
    name = "wallpaper-favorite";
    runtimeInputs = [
      pkgs.util-linux
      wallpaperSync
      wallpaperctl
    ];
    text = ''
      exec bash "${wallpaperDir}/wallpaper-favorite.sh" "$@"
    '';
  };
  # Ctrl+T in the picker: correct a wallpaper's time-of-day phases, then push.
  wallpaperPhases = pkgs.writeShellApplication {
    name = "wallpaper-phases";
    runtimeInputs = [
      pkgs.util-linux
      wallpaperSync
      wallpaperctl
    ];
    text = ''
      exec bash "${wallpaperDir}/wallpaper-phases.sh" "$@"
    '';
  };
  # Records this machine's position from geoclue for the sun calculation.
  wallpaperLocate = pkgs.writeShellApplication {
    name = "wallpaper-locate";
    runtimeInputs = [
      pkgs.coreutils
      pkgs.gnused
    ];
    # where-am-i is not in bin/, so makeBinPath cannot reach it.
    text = ''
      export PATH="${pkgs.geoclue2}/libexec/geoclue-2.0/demos:$PATH"
      exec bash "${wallpaperDir}/wallpaper-locate.sh" "$@"
    '';
  };
  # Qt 6 ShaderEffect only loads precompiled .qsb, so the GLSL source kept in
  # the config tree is baked here and linked into the data dir below.
  trayMonoShader =
    pkgs.runCommand "quickshell-tray-mono-shader"
      {
        nativeBuildInputs = [ pkgs.qt6.qtshadertools ];
      }
      ''
        mkdir -p $out
        qsb --qt6 -o $out/tray-mono.frag.qsb ${./config/bar/components/shaders/tray-mono.frag}
      '';
  barScrimShader =
    pkgs.runCommand "quickshell-bar-scrim-shader"
      {
        nativeBuildInputs = [ pkgs.qt6.qtshadertools ];
      }
      ''
        mkdir -p $out
        qsb --qt6 -o $out/bar-scrim.frag.qsb ${./config/bar/components/shaders/bar-scrim.frag}
      '';
  aiUsage = pkgs.writeShellApplication {
    name = "quickshell-ai-usage";
    runtimeInputs = [ pkgs.python3 ];
    text = ''
      exec python3 "${configRoot}/../usage.py" "$@"
    '';
  };
  aiAccount = pkgs.writeShellApplication {
    name = "quickshell-ai-account";
    runtimeInputs = [ pkgs.python3 ];
    text = ''
      exec python3 "${configRoot}/../usage.py" account "$@"
    '';
  };
  universalSearch = pkgs.writeShellApplication {
    name = "quickshell-search";
    runtimeInputs = [
      hyprlandPackages.hyprland
      pkgs.python3
      pkgs.tmux
      pkgs.xdg-utils
    ];
    text = ''
      export QUICKSHELL_SEARCH_CONFIG="${configRoot}/projects.json"
      exec python3 "${configRoot}/../universal-search.py" "$@"
    '';
  };
  dockIdentity = pkgs.writeShellApplication {
    name = "quickshell-dock-identity";
    runtimeInputs = [ pkgs.python3 ];
    text = ''
      exec python3 "${configRoot}/../dock-identity.py" "$@"
    '';
  };
  systemControls = pkgs.writeShellApplication {
    name = "quickshell-system-controls";
    runtimeInputs = [
      pkgs.networkmanager
      pkgs.systemd
      pkgs.bluez
      pkgs.brightnessctl
      pkgs.python3
    ];
    text = ''
      exec python3 "${configRoot}/../system-controls.py" "$@"
    '';
  };
  remoteApps = pkgs.stdenvNoCC.mkDerivation {
    pname = "quickshell-remote-apps";
    version = "1";
    dontUnpack = true;
    nativeBuildInputs = [
      pkgs.gobject-introspection
      pkgs.wrapGAppsHook3
    ];
    buildInputs = [
      python
      pkgs.gtk3
      pkgs.glib
      pkgs.adwaita-icon-theme
    ];
    installPhase = ''
      mkdir -p $out/bin
      install -m755 ${./remote-apps.py} $out/bin/quickshell-remote-apps
      substituteInPlace $out/bin/quickshell-remote-apps \
        --replace-fail '#!/usr/bin/env python3' '#!${python}/bin/python3'
    '';
    preFixup = ''
      gappsWrapperArgs+=(--prefix PATH : ${
        lib.makeBinPath [
          pkgs.waypipe
          pkgs.xwayland-satellite
          pkgs.tailscale
          pkgs.openssh
          pkgs.gtk3
          pkgs.xterm
          pkgs.quickshell
        ]
      })
      gappsWrapperArgs+=(--prefix XDG_DATA_DIRS : ${pkgs.adwaita-icon-theme}/share)
    '';
  };
in
{
  config = lib.mkIf config.desktopEnv.enable {
    xdg.dataFile."quickshell/laptop".text = if config.laptop.enable then "1" else "0";
    xdg.dataFile."quickshell/features.json".text = builtins.toJSON {
      contexts = config.desktopContexts.enable;
      personal = config.personalDesktop.enable;
      development = config.dev.enable;
    };
    # Build artifact, so store-backed on purpose: edit the .frag and rebuild.
    xdg.dataFile."quickshell/shaders/tray-mono.frag.qsb".source =
      "${trayMonoShader}/tray-mono.frag.qsb";
    xdg.dataFile."quickshell/shaders/bar-scrim.frag.qsb".source =
      "${barScrimShader}/bar-scrim.frag.qsb";

    # Waypipe starts its remote server before the metadata helper's wrapper runs.
    home.packages = [
      pkgs.quickshell
      pkgs.wl-clipboard
      desktopFiles
      pkgs.libnotify
      sfPro
      remoteApps
      wallpaperctl
      wallpaperSync
      wallpaperHide
      wallpaperFavorite
      wallpaperPhases
      wallpaperLocate
      systemControls
      dockIdentity
      hyprpickerPackage
      pkgs.mpv
      pkgs.waypipe
      pkgs.xwayland-satellite
    ]
    ++ lib.optionals config.dev.enable [
      pkgs.python3
      pkgs.tmux
      aiUsage
      aiAccount
      universalSearch
    ];

    # Link the directory so Quickshell and future tooling can atomically replace
    # files without breaking repository-backed configuration.
    xdg.configFile."quickshell".source = config.lib.file.mkOutOfStoreSymlink configRoot;

    # ~/Wallpapers is updated nightly by omega's wallpaper-fetch timer
    # (system/hosts/omega/wallpaper_fetch.nix) rather than by hand, so it needs a
    # pull that is not tied to login. repo-sync only runs on first network after
    # boot, which would leave a machine that stays up for days on a stale
    # library.
    systemd.user.services.wallpaper-sync = {
      Unit = {
        Description = "Sync ~/Wallpapers with its git remote";
        After = [ "network-online.target" ];
        Wants = [ "network-online.target" ];
      };
      Service = {
        Type = "oneshot";
        ExecStart = lib.getExe wallpaperSync;
      };
    };

    systemd.user.timers.wallpaper-sync = {
      Unit.Description = "Pull new wallpapers and publish local curation hourly";
      Timer = {
        OnStartupSec = "2m";
        OnUnitActiveSec = "1h";
        # Keeps several machines waking up from suspend together from hitting
        # the remote at the same instant.
        RandomizedDelaySec = "5m";
        Persistent = true;
      };
      Install.WantedBy = [ "timers.target" ];
    };

    # Position for wallpaperctl's sun calculation. Rechecked every few hours
    # so a laptop that travels catches up within an evening; a failed lookup
    # keeps the previous fix.
    systemd.user.services.wallpaper-locate = {
      Unit = {
        Description = "Record this machine's location for the wallpaper sun cycle";
        After = [ "network-online.target" ];
        Wants = [ "network-online.target" ];
      };
      Service = {
        Type = "oneshot";
        ExecStart = lib.getExe wallpaperLocate;
      };
    };

    systemd.user.timers.wallpaper-locate = {
      Unit.Description = "Refresh the wallpaper sun cycle's location";
      Timer = {
        OnStartupSec = "1m";
        OnUnitActiveSec = "3h";
        Persistent = true;
      };
      Install.WantedBy = [ "timers.target" ];
    };
  };
}
