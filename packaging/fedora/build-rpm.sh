#!/bin/sh
# Сборка .rpm (Fedora 40+, openSUSE): sh packaging/fedora/build-rpm.sh  →  ~/rpmbuild/RPMS/noarch/dockwatch-*.rpm
set -e
cd "$(dirname "$0")/../.."
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' dockwatch.py)
SRC=$(rpm --eval %_sourcedir); OUT=$(rpm --eval %_rpmdir)  # ~/rpmbuild на Fedora, /usr/src/packages на openSUSE
mkdir -p "$SRC"
git archive --format=tar.gz --prefix="dockwatch-$V/" -o "$SRC/dockwatch-$V.tar.gz" HEAD
rpmbuild -bb --define "ver $V" packaging/fedora/dockwatch.spec
ls "$OUT"/noarch/dockwatch-$V-*.rpm
