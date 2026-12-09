{
  description = "DockWatch — live port map of your docking station and laptop";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = f: nixpkgs.lib.genAttrs systems (s: f nixpkgs.legacyPackages.${s});
      version = builtins.head (builtins.match ".*\nVERSION = \"([^\"]+)\".*" (builtins.readFile ./dockwatch.py));
    in {
      packages = forAll (pkgs: rec {
        dockwatch = pkgs.callPackage ./packaging/nix/package.nix { src = self; inherit version; };
        default = dockwatch;
      });
      apps = forAll (pkgs: { default = { type = "app"; program = "${self.packages.${pkgs.system}.default}/bin/dockwatch"; }; });
    };
}
