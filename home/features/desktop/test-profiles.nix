# nix eval --impure --json --file home/features/desktop/test-profiles.nix
let
  flake = builtins.getFlake ("path:" + toString ../../..);
  conference = flake.homeConfigurations.agc-conference.config;
  workstation = flake.homeConfigurations.mac.config;
  appliance = flake.homeConfigurations.legion.config;
  withoutContexts =
    (flake.homeConfigurations.mac.extendModules {
      modules = [ { desktopContexts.enable = false; } ];
    }).config;
  names = c: map (p: p.pname or p.name) c.home.packages;
  absent = list: c: builtins.all (name: !(builtins.elem name (names c))) list;
  present = list: c: builtins.all (name: builtins.elem name (names c)) list;
  contextServices = [
    "desktop-contexts"
    "context-checkpoint"
    "context-shutdown-barrier"
  ];
in
assert conference.desktopEnv.enable;
assert !conference.desktopContexts.enable;
assert !conference.personalDesktop.enable;
assert !conference.dev.enable;
assert present [
  "hyprland"
  "supernote-mirror"
  "lazygit"
  "tmux"
  "nvim-config-sync"
  "wallpaperctl"
  "freerdp"
  "chromium"
] conference;
assert absent [
  "zoom"
  "opencode"
  "claude-code"
  "mailspring"
  "mailspring-after-tray"
  "vesktop"
  "slack"
  "1password"
  "obsidian"
  "handy"
  "sendspin"
  "obs-studio"
  "f3d"
  "wine-wow64"
  "ventoy"
  "Vial"
  "contextctl"
  "context-checkpoint"
  "quickshell-ai-usage"
  "zulu-ca-jdk"
  "direnv"
] conference;
assert builtins.all (
  name: !(builtins.hasAttr name conference.systemd.user.services)
) contextServices;
assert !(builtins.hasAttr "context-checkpoint" conference.systemd.user.timers);
assert conference.home.sessionVariables.SYNC_REPO_GROUPS == "core,desktop";
assert conference.programs.git.package.pname == "git";
assert !conference.programs.direnv.enable;
assert builtins.hasAttr "applications/webapp-supernote.desktop" conference.xdg.dataFile;
assert !conference.nativeZoom.enable;
assert conference.xdg.desktopEntries.zoom.name == "Zoom";
assert
  builtins.match ".*--app=https://app.zoom.us/wc/home[?]ref_from=waffle_home.*" conference.xdg.desktopEntries.zoom.exec
  != null;
assert workstation.nativeZoom.enable;
assert
  builtins.fromJSON conference.xdg.dataFile."quickshell/features.json".text == {
    contexts = false;
    personal = false;
    development = false;
  };
assert
  workstation.desktopContexts.enable && workstation.personalDesktop.enable && workstation.dev.enable;
assert withoutContexts.personalDesktop.enable && withoutContexts.dev.enable;
assert builtins.all (
  name: !(builtins.hasAttr name withoutContexts.systemd.user.services)
) contextServices;
assert !(builtins.fromJSON withoutContexts.xdg.dataFile."quickshell/features.json".text).contexts;
assert builtins.all (name: builtins.hasAttr name workstation.systemd.user.services) contextServices;
assert present [
  "contextctl"
  "context-checkpoint"
  "mailspring"
  "opencode"
  "claude-code"
] workstation;
assert absent [ "linux-wallpaperengine" ] conference;
assert absent [ "linux-wallpaperengine" ] workstation;
assert appliance.hyprland.appliance.enable && !appliance.desktopEnv.enable;
assert !appliance.desktopContexts.enable && !appliance.personalDesktop.enable;
assert appliance.xdg.configFile.hypr.source == flake.homeConfigurations.pc.config.xdg.configFile.hypr.source;
assert builtins.hasAttr "hyprlandHostConfig" appliance.home.activation;
assert !(builtins.hasAttr "tailscale-tray" appliance.systemd.user.services);
assert present [ "hyprland" "hyprpaper" "quickshell" "wallpaperctl" ] appliance;
{
  appliance = "PASS: Legion shares the Hyprland core without desktop services";
  conference = "PASS: meeting apps/core utilities retained; contexts/personal/development disabled";
  workstation = "PASS: existing desktop contexts and workstation packages retained";
  independent = "PASS: desktopContexts can be disabled on another host without disabling personal/development modules";
  wallpaper = "PASS: linux-wallpaperengine absent from both profiles";
}
