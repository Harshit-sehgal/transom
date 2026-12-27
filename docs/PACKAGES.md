# Packages

The programs that `install.sh` asks for are the first line of each list. The libraries are what the Windows apps use for
windows, sound, pictures, video and the network. A normal desktop has nearly all of them.

## Debian 13, Ubuntu 24.04 and their relatives

    sudo apt install bubblewrap xdg-dbus-proxy python3 openssl cabextract zstd curl fontconfig \
      libnotify-bin xdg-user-dirs desktop-file-utils \
      libx11-6 libxext6 libxkbcommon0 libxkbregistry0 libxcursor1 libxfixes3 libxi6 libxinerama1 libxrandr2 \
      libxcomposite1 libxrender1 libxxf86vm1 libwayland-client0 libwayland-egl1 libegl1 libgl1 libvulkan1 \
      libasound2t64 libpulse0 libgstreamer1.0-0 libgstreamer-plugins-base1.0-0 gstreamer1.0-plugins-good \
      gstreamer1.0-libav libusb-1.0-0 libpcap0.8t64 libpcsclite1 libkrb5-3 libcups2t64 libgnutls30t64 \
      libsdl2-2.0-0 libv4l-0t64 unixodbc

## Fedora

    sudo dnf install bubblewrap xdg-dbus-proxy python3 openssl cabextract zstd curl fontconfig \
      libnotify xdg-user-dirs desktop-file-utils \
      libX11 libXext libxkbcommon libxkbregistry libXcursor libXi libXinerama libXrandr libXcomposite libwayland-client \
      libwayland-egl libglvnd-egl vulkan-loader alsa-lib pulseaudio-libs gstreamer1 gstreamer1-plugins-base \
      gstreamer1-plugins-good libusb1 pcsc-lite-libs krb5-libs cups-libs gnutls sdl2-compat libv4l unixODBC

## Arch Linux

    sudo pacman -S bubblewrap xdg-dbus-proxy python openssl cabextract zstd curl fontconfig \
      libnotify xdg-user-dirs desktop-file-utils \
      libx11 libxext libxkbcommon libxcursor libxfixes libxi libxinerama libxrandr libxcomposite libxrender \
      libxxf86vm wayland libglvnd vulkan-icd-loader alsa-lib libpulse gstreamer gst-plugins-base-libs \
      gst-plugins-good gst-libav libusb libpcap pcsclite krb5 libcups gnutls sdl2-compat v4l-utils unixodbc

## Other systems

`transom doctor` names each library that is missing and what does not work without it.
