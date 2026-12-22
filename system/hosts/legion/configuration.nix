{ pkgs, ... }:
{
  nvidia.enable = true;
  virtual-machines.enable = true;
  # Run outside the graphical session so a frozen compositor cannot stall recovery.
  systemd.timers.kitchen-display = {
    wantedBy = [ "timers.target" ];
    timerConfig = { OnBootSec = "45s"; OnUnitInactiveSec = "15s"; AccuracySec = "1s"; };
  };
  systemd.services.kitchen-display = {
    path = [ pkgs.util-linux pkgs.jq pkgs.gnugrep ];
    serviceConfig = { Type = "oneshot"; RuntimeDirectory = "kitchen-display"; RuntimeDirectoryPreserve = "yes"; TimeoutStartSec = 20; };
    script = ''
      sid=$(loginctl show-seat seat0 -p ActiveSession --value)
      [[ $sid =~ ^[0-9]+$ ]] || exit 0
      [[ $(loginctl show-session "$sid" -p TTY --value) == tty1 ]] || exit 0
      [[ $(loginctl show-session "$sid" -p Name --value) == gusjengis ]] || exit 0
      scope=session-$sid.scope
      if [[ $(systemctl show "$scope" -p FreezerState --value) == frozen ]]; then
        echo "Thawing kitchen display $scope"
        systemctl thaw "$scope"
      fi
      check() {
        timeout -k 1 4 runuser -u gusjengis -- env XDG_RUNTIME_DIR=/run/user/1000 \
          /home/gusjengis/.nix-profile/bin/hyprctl -i 0 -j "$1"
      }
      healthy() {
        check monitors | jq -e 'length > 0' >/dev/null || return 1
        # Standby can disconnect HDMI. A presence blackout retains the clock layer.
        grep -qx connected /sys/class/drm/card*-HDMI-A-1/status || return 0
        check monitors | jq -e 'any(.[]; .name == "HDMI-A-1" and .dpmsStatus)' >/dev/null || return 1
        check layers | jq -e 'any(."HDMI-A-1".levels[][]; .namespace == "legion-clock")' >/dev/null
      }
      failures=/run/kitchen-display/failures
      if healthy; then
        rm -f "$failures"
      else
        echo "$sid" >> "$failures"
        if [[ $(grep -cx "$sid" "$failures") -ge 3 ]]; then
          echo "Kitchen output unavailable for three checks; restarting tty1 session $sid"
          rm -f "$failures"
          loginctl terminate-session "$sid"
        fi
      fi
    '';
  };
  system.stateVersion = "25.05";
}
