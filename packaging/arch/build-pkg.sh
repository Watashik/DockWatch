#!/bin/sh
# Сборка пакета Arch (.pkg.tar.zst) из текущего дерева: sh packaging/arch/build-pkg.sh → ./dockwatch-*.pkg.tar.zst
# (в отличие от packaging/aur/PKGBUILD, который берёт тег с GitHub). Запускать не от root: makepkg этого не позволяет.
set -e
cd "$(dirname "$0")/../.."
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' dockwatch.py)
B=$(mktemp -d)
git archive --format=tar.gz --prefix="dockwatch-$V/" -o "$B/dockwatch-$V.tar.gz" HEAD
sed -e "s/^pkgver=.*/pkgver=$V/" \
    -e "s|^source=.*|source=(\"dockwatch-\$pkgver.tar.gz\")|" \
    -e "s|^makedepends=.*|makedepends=()|" \
    -e 's|cd "$srcdir/$pkgname"|cd "$srcdir/$pkgname-$pkgver"|' packaging/aur/PKGBUILD > "$B/PKGBUILD"
(cd "$B" && makepkg -f --nodeps --noconfirm >/dev/null)
cp "$B"/dockwatch-"$V"-*.pkg.tar.zst .
rm -rf "$B"
ls dockwatch-"$V"-*.pkg.tar.zst
