ARG BASE
FROM ${BASE}

RUN dnf -y install binutils cpio gcc gcc-c++ git gzip make python3.12 python3.12-pip rpm-build tar xz \
    && dnf clean all

# Cargo metadata queries rustc for host information. No Rust build is needed.
RUN set -eux; \
    cd /tmp; \
    cargo=cargo-1.99.1-x86_64-unknown-linux-gnu; \
    rustc=rustc-1.99.1-x86_64-unknown-linux-gnu; \
    cmake=cmake-3.27.9-linux-x86_64; \
    curl -fsSLO "https://static.rust-lang.org/dist/$cargo.tar.xz"; \
    curl -fsSLO "https://static.rust-lang.org/dist/$rustc.tar.xz"; \
    curl -fsSLO "https://github.com/Kitware/CMake/releases/download/v3.27.9/$cmake.tar.gz"; \
    echo "53f3521949404d595efb06a55c12c5658d4ed1c75566f33d3d514eaebe70bd8a  $cargo.tar.xz" | sha256sum -c; \
    echo "2ff05ff9c08a90861e7f6e4065b40a8b87463b4576186fd613871c3e37f2091f  $rustc.tar.xz" | sha256sum -c; \
    echo "72b01478eeb312bf1a0136208957784fe55a7b587f8d9f9142a7fc9b0b9e9a28  $cmake.tar.gz" | sha256sum -c; \
    tar -xJf "$cargo.tar.xz"; \
    install "$cargo/cargo/bin/cargo" /usr/local/bin/cargo; \
    tar -xJf "$rustc.tar.xz"; \
    "$rustc/install.sh" --prefix=/usr/local --disable-ldconfig; \
    tar -xzf "$cmake.tar.gz" -C /usr/local --strip-components=1; \
    rm -rf "$cargo" "$cargo.tar.xz" "$rustc" "$rustc.tar.xz" "$cmake.tar.gz"; \
    cargo -V; rustc -vV; cmake --version; python3.12 --version
