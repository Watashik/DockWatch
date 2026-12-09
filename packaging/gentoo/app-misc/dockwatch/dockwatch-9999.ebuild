# Copyright 2026 Watashik
# Distributed under the terms of the MIT License
# Локальный оверлей: скопировать app-misc/dockwatch в /var/db/repos/local, переименовать в dockwatch-<версия>.ebuild
# (или оставить 9999 — из git), ebuild … manifest, emerge app-misc/dockwatch

EAPI=8
PYTHON_COMPAT=( python3_{11..13} )
inherit python-single-r1 udev xdg

DESCRIPTION="Live port map of your docking station and laptop (ThinkPad style)"
HOMEPAGE="https://github.com/Watashik/DockWatch"
if [[ ${PV} == 9999 ]]; then
	inherit git-r3
	EGIT_REPO_URI="https://github.com/Watashik/DockWatch.git"
else
	SRC_URI="https://github.com/Watashik/DockWatch/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz"
	S="${WORKDIR}/DockWatch-${PV}"
	KEYWORDS="~amd64 ~arm64"
fi
LICENSE="MIT"
SLOT="0"
REQUIRED_USE="${PYTHON_REQUIRED_USE}"

RDEPEND="${PYTHON_DEPS}
	$(python_gen_cond_dep 'dev-python/pyside:6[gui,network,svg,widgets,${PYTHON_USEDEP}]')"

src_install() {
	insinto /usr/share/dockwatch
	doins -r dockwatch.py profiles data CHANGELOG.md  # программа ищет profiles/ рядом с собой
	fperms +x /usr/share/dockwatch/dockwatch.py
	python_fix_shebang "${ED}"/usr/share/dockwatch/dockwatch.py
	dosym ../share/dockwatch/dockwatch.py /usr/bin/dockwatch
	domenu data/dockwatch.desktop
	doicon -s scalable data/dockwatch.svg
	udev_dorules data/99-dockwatch.rules
}

pkg_postinst() {
	xdg_pkg_postinst
	udev_reload
}

pkg_postrm() {
	xdg_pkg_postrm
	udev_reload
}
