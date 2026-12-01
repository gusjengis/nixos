{
  description = "Home Manager Flake";

  inputs = {
    nixpkgs.url = "nixpkgs/nixpkgs-unstable";
    # Update Obsidian independently: nix flake update nixpkgs-obsidian && rehome
    nixpkgs-obsidian.url = "nixpkgs/nixpkgs-unstable";
    # Stock Handy includes the modifier-release fix; update independently so
    # removing our Rust patch does not require a fleet-wide nixpkgs upgrade.
    nixpkgs-handy.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    # Keep system and Home Manager package sets independent during migration.
    nixpkgs-system.url = "github:NixOS/nixpkgs/nixos-unstable";
    lanzaboote = {
      url = "github:nix-community/lanzaboote/v1.2.0";
      inputs.nixpkgs.follows = "nixpkgs-system";
    };
    disko = {
      url = "github:nix-community/disko";
      inputs.nixpkgs.follows = "nixpkgs-system";
    };
    apple-silicon.url = "github:nix-community/nixos-apple-silicon";
    home-manager.url = "github:nix-community/home-manager";
    home-manager.inputs.nixpkgs.follows = "nixpkgs";
    supernote-tool.url = "github:jya-dev/supernote-tool/c1019f1c290ed5b586a9518978dbb78240b882d3";
    nix-flatpak.url = "github:gmodena/nix-flatpak";
    rmatrix.url = "github:RoastBeefer00/rmatrix";
    claude-code-nix = {
      url = "github:sadjow/claude-code-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Hyprland, built from a personal fork rather than nixpkgs.
    #
    # Tracks a branch, so `nix flake update hyprland && rehome` moves every
    # machine to whatever that branch points at now. To go back to upstream,
    # change this URL to github:hyprwm/Hyprland/main for the dev channel or to
    # a tag like github:hyprwm/Hyprland/v0.57.0 for a release.
    #
    # Its nixpkgs is deliberately NOT made to follow ours. Hyprland pins the
    # nixpkgs it is tested against, and overriding that is the usual cause of
    # compile failures when nixpkgs-unstable drifts.
    hyprland = {
      url = "github:gusjengis/Hyprland/personal";
    };
    hyprpicker.url = "github:gusjengis/hyprpicker/feature/format-cycling";
    vicinae = {
      url = "github:gusjengis/vicinae";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Keep the package set tested by the fork's Nix packaging.
    strata.url = "github:gusjengis/strata/build/1-nix-packaging";
    strata-source = {
      url = "github:gusjengis/strata/feat/finder-skin";
      flake = false;
    };
    # Caveman skill suite for OpenCode (output-token compression).
    # Update to latest: nix flake update caveman && rehome
    caveman = {
      url = "github:JuliusBrussee/caveman";
      flake = false;
    };
    # TypeSafe agent skill (how to build with Jev) for OpenCode.
    # Update to latest: nix flake update typesafe-skills && rehome
    typesafe-skills = {
      url = "github:typesafe-ai/skills";
      flake = false;
    };
    # OpenCode release, ahead of the nixpkgs package.
    # Update to latest: edit tag below, then: nix flake update opencode && rehome
    opencode = {
      url = "github:anomalyco/opencode/v1.19.3";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Keep V1 available for original-database exports and rollback during V2 migration.
    opencode-v2.url = "github:anomalyco/opencode/v2.2.6";
  };

  outputs =
    {
      nixpkgs,
      nixpkgs-system,
      home-manager,
      ...
    }@inputs:
    let
      lib = nixpkgs.lib;
      repoRoot = "/etc/nixos";

      # Every machine this configuration is deployed to. Generated management
      # commands retain their roster key so runtime hostname drift is harmless.
      hosts = import ./system/hosts;

      systemHosts = lib.filterAttrs (_: host: host.systemManaged or true) hosts;

      pkgsFor =
        system:
        import nixpkgs {
          inherit system;
          overlays = [
            # Make the flake inputs reachable from any module through `pkgs`.
            (final: prev: {
              inputs = inputs;
              buildCache = import ./home/packages/build-cache.nix { pkgs = final; };
              fleetHyprlandPackages =
                let
                  upstream = inputs.hyprland.packages.${system};
                  patched = upstream.hyprland.overrideAttrs (old: {
                    patches = (old.patches or [ ]) ++ lib.optional final.stdenv.hostPlatform.isAarch64
                      ./home/features/desktop/hyprland/portable-layer-render.patch;
                  });
                in upstream // { hyprland = final.buildCache.cmake patched; };
              handy = (import inputs.nixpkgs-handy {
                inherit system;
                config.allowUnfree = true;
              }).handy;
              strata =
                let
                  source = inputs.strata-source;
                  manifest = builtins.fromTOML (builtins.readFile "${source}/Cargo.toml");
                  strataPkgs = inputs.strata.inputs.nixpkgs.legacyPackages.${system};
                in
                final.buildCache.rust (inputs.strata.packages.${system}.default.overrideAttrs (oldAttrs: {
                  version = manifest.package.version;
                  src = source;
                  patches = (oldAttrs.patches or [ ]) ++ [
                    ./home/features/desktop/strata/finder-toolbar.patch
                    ./home/features/desktop/strata/wallpaper-tint.patch
                    ./home/features/desktop/strata/desktop-affinity.patch
                  ];
                  cargoDeps = strataPkgs.rustPlatform.importCargoLock {
                    lockFile = "${source}/Cargo.lock";
                  };
                  postPatch = ''
                    cp ${./home/features/desktop/strata/wallpaper-tint.rs} src/ui/wallpaper_tint.rs
                    substituteInPlace src/finder.css src/ui/compositor_glass.rs \
                      --replace-fail '@finder_content' 'var(--finder-content, @finder_content)'
                    substituteInPlace src/finder.css \
                      --replace-fail 'background-color: #303030;' 'background-color: var(--finder-footer, #303030);'
                  '';
                  STRATA_BUILD_COMMIT = source.rev;
                  STRATA_UPDATER = "disabled";
                  STRATA_TRUSTED_COMMAND_PATH = strataPkgs.lib.makeBinPath [
                    strataPkgs.bubblewrap
                    strataPkgs.ffmpeg
                    strataPkgs.ffmpegthumbnailer
                    strataPkgs.imagemagick
                    strataPkgs.libraw
                    strataPkgs.squashfsTools
                    strataPkgs.util-linux
                    strataPkgs.coreutils
                    strataPkgs.fontconfig
                    strataPkgs.xdg-utils
                  ];
                }));
              obsidian = (import inputs.nixpkgs-obsidian {
                inherit system;
                config.allowUnfree = true;
              }).obsidian;
            })
          ];
          config.allowUnfree = true;
        };

      homeConfigurationFor =
        hostName: host:
        home-manager.lib.homeManagerConfiguration {
          pkgs = pkgsFor host.system;
          extraSpecialArgs = {
            inherit
              inputs
              hosts
              hostName
              repoRoot
              ;
          };
          modules = [
            inputs.nix-flatpak.homeManagerModules.nix-flatpak
            ./home
          ];
        };

      systems = lib.unique (lib.mapAttrsToList (_: host: host.system) hosts);

      # Editor tooling for this repository. Neovim reads it through direnv
      # (.envrc), so language servers and formatters come from the flake that
      # owns the project instead of from a global, unpinned install.
      devShellFor =
        system:
        let
          pkgs = pkgsFor system;
        in
        pkgs.mkShell {
          packages = with pkgs; [
            nil # Nix
            nixfmt
            lua-language-server # Neovim config, Hyprland config
            stylua
            qt6.qtdeclarative # qmlls, for quickshell
            python3
            ruff # quickshell helper scripts
            bash-language-server
            shellcheck
          ];
        };

      nixosConfigurationFor =
        hostName: host:
        let
          hostDir = ./system/hosts + "/${hostName}";

          # Machines installed by `nix run .#install` have no generated
          # hardware-configuration.nix: Disko owns their `fileSystems` and
          # Facter supplies their kernel and initrd modules. The machines that
          # predate the installer keep theirs, so this import stays optional
          # rather than becoming required of new hosts.
          generatedHardware = hostDir + "/hardware-configuration.nix";
        in
        nixpkgs-system.lib.nixosSystem {
          system = host.system;
          specialArgs = {
            inherit inputs hosts hostName;
            system = host.system;
          };
          modules = [
            inputs.disko.nixosModules.disko
            {
              hardware.facter.reportPath = hostDir + "/facter.json";
            }
            (hostDir + "/disk.nix")
          ]
          ++ lib.optional (builtins.pathExists generatedHardware) generatedHardware
          ++ [
            (hostDir + "/configuration.nix")
            ./system/modules
          ];
        };

      # The installer's question list. See system/install/catalog.nix: this is
      # derived from the evaluated option trees, so it cannot describe a module
      # that no longer exists.
      catalog = import ./system/install/catalog.nix {
        inherit lib;
        sourceRoot = ./.;
        roles = import ./system/install/roles.nix;
      };

      roleCatalogFor =
        hostName: host:
        catalog.forHost {
          inherit hostName;
          meta = host;
          nixosOptions =
            if systemHosts ? ${hostName} then self.nixosConfigurations.${hostName}.options else { };
          homeOptions = self.homeConfigurations.${hostName}.options;
        };

      installerFor =
        system:
        (pkgsFor system).callPackage ./system/install/package.nix {
          repoUrl = "https://github.com/gusjengis/nixos.git";
        };

      installerIso =
        (nixpkgs-system.lib.nixosSystem {
          system = "x86_64-linux";
          modules = [
            "${nixpkgs-system}/nixos/modules/installer/cd-dvd/installation-cd-minimal.nix"
            ./system/install/iso.nix
            { environment.systemPackages = [ (installerFor "x86_64-linux") ]; }
          ];
        }).config.system.build.isoImage;

      self = {
        homeConfigurations = lib.mapAttrs homeConfigurationFor hosts;
        nixosConfigurations = lib.mapAttrs nixosConfigurationFor systemHosts;

        roleCatalogs = lib.mapAttrs roleCatalogFor hosts;

        # Facts the installer needs before any host configuration exists.
        installer = {
          # What a machine installed today should pin `system.stateVersion` to.
          # Read from the system nixpkgs rather than hardcoded, so it cannot go
          # stale the way a literal in a template would.
          stateVersion = nixpkgs-system.lib.trivial.release;
        };

        packages = lib.genAttrs systems (
          system:
          {
            install = installerFor system;
          }
          // lib.optionalAttrs (system == "x86_64-linux") {
            install-iso = installerIso;
            # Cross builds have different dependency closures from native ARM.
            # Validate these explicitly on Omega before promoting a package
            # from the cached-QEMU fallback used by the Mac configuration.
            arm-cross-chromium =
              let
                cross = import nixpkgs {
                  localSystem = system;
                  crossSystem = "aarch64-unknown-linux-gnu";
                  config.allowUnfree = true;
                };
              in import ./home/features/applications/chromium/package.nix {
                pkgs = cross // { buildCache = import ./home/packages/build-cache.nix { pkgs = cross; }; };
              };
            arm-cross-tmux =
              let
                cross = import nixpkgs {
                  localSystem = system;
                  crossSystem = "aarch64-unknown-linux-gnu";
                };
              in import ./home/features/terminal/tmux/package.nix { pkgs = cross; };
          }
        );

        apps = lib.genAttrs systems (system: {
          install = {
            type = "app";
            program = lib.getExe (installerFor system);
            meta.description = "Install this configuration onto this machine";
          };
          default = self.apps.${system}.install;
        });

        devShells = lib.genAttrs systems (system: {
          default = devShellFor system;
        });

        checks = lib.genAttrs systems (
          system:
          let
            pkgs = pkgsFor system;

            hostsFor = lib.filterAttrs (_: host: host.system == system) hosts;
          in
          {
            # Builds the installer, which also runs its tests.
            installer = installerFor system;
            compiler-cache = pkgs.callPackage ./home/packages/build-cache-check.nix { };
            compiler-cache-make = pkgs.callPackage ./home/packages/build-cache-make-check.nix { };

            installer-lint = pkgs.runCommand "installer-lint" { nativeBuildInputs = [ pkgs.ruff ]; } ''
              cd ${./system/install/installer}
              ruff check --no-cache .
              ruff format --no-cache --check .
              touch $out
            '';

            # Evaluating every host's catalog is what enforces the consistency
            # assertions in system/install/catalog.nix, so `nix flake check`
            # catches metadata that names a module which has been renamed away.
            role-catalogs = pkgs.writeTextFile {
              name = "role-catalogs";
              text = builtins.toJSON (lib.mapAttrs (name: _: self.roleCatalogs.${name}) hostsFor);
            };
          }
        );
      };
    in
    self;
}
