{
  config,
  pkgs,
  inputs,
  lib,
  ...
}:
let
  rjmatrix = pkgs.fleetBuilds.select "rjmatrix" (import ./package.nix { inherit pkgs inputs; });
in
{
  config = lib.mkIf config.desktopEnv.enable {
    home.packages = [ rjmatrix ];

    programs.bash.shellAliases.matrix = "rjmatrix";
  };
}
