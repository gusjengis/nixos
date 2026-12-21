# Main desktop.
{ pkgs, ... }:
{
  imports = [ ./office-display ];

  assistSatellite = {
    enable = true;
    name = "PC Voice Assistant";
    macAddress = "02:48:41:00:00:01";
    microphone = "alsa_input.usb-Insta360_Insta360_Link_2_Pro-02.mono-fallback";
    speaker = "alsa_output.usb-MONOPRICE_MONOLITH_HPA-00.analog-stereo";
    deviceId = "f145ab0088e03018b7837ad860944568";
    entityId = "assist_satellite.pc_voice_assistant";
  };

  laptop.enable = false;

  gaming.enable = true;
  bambu.enable = true;
  windowsVm.enable = true;
  mediaEditing.enable = true;

  # Keep audio processing outside the desktop scope frozen by the night policy.
  # Stop effects on logout; Sendspin's physical target remains its fallback.
  systemd.user.services.easyeffects = {
    Unit = {
      Description = "EasyEffects music processing";
      After = [ "graphical-session.target" "pipewire.service" ];
      PartOf = [ "graphical-session.target" ];
    };
    Service = {
      ExecStart = "${pkgs.easyeffects}/bin/easyeffects --service-mode";
      Slice = "voice.slice";
      Restart = "on-failure";
      RestartSec = 2;
    };
    Install.WantedBy = [ "graphical-session.target" ];
  };

  home.packages = [
    pkgs.easyeffects
    pkgs.arduino
    pkgs.android-studio
    (pkgs.callPackage ../../features/applications/insta360-link/package.nix { })
  ];
}
