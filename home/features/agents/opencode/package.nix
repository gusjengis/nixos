{
  pkgs,
  inputs,
  repoRoot,
}:
let
  native = pkgs.fleetBuilds.select "opencode-legacy" (import ./legacy-package.nix {
    upstream = inputs.opencode.packages.${pkgs.stdenv.hostPlatform.system}.default;
  });
  launcher = pkgs.writeShellApplication {
    name = "opencode";
    runtimeInputs = [
      pkgs.python3
      pkgs.tmux
    ];
    text = ''
      exec python3 -B "${repoRoot}/home/features/desktop/contexts/context_chat_library.py" launch ${native}/bin/opencode "$@"
    '';
  };
  chats = pkgs.writeShellApplication {
    name = "opencode-context-chats";
    runtimeInputs = [
      pkgs.python3
      launcher
    ];
    text = ''
      exec python3 -B "${repoRoot}/home/features/desktop/contexts/context_chat_library.py" "$@"
    '';
  };
in
{
  inherit native launcher chats;
}
