#!/bin/bash
set -euo pipefail
mkdir -p build/apps/debs
cd build/apps/debs
for pkg in python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets \
 libpyside6-py3-6.8 libshiboken6-py3-6.8 libqt6core6t64 libqt6gui6 libqt6widgets6 \
 libqt6dbus6 qt6-qpa-plugins python3-pip-whl libb2-1 libdouble-conversion3 libmd4c0 libpcre2-16-0;do
  if ! compgen -G "$pkg"'_*.deb' >/dev/null;then apt-get download "$pkg";fi
  dpkg-deb -x "$pkg"_*.deb ../staging
done
wheel=packaging-25.0-py3-none-any.whl
if [[ ! -f $wheel ]];then
 curl -fsSL --retry 3 "https://files.pythonhosted.org/packages/20/12/38679034af332785aac8774540895e234f4d07f7545804097de4b666afd8/$wheel" -o "$wheel"
fi
echo "29572ef2b1f17581046b3a2227d5c611fb25ec70ca1ba8554b24b0e69331a484  $wheel"|sha256sum -c -
