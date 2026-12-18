{ pkgs, lib, ... }:
let
  python = pkgs.python3.withPackages (p: [ p.aiohttp ]);
in {
  services.ollama.host = lib.mkForce "127.0.0.1";
  networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ 11434 ];
  systemd.services.qwen4 = {
    wantedBy = [ "multi-user.target" ];
    after = [ "docker.service" ];
    requires = [ "docker.service" ];
    path = [ pkgs.docker pkgs.coreutils ];
    script = builtins.readFile ./qwen-run.sh;
    serviceConfig = {
      Restart = "always";
      RestartSec = 10;
      ExecStop = "${pkgs.docker}/bin/docker stop omega-qwen4";
    };
  };
  systemd.services.qwen-gateway = {
    wantedBy = [ "multi-user.target" ];
    after = [ "ollama.service" "qwen4.service" ];
    serviceConfig = {
      ExecStart = "${python}/bin/python ${./qwen_gateway.py}";
      DynamicUser = true;
      Restart = "always";
    };
  };
}
