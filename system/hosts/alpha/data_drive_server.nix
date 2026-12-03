{ ... }:

{
  # Removable Hippo partition: preserve its contents and tolerate absence at boot.
  boot.supportedFilesystems = [ "ntfs3" ];
  fileSystems."/data/Hippo" = {
    device = "/dev/disk/by-uuid/AC926FBA926F8822";
    fsType = "ntfs3";
    # NTFS has no Linux boot-time fsck implementation.
    noCheck = true;
    options = [
      "uid=1000"
      "gid=100"
      "umask=0022"
      "noatime"
      "nofail"
      "x-systemd.device-timeout=10s"
      "x-systemd.requires-mounts-for=/data"
    ];
  };

  services.nfs.server = {
    enable = true;
    # NFSv4 only; v3 would need rpcbind/mountd and extra ports.
    # all_squash maps every client to gusjengis:users, keeping ownership
    # uniform regardless of which machine wrote a file.
    exports = ''
      /data 100.64.0.0/10(rw,no_subtree_check,all_squash,anonuid=1000,anongid=100)
      /data/Hippo 100.64.0.0/10(rw,no_subtree_check,all_squash,anonuid=1000,anongid=100,mountpoint)
    '';
  };

  services.nfs.settings.nfsd = {
    vers3 = false;
    vers4 = true;
    "vers4.0" = false;
    "vers4.1" = true;
    "vers4.2" = true;
  };

  # Only reachable over Tailscale, invisible to LAN and internet.
  networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ 2049 ];
}
