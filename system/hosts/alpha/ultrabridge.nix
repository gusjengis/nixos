{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:

let
  cfg = config.ultrabridge;
  stateDir = "/data/.services/ultrabridge";
  fileRoot = "/data/Supernote";
  adminPasswordFile = "${stateDir}/admin-password";
  captureArchiveDir = "${fileRoot}/.capture-backups/uploads";
  captureOutboxDir = "${fileRoot}/.capture-backups/outbox";
  supernoteTool = inputs.supernote-tool.packages.${pkgs.stdenv.hostPlatform.system}.default;
  captureProcessor = pkgs.writeShellApplication {
    name = "supernote-capture-process";
    runtimeInputs = [
      pkgs.python3
      supernoteTool
    ];
    text = ''
      exec python3 ${./capture-process.py} \
        --archive-dir ${lib.escapeShellArg captureArchiveDir} \
        --outbox-dir ${lib.escapeShellArg captureOutboxDir} \
        --renderer ${supernoteTool}/bin/supernote-tool \
        --ocr-url http://omega:11434/api/chat \
        --model qwen4:35b-a3b
    '';
  };

  # jdkruzr/go-sn, patched to accept the "noteSN_FILE_VER_20260016" file
  # signature introduced by Chauvet firmware 3.28.42 (Manta/N5), and to
  # relocate IDTABLE/LAYER1-3 offsets during multi-page RECOGNTEXT injection
  # (the upstream relocation code omitted these tags, which could corrupt
  # notes with more than one page on write). Read-only parsing of the new
  # format was verified structurally sound against all local .note files;
  # see patches/go-sn-20260016.patch for details and upstream references.
  #
  # Pinned to the same commit as ultrabridge's go.mod dependency
  # (github.com/jdkruzr/go-sn v0.0.0-20260322033813-b2a5f8c9e7e4) so the
  # patch stays a minimal diff. Bump both together when ultrabridge updates
  # its go-sn dependency, and drop this override once upstream go-sn gains
  # native 20260016 support.
  goSnPatched = pkgs.applyPatches {
    name = "go-sn-20260016-patched";
    src = pkgs.fetchFromGitHub {
      owner = "jdkruzr";
      repo = "go-sn";
      rev = "b2a5f8c9e7e42dcd0a89f23bb4db72a31c3db2b3";
      hash = "sha256-/ghBySVfhkCSZStxGyaS6YvSvFfXc6NxdUdxMk5OkFY=";
    };
    patches = [ ./patches/go-sn-20260016.patch ];
  };

  package = pkgs.buildGoModule rec {
    pname = "ultrabridge";
    version = "0-unstable-2026-08-30";

    src = pkgs.fetchFromGitHub {
      owner = "jdkruzr";
      repo = "ultrabridge";
      rev = "74efb8d64090956fb28a88130ffd375dc3094723";
      hash = "sha256-ZX/1sJga+SEcty6qsSoHyxL3Ijer94t4bEuyP1ozX1k=";
    };

    # Fixes internal/notestore's rel_path staleness: previously cached once at
    # insert time and never refreshed, so it went stale after a notes_path
    # config change (every existing note silently vanished from the file
    # browser — rel_path retained the old root prefix) or after a note was
    # moved/renamed into a device-side folder (RenameFile intentionally left
    # rel_path untouched). Scan() now reconciles rel_path against the current
    # notes_path on every pass (without spuriously re-queueing OCR), and
    # RenameFile recomputes it from the new path. See
    # patches/ultrabridge-rel-path-fix.patch for the full diff and new
    # regression tests (TestScan_ReconcilesStaleRelPath,
    # TestRenameFile_RecomputesRelPath).
    patches = [
      ./patches/ultrabridge-rel-path-fix.patch
      # Supernote Capture notebook: archive a verified copy of every upload of
      # NOTE/Note/Capture.note (UB_CAPTURE_ARCHIVE_DIR) for OCR into Obsidian.
      # The live notebook is never modified; it is cleared by hand on the
      # tablet. Server-side resets were tried and lose to device-side edits,
      # producing conflict copies.
      ./patches/ultrabridge-capture.patch
    ];

    # Route the go-sn dependency to our patched copy before vendoring runs
    # (buildGoModule shares postPatch between the vendor-fetching derivation
    # and the main build, so this replace is picked up by `go mod vendor`).
    postPatch = ''
      rm -rf ./.go-sn-patched
      cp -r --no-preserve=mode ${goSnPatched} ./.go-sn-patched
      go mod edit -replace github.com/jdkruzr/go-sn=./.go-sn-patched
    '';

    vendorHash = "sha256-WcChE96oJGW5bu21cF/Hi0vlXJIS3OSPejdmo6WwOEk=";
    subPackages = [ "cmd/ultrabridge" ];
    preCheck = ''
      go test ./internal/spcserver/staging
    '';

    nativeBuildInputs = [ pkgs.makeWrapper ];
    postInstall = ''
      wrapProgram "$out/bin/ultrabridge" \
        --prefix PATH : ${lib.makeBinPath [ pkgs."poppler-utils" ]}
    '';

    meta = {
      description = "Self-hosted bridge for e-ink notes, tasks, search, and AI tools";
      homepage = "https://github.com/jdkruzr/ultrabridge";
      license = lib.licenses.asl20;
      mainProgram = "ultrabridge";
    };
  };
in
{
  options.ultrabridge = {
    enable = lib.mkEnableOption "UltraBridge Supernote sync server";

    webPort = lib.mkOption {
      type = lib.types.port;
      default = 8444;
      description = "Tailnet-only HTTP port for the UltraBridge UI and API.";
    };

    adminUser = lib.mkOption {
      type = lib.types.str;
      default = "gusjengis";
      description = "Initial UltraBridge web administrator username.";
    };

    funnel = {
      enable = lib.mkEnableOption "publicly expose Supernote device sync with Tailscale Funnel";

      port = lib.mkOption {
        type = lib.types.enum [
          443
          8443
          10000
        ];
        default = 10000;
        description = "Public HTTPS Funnel port for Supernote device sync.";
      };
    };
  };

  config = lib.mkIf cfg.enable {
    system.build.ultrabridgePackage = package;

    systemd.tmpfiles.rules = [
      "d /data/.services 0751 root root -"
      "d ${stateDir} 0750 gusjengis users -"
      "d ${fileRoot} 2775 gusjengis users -"
      "d ${fileRoot}/.capture-backups 0700 gusjengis users -"
      "d ${fileRoot}/.capture-backups/uploads 0700 gusjengis users -"
      "d ${captureOutboxDir} 0700 gusjengis users -"
    ];

    systemd.services.ultrabridge = {
      description = "UltraBridge Supernote sync server";
      after = [
        "network-online.target"
        "tailscaled.service"
      ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      unitConfig.RequiresMountsFor = [ "/data" ];

      environment = {
        HOME = stateDir;
        UB_DB_PATH = "${stateDir}/ultrabridge.db";
        UB_TASK_DB_PATH = "${stateDir}/ultrabridge-tasks.db";
        UB_LOG_FILE = "${stateDir}/ultrabridge.log";
        UB_LISTEN_ADDR = ":${toString cfg.webPort}";
        UB_SPC_MODE = "server";
        UB_SPC_LISTEN_ADDR = "127.0.0.1:8089";
        UB_SPC_FILE_ROOT = fileRoot;
        UB_CAPTURE_ARCHIVE_DIR = captureArchiveDir;
        UB_OCR_ENABLED = "true";
        UB_OCR_API_URL = "http://omega:11434";
        UB_OCR_MODEL = "qwen4:35b-a3b";
        UB_OCR_FORMAT = "openai";
        UB_EMBED_ENABLED = "false";
        UB_CHAT_ENABLED = "false";
      };

      # Injection is a runtime DB setting, not an environment option. Keep OCR
      # indexing, but never rewrite device-owned notebooks and cause conflicts.
      preStart = ''
        ${pkgs.python3}/bin/python3 - <<'PY'
        import sqlite3

        with sqlite3.connect("${stateDir}/ultrabridge.db", timeout=30) as db:
            db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT "")')
            db.execute("INSERT INTO settings (key, value) VALUES ('sn_inject_enabled', 'false') ON CONFLICT(key) DO UPDATE SET value = excluded.value")
        PY
      '';

      serviceConfig = {
        Type = "simple";
        ExecStart = lib.getExe package;
        Restart = "on-failure";
        RestartSec = 5;
        User = "gusjengis";
        Group = "users";
        UMask = "0002";

        NoNewPrivileges = true;
        PrivateTmp = true;
        ProtectHome = true;
        ProtectSystem = "strict";
        ReadWritePaths = [
          stateDir
          fileRoot
        ];
      };
    };

    systemd.services.supernote-capture-process = {
      description = "Render and OCR archived Supernote captures";
      unitConfig.RequiresMountsFor = [ "/data" ];
      serviceConfig = {
        Type = "oneshot";
        User = "gusjengis";
        Group = "users";
        ExecStart = lib.getExe captureProcessor;
        NoNewPrivileges = true;
        ProtectHome = true;
        ProtectSystem = "strict";
        ReadWritePaths = [ fileRoot ];
      };
    };

    systemd.timers.supernote-capture-process = {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        OnUnitActiveSec = "2min";
        Persistent = true;
      };
    };

    systemd.services.ultrabridge-admin-password = {
      description = "Generate UltraBridge administrator password";
      before = [ "ultrabridge-seed-user.service" ];
      requiredBy = [ "ultrabridge-seed-user.service" ];
      unitConfig.RequiresMountsFor = [ "/data" ];
      serviceConfig.Type = "oneshot";
      script = ''
        if [ ! -s ${adminPasswordFile} ]; then
          ${pkgs.coreutils}/bin/head -c 32 /dev/urandom \
            | ${pkgs.coreutils}/bin/base64 \
            | ${pkgs.coreutils}/bin/tr -d '+/=' > ${adminPasswordFile}
          chown gusjengis:users ${adminPasswordFile}
          chmod 600 ${adminPasswordFile}
        fi
      '';
    };

    systemd.services.ultrabridge-seed-user = {
      description = "Seed UltraBridge web administrator";
      after = [ "ultrabridge.service" ];
      requires = [ "ultrabridge.service" ];
      wantedBy = [ "multi-user.target" ];
      unitConfig.RequiresMountsFor = [ "/data" ];
      environment = {
        UB_DB_PATH = "${stateDir}/ultrabridge.db";
        UB_TASK_DB_PATH = "${stateDir}/ultrabridge-tasks.db";
      };
      serviceConfig = {
        Type = "oneshot";
        User = "gusjengis";
        Group = "users";
      };
      script = ''
        for attempt in $(${pkgs.coreutils}/bin/seq 1 60); do
          if ${pkgs.curl}/bin/curl --fail --silent http://127.0.0.1:${toString cfg.webPort}/health >/dev/null; then
            password="$(${pkgs.coreutils}/bin/cat ${adminPasswordFile})"
            exec ${lib.getExe package} seed-user ${lib.escapeShellArg cfg.adminUser} "$password"
          fi
          sleep 1
        done
        echo "UltraBridge did not become healthy within 60 seconds" >&2
        exit 1
      '';
    };

    # UI traffic remains private and is already encrypted by Tailscale.
    networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ cfg.webPort ];

    systemd.services.tailscale-funnel-ultrabridge = lib.mkIf cfg.funnel.enable {
      description = "Expose UltraBridge Supernote sync through Tailscale Funnel";
      after = [
        "tailscaled.service"
        "ultrabridge.service"
      ];
      requires = [
        "tailscaled.service"
        "ultrabridge.service"
      ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        ExecStart = "${pkgs.tailscale}/bin/tailscale funnel --yes --https=${toString cfg.funnel.port} http://127.0.0.1:8089";
        Restart = "on-failure";
        RestartSec = 10;
      };
    };
  };
}
