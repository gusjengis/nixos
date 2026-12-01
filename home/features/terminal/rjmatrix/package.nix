{ pkgs, inputs }:
pkgs.buildCache.rust (
  pkgs.rustPlatform.buildRustPackage {
    pname = "rjmatrix";
    version = "1.0.7";
    src = inputs.rmatrix.outPath;
    cargoLock.lockFile = "${inputs.rmatrix.outPath}/Cargo.lock";
  }
)
