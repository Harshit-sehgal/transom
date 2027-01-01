FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends build-essential flex bison autoconf automake gettext perl python3 pkg-config ccache gcc-mingw-w64 g++-mingw-w64 libx11-dev libxext-dev libxi-dev libxrandr-dev libxrender-dev libxcursor-dev libxfixes-dev libxcomposite-dev libxinerama-dev libxkbcommon-dev libxkbregistry-dev libfreetype-dev libfontconfig-dev libgnutls28-dev libvulkan-dev libgl-dev libegl-dev libwayland-dev libpulse-dev libasound2-dev libdbus-1-dev libudev-dev libusb-1.0-0-dev libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev libunwind-dev libkrb5-dev libcups2-dev libsdl2-dev libpcap-dev libpcsclite-dev ca-certificates git
# The headers of Ubuntu 24.04 are those of Linux 6.8. ntsync came with 6.14: without its header, configure leaves the
# fast locks out of Wine and says nothing.
COPY ntsync.h /usr/include/linux/ntsync.h
