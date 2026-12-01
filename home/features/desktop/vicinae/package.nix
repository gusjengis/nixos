{
  pkgs,
  upstream,
  remoteOnly ? false,
}:
pkgs.buildCache.cmake (
  upstream.overrideAttrs (old: {
    patches =
      (old.patches or [ ])
      ++ [
        ./spotlight-layout.patch
        ./spotlight-glass.patch
        ./spotlight-suggestion.patch
        ./spotlight-placement.patch
        ./spotlight-parity.patch
        ./spotlight-command-suggestions.patch
        ./icon-refresh.patch
        ./workspace-tracking.patch
        ./launch-identity.patch
      ]
      ++ pkgs.lib.optional remoteOnly ./dmenu-icons.patch;
    postPatch = (old.postPatch or "") + ''
      substituteInPlace src/server/src/ui/qml/launcher/LauncherWindowLayerShell.qml \
        --replace-fail 'searchBarHeight: 52' 'searchBarHeight: 55' \
        --replace-fail 'LayerShell.Window.exclusionZone: 0' 'LayerShell.Window.exclusionZone: -1' \
        --replace-fail 'screen.height - 37' 'screen.height - 30' \
        --replace-fail 'menu bar occupies top 37px' 'menu bar occupies top 30px' \
        --replace-fail 'Window.margins.top: 37' 'Window.margins.top: 30'
    '';
  })
)
