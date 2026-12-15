{ pkgs, ... }:
let
  edid = pkgs.runCommand "lg-c4-42-inch-edid" { nativeBuildInputs = [ pkgs.python3 ]; } ''
    python3 ${./lg-c4-edid.py} ${./lg-c4-original.edid.b64} "$out"
  '';
in
{
  # NVIDIA 610 on Linux 6.12 reads the DRM debugfs EDID override, rather than
  # drm.edid_firmware. Set it before the compositor starts, then reprobe.
  # Store-backed data is intentional: display overrides change with rebuilds.
  systemd.services.lg-c4-edid = {
    description = "Correct physical dimensions of PC's 42-inch LG C4";
    wantedBy = [ "multi-user.target" ];
    # PC launches Hyprland from its tty login, not a display manager.
    before = [ "systemd-user-sessions.service" "display-manager.service" ];
    after = [ "systemd-modules-load.service" "sys-kernel-debug.mount" ];
    requires = [ "sys-kernel-debug.mount" ];
    path = [ pkgs.coreutils ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
    };
    script = ''
      for connector in /sys/class/drm/card*-HDMI-A-1; do
        # Never substitute a captured EDID for a different display/firmware.
        if ! cmp -s "$connector/edid" ${edid}/original.bin; then
          continue
        fi
        card=$(basename "$connector")
        card=''${card%-HDMI-A-1}
        index=''${card#card}
        override="/sys/kernel/debug/dri/$index/HDMI-A-1/edid_override"
        test -w "$override"
        cat ${edid}/lg-c4-42.bin > "$override"
        echo detect > "$connector/status"
        cmp "$connector/edid" ${edid}/lg-c4-42.bin
        echo "LG C4 physical size corrected to 930 x 523 mm on $card/HDMI-A-1"
        exit 0
      done
      echo "Captured LG C4 EDID not present; leaving display metadata unchanged"
    '';
  };
}
