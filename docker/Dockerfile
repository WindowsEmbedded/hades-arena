# Build the Android base first and tag it as hades-android-builder:latest.
# This layer adds the Linux/Electron and Wine/Windows toolchains.
ARG ANDROID_BUILDER_IMAGE=hades-android-builder:latest
FROM ${ANDROID_BUILDER_IMAGE}

USER root

ENV WINEPREFIX=/home/builder/.wine
ENV WINEARCH=win64
ENV WINEDEBUG=-all
ENV WINEDLLOVERRIDES=mscoree,mshtml=

# Arch's wine package depends on a kernel module provider. The module is not
# started or needed while creating Windows artifacts, so skip pulling a Linux
# kernel into the build image.
RUN pacman -Syu --noconfirm --needed --assume-installed ntsync-autoload \
      imagemagick \
      wine \
      python \
      python-pip \
      gtk3 \
      nss \
      libxss \
      libnotify \
      xdg-utils \
      libsecret \
      at-spi2-atk \
      cups \
      libdrm \
      mesa \
      libxkbcommon \
      libxcomposite \
      libxdamage \
      libxrandr \
      pango \
      cairo \
    && archlinux-java set java-21-openjdk

# Capacitor 9 compiles with SDK 37 and requests Build Tools 36.
RUN sdkmanager --install 'build-tools;36.0.0' 'platforms;android-37.0' \
    && test -x /opt/android-sdk/build-tools/36.0.0/aapt2 \
    && test -f /opt/android-sdk/platforms/android-37.0/android.jar

RUN mkdir -p /home/builder/.gradle \
             /home/builder/.npm \
             /home/builder/.cache/electron \
             /home/builder/.cache/electron-builder \
             /home/builder/.wine \
             /workspace \
    && chown -R builder:builder /home/builder /workspace

USER builder

# Initialize a usable prefix once so headless Windows builds do not need a GUI.
RUN wineboot -u || true

ENV GRADLE_USER_HOME=/home/builder/.gradle
ENV ELECTRON_CACHE=/home/builder/.cache/electron
ENV ELECTRON_BUILDER_CACHE=/home/builder/.cache/electron-builder

WORKDIR /workspace
CMD ["bash"]
