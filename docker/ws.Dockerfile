# T001: the docker-workspace used by ./ws. Every version is pinned.
# Debian drops superseded package versions: if apt cannot find one, bump the pin.
FROM rhysd/actionlint:1.7.12@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667 AS actionlint

FROM debian:stable-slim@sha256:a64d9dbf633e2a2503afac76be521dc25d9b5765150b30d31a3914d4ae969cab

ADD --checksum=sha256:1500c1f56fa9e26b9b8f42452a553675796ade0807cdce11975eb98170b3a570 --chmod=644 \
    https://download.docker.com/linux/debian/gpg /etc/apt/keyrings/docker.asc

# ca-certificates first: the Docker repository is HTTPS only.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates=20250419+deb13u1 \
 && echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian trixie stable" \
      > /etc/apt/sources.list.d/docker.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      gcc=4:14.2.0-1 \
      g++=4:14.2.0-1 \
      libc6-dev=2.41-12+deb13u5 \
      make=4.4.1-2 \
      curl=8.14.1-2+deb13u7 \
      libvulkan-dev=1.4.309.0-1 \
      vulkan-tools=1.4.304.0+dfsg1-1 \
      mesa-vulkan-drivers=25.0.7-2+deb13u1 \
      glslc=2025.2-1 \
      python3=3.13.5-1 \
      python-is-python3=3.13.3-1 \
      python3-venv=3.13.5-1 \
      rustc=1.85.1+dfsg1-1+deb13u1 \
      nodejs=20.19.2+dfsg-1+deb13u3 \
      node-typescript=4.9.5+ds1-2 \
      docker-ce-cli=5:29.10.1-1~debian.13~trixie \
 && rm -rf /var/lib/apt/lists/*

COPY --from=actionlint /usr/local/bin/actionlint /usr/local/bin/actionlint

RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.15.0+cpu \
 && /opt/venv/bin/pip install --no-cache-dir \
      pytest==9.2.0 pytest-cov==7.1.0 hypothesis==6.170.33 pyyaml==6.0.4 \
      jsonschema==4.26.0 numpy==2.5.5 gguf==0.19.0 transformers==5.27.0

ENV PATH=/opt/venv/bin:$PATH HOME=/tmp
RUN useradd --uid 1000 --no-create-home ws
USER ws
WORKDIR /repo
