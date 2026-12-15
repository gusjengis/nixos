{
  config,
  pkgs,
  lib,
  inputs,
  ...
}:

{
  options = {
    homeAssistant.enable = lib.mkEnableOption "enables hyprland";
  };

  config = lib.mkIf config.homeAssistant.enable {
    virtualisation.oci-containers = {
      backend = "podman";
      containers.homeassistant = {
        volumes = [
          "home-assistant:/config"
          "/run/dbus:/run/dbus:ro"
        ];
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
