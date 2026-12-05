{ lib, pkgs, ... }:
let
  user = "gusjengis";
  rclone = lib.getExe pkgs.rclone;
  drives = { gdrive = "drive"; onedrive = "onedrive"; };
  perDrive = f: lib.mapAttrsToList f drives;
  staging = name: "/run/cloud-drives/${name}";
  settings = name: "/home/${user}/.local/state/cloud-drives/${name}.conf";

  # Runs inside the user's graphical session. Both providers use the same
  # loopback OAuth port, so serialize setup if both bookmarks get probed.
  authorize = pkgs.writeShellScript "cloud-drive-authorize" ''
    set -eu
    umask 077
    : "''${WAYLAND_DISPLAY:=''${DISPLAY:?Sign in to the desktop before opening a new cloud drive}}"
    cfg=$1
    dir=''${cfg%/*}
    mkdir -p "$dir"
    exec 9>"$dir/oauth.lock"
    ${pkgs.util-linux}/bin/flock 9
    tmp=$(mktemp -d "$dir/.setup.XXXXXX")
    trap 'rm -rf "$tmp"' EXIT
    ${rclone} config create --config "$tmp/remote.conf" --no-output "$2" "$3" config_is_local=true
    mv "$tmp/remote.conf" "$cfg"
  '';
in {
  systemd.tmpfiles.rules = perDrive (name: _: "d ${staging name} 0700 ${user} users -");

  systemd.automounts = perDrive (name: _: {
    where = "/${name}";
    wantedBy = [ "multi-user.target" ];
  });
  systemd.mounts = perDrive (name: _: {
    where = "/${name}";
    what = staging name;
    type = "none";
    options = "bind";
    bindsTo = [ "cloud-${name}.service" ];
    after = [ "cloud-${name}.service" ];
    # Start on access, never in the local-fs boot transaction.
    unitConfig.DefaultDependencies = false;
    conflicts = [ "umount.target" ];
    before = [ "umount.target" ];
  });
  systemd.services = lib.mapAttrs' (name: backend: lib.nameValuePair "cloud-${name}" {
    description = "Mount ${name} as ${user}";
    unitConfig.StopWhenUnneeded = true;
    path = [ pkgs.coreutils pkgs.gnugrep ];
    preStart = ''
      cfg=${settings name}
      if [[ -s $cfg ]]; then
        # Network failures must not replace an existing account or token.
        if error=$(${rclone} about --config "$cfg" ${name}: --retries 1 2>&1); then exit 0; fi
        if ! grep -Eiq 'invalid_grant|token.*(expired and revoked|has been revoked)' <<<"$error"; then
          echo 'Cloud drive unavailable; kept saved credentials' >&2
          exit 1
        fi
      fi
      export XDG_RUNTIME_DIR=/run/user/$(id -u)
      ${pkgs.systemd}/bin/systemd-run --user --wait --collect --quiet \
        --property=RuntimeMaxSec=9min ${authorize} "$cfg" ${name} ${backend}
    '';
    serviceConfig = {
      User = user;
      Type = "notify";
      TimeoutStartSec = "10min";
      UMask = "0077";
      ExecStart = "${rclone} mount --config ${settings name} --vfs-cache-mode writes --umask 077 ${name}: ${staging name}";
      Environment = "PATH=/run/wrappers/bin:/run/current-system/sw/bin";
    };
  }) drives;
}
