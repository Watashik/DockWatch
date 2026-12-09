# Nix/NixOS: nix profile install github:Watashik/DockWatch  (или nix run github:Watashik/DockWatch)
# NixOS-модуль не нужен: правило udev для точки на крышке ThinkPad — services.udev.packages = [ dockwatch ];
{ lib, stdenvNoCC, python3, makeWrapper, qt6, pulseaudio, networkmanager, bluez, udisks2, power-profiles-daemon, src, version }:
stdenvNoCC.mkDerivation {
  pname = "dockwatch";
  inherit version src;
  nativeBuildInputs = [ makeWrapper qt6.wrapQtAppsHook ];
  buildInputs = [ qt6.qtbase qt6.qtwayland qt6.qtsvg ];
  dontBuild = true;
  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/dockwatch $out/bin $out/share/applications $out/share/icons/hicolor/scalable/apps $out/lib/udev/rules.d
    cp -r dockwatch.py profiles data CHANGELOG.md $out/share/dockwatch/
    install -m644 data/dockwatch.desktop $out/share/applications/
    install -m644 data/dockwatch.svg $out/share/icons/hicolor/scalable/apps/
    install -m644 data/99-dockwatch.rules $out/lib/udev/rules.d/
    makeWrapper ${python3.withPackages (p: [ p.pyside6 ])}/bin/python3 $out/bin/dockwatch \
      --add-flags $out/share/dockwatch/dockwatch.py \
      --prefix PATH : ${lib.makeBinPath [ pulseaudio networkmanager bluez udisks2 power-profiles-daemon ]} \
      ''${qtWrapperArgs[@]}
    runHook postInstall
  '';
  dontWrapQtApps = true;
  meta = with lib; {
    description = "Live port map of your docking station and laptop (ThinkPad style)";
    homepage = "https://github.com/Watashik/DockWatch";
    license = licenses.mit;
    platforms = platforms.linux;
    mainProgram = "dockwatch";
  };
}
