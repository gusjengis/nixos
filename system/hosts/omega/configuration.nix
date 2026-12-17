{ config, pkgs, ... }:

{
  imports = [
    ./hardware-configuration.nix
    ./forgejo.nix
    ./nix_build_farm_server.nix
    ./wallpaper_fetch.nix
    ./notes.nix
    ./qwen.nix
  ];

  system.stateVersion = "25.11";
  dataDrive.client.enable = true;
  git.enable = true;
  grub.enable = true;
  hyprland.enable = false;
  nvidia.enable = true;
  gpu-unlock.enable = true;
  nvim.enable = true;

  # Private git forge for the fleet, plus the nightly job that feeds the
  # wallpaper library it now holds. This is the fastest machine and already
  # serves the binary cache, so compute-shaped services belong here rather than
  # on alpha.
  forge.enable = true;
  wallpaperFetch.enable = true;

  # Synced copy of the Obsidian vault; disabled — it needed the Jina v5
  # embedders that no longer reside here. Re-enable with ollama.embedders.
  notesPipeline.enable = false;

  # Fleet inference host. The nightly wallpaper job asks it which part of the
  # day each new image belongs to, and
  # the Supernote OCR on alpha and the note normalizer (notes.nix) use it too,
  # so this has to be the box with the 24 GB card on it.
  #
  # Keep Ollama available locally for non-Qwen models and embeddings.
  ollama.enable = true;
  ollama.port = 11435;

  repo.networkmanager.enable = true;
  tailscale.enable = true;
  virtual-machines.enable = false;
}
