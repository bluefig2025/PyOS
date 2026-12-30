#!/bin/bash
set -eu
. /etc/os-release
if [ "$ID" != debian ] || [ "${VERSION_ID:-}" != 13 ]; then
    echo "Use the Debian 13 container described in BUILDING.md for this host ($ID)." >&2
    exit 2
fi
asroot=()
if (( EUID )); then asroot=(sudo); fi
base="curl ca-certificates xz-utils build-essential binutils python3 gnu-efi xorriso dosfstools mtools make"
apps="python3.13 libpython3.13 libpython3.13-stdlib openssl libssl-dev libffi-dev pkg-config libsqlite3-dev libbz2-dev liblzma-dev zlib1g-dev libudev1 libnss3 fonts-dejavu-core xvfb x11-apps x11-utils x11-xkb-utils xkb-data xfonts-base libxtst6 libxext-dev libxfixes-dev libxrandr-dev libglx-mesa0 libgl1-mesa-dri mesa-utils x11-xserver-utils libx11-dev libxmu6 qt6-qpa-plugins libqt6webenginecore6 procps util-linux tzdata"
if [[ ${PROFILE:-full} == minimal ]];then apps="";fi
"${asroot[@]}" apt-get update
"${asroot[@]}" apt-get install -y --no-install-recommends $base $apps
