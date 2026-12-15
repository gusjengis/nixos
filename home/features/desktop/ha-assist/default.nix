{ pkgs, ... }:
let
  python = pkgs.python3.withPackages (p: [ p.requests ]);
in
{
  home.packages = [
    (pkgs.writeShellApplication {
      name = "ha-assist";
      runtimeInputs = [ pkgs.pipewire pkgs.mpv pkgs.libnotify ];
      runtimeEnv = {
        ASSIST_MIC = "alsa_input.usb-Insta360_Insta360_Link_2_Pro-02.mono-fallback";
        ASSIST_ASR = "http://alpha:8765/transcribe";
        ASSIST_HA = "http://t470:8123";
        ASSIST_TTS = "tts.google_translate_en_com";
      };
      text = ''exec ${python}/bin/python ${./assist.py} "$@"'';
    })
  ];
}
