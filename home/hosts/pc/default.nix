# Main desktop.
{ pkgs, ... }:
{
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

  home.packages = [
    pkgs.easyeffects
    pkgs.arduino
    pkgs.android-studio
    (pkgs.callPackage ../../features/applications/insta360-link/package.nix { })
  ];
}
