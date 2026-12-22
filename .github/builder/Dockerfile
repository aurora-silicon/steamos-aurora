# The arm64 Arch Linux ARM system that builds the layer and the first-boot
# image. .github/scripts/builder makes alarm-base from the signed root archive.
FROM alarm-base AS base
COPY keys/pacman /usr/share/pacman/keyrings/
COPY image/pacman.conf /etc/steamos-aurora/pacman.conf
RUN sed -i '/^\[options\]/a DisableSandbox' /etc/pacman.conf \
 && pacman-key --init && pacman-key --populate archlinuxarm asahi-alarm aurora \
 && pacman -Rdd --noconfirm linux-aarch64 \
 && for try in 1 2 3; do \
      pacman -Syyu --noconfirm --needed git rsync curl jq openssl python squashfs-tools dosfstools \
        e2fsprogs btrfs-progs && break; \
      (( try < 3 )) || exit 1; sleep 15; done \
 && printf 'root:100000:65536\n' | tee /etc/subuid > /etc/subgid \
 && git config --system --add safe.directory '*' \
 && rm -rf /var/cache/pacman/pkg/*

# desync, from the source image/sources pins.
FROM base AS desync
COPY image/sources /sources
RUN pacman -S --noconfirm --needed go && . /sources \
 && curl -sSfL --proto '=https' -o /desync.tar.gz "$DESYNC_URL" \
 && echo "$DESYNC_SHA256  /desync.tar.gz" | sha256sum -c --quiet - \
 && tar -xzf /desync.tar.gz && cd "$DESYNC_ROOT" \
 && CGO_ENABLED=0 GOFLAGS=-mod=readonly go build -trimpath -o /desync ./cmd/desync

# build-layer's own tools: what Mesa's shader compilers, which run on the
# host, are built with, and ccache for pull requests.
FROM base
COPY --from=desync /desync /usr/local/bin/desync
RUN pacman -S --noconfirm --needed base-devel meson ninja python-mako python-yaml python-packaging \
      clang llvm libclc spirv-llvm-translator spirv-tools glslang libdrm libelf expat zlib zstd ccache \
 && rm -rf /var/cache/pacman/pkg/*
