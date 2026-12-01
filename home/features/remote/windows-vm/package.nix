{ pkgs }:
# Nixpkgs leaves the MS-RDPECAM client disabled by default.
pkgs.buildCache.cmake (
  pkgs.freerdp.overrideAttrs (old: {
    cmakeFlags = (old.cmakeFlags or [ ]) ++ [ "-DCHANNEL_RDPECAM_CLIENT=ON" ];
  })
)
