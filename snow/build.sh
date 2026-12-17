#!/bin/sh
# Build snowd on the Pi. Needs: gcc, libwayland-dev,
# libwayland-bin (wayland-scanner), libcairo2-dev.
set -e
cd "$(dirname "$0")"
XML=wlr-layer-shell-unstable-v1.xml
if [ ! -f "$XML" ]; then
    curl -sL -o "$XML" \
      https://raw.githubusercontent.com/swaywm/wlr-protocols/master/unstable/wlr-layer-shell-unstable-v1.xml
fi
wayland-scanner client-header "$XML" \
    wlr-layer-shell-unstable-v1-client-protocol.h
wayland-scanner private-code "$XML" wlr-layer-shell-protocol.c
# the layer-shell code references xdg_popup_interface; the
# xdg-shell protocol unit provides its definition
wayland-scanner private-code \
    /usr/share/wayland-protocols/stable/xdg-shell/xdg-shell.xml \
    xdg-shell-protocol.c
# viewporter: the explicit buffer->surface scaling mechanism
VP=/usr/share/wayland-protocols/stable/viewporter/viewporter.xml
wayland-scanner client-header "$VP" viewporter-client-protocol.h
wayland-scanner private-code "$VP" viewporter-protocol.c
gcc -O2 -std=c11 -Wall -Wextra -o snowd snow.c \
    wlr-layer-shell-protocol.c xdg-shell-protocol.c \
    viewporter-protocol.c \
    $(pkg-config --cflags --libs wayland-client cairo) -lm
gcc -O2 -std=c11 -Wall -Wextra -o lightsd lightsd.c \
    wlr-layer-shell-protocol.c xdg-shell-protocol.c \
    $(pkg-config --cflags --libs wayland-client cairo) -lm
gcc -O2 -std=c11 -Wall -Wextra -o portraitd portraitd.c \
    wlr-layer-shell-protocol.c xdg-shell-protocol.c \
    $(pkg-config --cflags --libs wayland-client cairo) -lm
gcc -O2 -std=c11 -Wall -Wextra -o bubbled bubbled.c \
    wlr-layer-shell-protocol.c xdg-shell-protocol.c \
    viewporter-protocol.c \
    $(pkg-config --cflags --libs wayland-client cairo) -lm
gcc -O2 -std=c11 -Wall -Wextra -o glassd glassd.c \
    wlr-layer-shell-protocol.c xdg-shell-protocol.c \
    viewporter-protocol.c \
    $(pkg-config --cflags --libs wayland-client cairo) -lm
echo "built: snowd $(ls -la snowd | awk '{print $5}') bytes, lightsd $(ls -la lightsd | awk '{print $5}') bytes, portraitd $(ls -la portraitd | awk '{print $5}') bytes, bubbled $(ls -la bubbled | awk '{print $5}') bytes, glassd $(ls -la glassd | awk '{print $5}') bytes"
