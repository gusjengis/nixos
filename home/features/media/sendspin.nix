{
  config,
  pkgs,
  lib,
  ...
}:

let
  # nixpkgs still packages Sendspin 7.5.0. Use released 9.1.0 with its
  # declared aiosendspin~=10.2.2 dependency (not incompatible latest 14).
  # Preserve local artwork, position and thread-safe MPRIS integration.
  python = pkgs.python3.override {
    packageOverrides = pySelf: pySuper: {
      # New dependency of aiosendspin>=7 (pairing/encryption); not yet in
      # nixpkgs.
      cpace = pySelf.buildPythonPackage {
        pname = "cpace";
        version = "0.1.0";
        format = "wheel";
        src = pkgs.fetchurl {
          url = "https://files.pythonhosted.org/packages/fa/e8/949c45844ad0d65d0112c2c4fa11cc8a7c4359fe2a20667e00c930860bef/cpace-0.1.0-py3-none-any.whl";
          hash = "sha256-n6u2CnEahZNCJb5AgbP1mU4cpM0TNcW5FxdwyPGi/aM=";
        };
        propagatedBuildInputs = [ pySelf.cryptography ];
        doCheck = false;
      };

      aiosendspin = pySuper.aiosendspin.overridePythonAttrs (old: {
        version = "10.2.2";
        # Release archives already contain their real version.
        nativeBuildInputs = builtins.filter (p: p != pySelf.pyprojectVersionPatchHook)
          (old.nativeBuildInputs or [ ]);
        src = pkgs.fetchurl {
          url = "https://files.pythonhosted.org/packages/75/14/186d35bc945c7d05cbfab77c7504beadadac58193e413ae0aba2264642e7/aiosendspin-10.2.2.tar.gz";
          sha256 = "f848fff1822dd6b6ed11f40322e846751195a53420a88bb76bf3584a15f7818e";
        };
        propagatedBuildInputs = (old.propagatedBuildInputs or [ ]) ++ [
          pySelf.cpace
          pySelf.noiseprotocol
          pySelf.cryptography
          pySelf.orjson
        ];
        # Test suite needs network/asyncio fixtures the sandbox doesn't
        # have; doesn't affect the built package.
        doCheck = false;
      });

      aiosendspin-mpris = pySuper.aiosendspin-mpris.overridePythonAttrs (old: {
        patches = (old.patches or [ ]) ++ [
          ./aiosendspin-mpris-artwork.patch
          ./aiosendspin-mpris-position.patch
          ./aiosendspin-mpris-threadsafe.patch
        ];
        doCheck = false;
      });

      sendspin = pySuper.sendspin.overridePythonAttrs (old: {
        version = "9.1.0";
        nativeBuildInputs = builtins.filter (p: p != pySelf.pyprojectVersionPatchHook)
          (old.nativeBuildInputs or [ ]);
        src = pkgs.fetchurl {
          url = "https://files.pythonhosted.org/packages/69/16/766565f0a46e4b5fa91d33788abe0cf26a253fa4a3031d01026eeca443f7/sendspin-9.1.0.tar.gz";
          sha256 = "6950d4fca10e3bafca0588b98d342e6890ab053a2a7367b6406dbfcc3576ff09";
        };
        patches = (old.patches or [ ]) ++ [ ./sendspin-daemon-artwork.patch ];
        doCheck = false;
      });
    };
  };

  sendspinPkg = python.pkgs.toPythonApplication python.pkgs.sendspin;

  sendspinWithNotifications = pkgs.writeShellApplication {
    name = "sendspin-with-notifications";
    runtimeInputs = [
      pkgs.libnotify
      pkgs.wl-clipboard
    ];
    text = ''
      exec bash "${./sendspin-notify.sh}" "${lib.getExe' sendspinPkg "sendspin"}" "$@"
    '';
  };

  # t470 runs the Music Assistant server (system/hosts/t470/music_assistant.nix),
  # reachable over the tailnet. Sendspin's protocol port is separate from the
  # 8095 web UI port and is not discoverable over mDNS across Tailscale, so
  # this connects to it directly instead of relying on LAN discovery.
  massSendspinUrl = "ws://t470.tail29bd65.ts.net:8927/sendspin";
in
{
  config = lib.mkIf (config.desktopEnv.enable && config.personalDesktop.enable) {
    home.packages = [ sendspinPkg ];

    # Voice stays direct. Music uses EasyEffects while it is running, with the
    # explicitly requested physical sink as the fallback outside a desktop login.
    # Remove the old music exclusions without replacing unrelated preferences.
    home.activation.smartSpeakerEffectsBypass = lib.mkIf config.assistSatellite.enable (
      lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        settings="$HOME/.config/easyeffects/db/easyeffectsrc"
        if [ -f "$settings" ]; then
          blocklist="$(${pkgs.kdePackages.kconfig}/bin/kreadconfig6 --file "$settings" --group StreamOutputs --key blocklist)"
          blocklist="$(printf '%s' "$blocklist" | ${pkgs.gnused}/bin/sed -E ':again; s/(^|,)(sendspin-speaker|org\.sendspin\.cli)(,|$)/\1/; t again; s/^,//; s/,$//')"
          for item in home-assistant-voice org.home-assistant.voice; do
            case ",$blocklist," in
              *",$item,"*) ;;
              *) blocklist="''${blocklist:+$blocklist,}$item" ;;
            esac
          done
          ${pkgs.kdePackages.kconfig}/bin/kwriteconfig6 --file "$settings" --group StreamOutputs --key blocklist "$blocklist"
          ${pkgs.kdePackages.kconfig}/bin/kwriteconfig6 --file "$settings" --group Presets --key ignorePresetBlocklist true
        fi
      ''
    );

    # Turns this machine into a real Sendspin playback target for Music
    # Assistant. Unlike the Chromium-wrapped MA web player, this registers a
    # proper, stable MPRIS player (aiosendspin-mpris, identity "Sendspin")
    # that does not unregister itself on pause, so the existing
    # playerctl-driven media keys keep controlling it without any custom
    # keybind changes.
    #
    # First connection to a new server needs manual pairing. The wrapper turns
    # Sendspin's logged PIN into a clickable notification that copies the PIN.
    systemd.user.services.sendspin = {
      Unit = {
        Description = "Sendspin audio player (Music Assistant playback target)";
        After = [ "network-online.target" "pipewire-pulse.service" ];
        Wants = [ "network-online.target" "pipewire-pulse.service" ];
      };
      Service = {
        Type = "simple";
        Slice = "voice.slice";
        # PortAudio uses native PipeWire through ALSA, not PulseAudio. Tag that
        # stream too. EasyEffects may process it during a graphical login;
        # retain a physical target for playback when effects are unavailable.
        Environment = [
          "PIPEWIRE_PROPS=${builtins.toJSON ({
            "application.id" = "org.sendspin.cli";
            "application.name" = "Sendspin";
            "node.name" = "sendspin-speaker";
            "state.restore-target" = false;
          } // lib.optionalAttrs (config.assistSatellite.speaker != "") {
            "target.object" = config.assistSatellite.speaker;
          })}"
        ];
        # Keep remote/player mute separate from the desktop's hardware mute.
        # MPRIS volume controls still operate on Sendspin's software gain.
        ExecStart = "${lib.getExe sendspinWithNotifications} daemon --url ${massSendspinUrl} --hardware-volume false";
        Restart = "on-failure";
        RestartSec = 5;
      };
      Install.WantedBy = [ "default.target" ];
    };
  };
}
