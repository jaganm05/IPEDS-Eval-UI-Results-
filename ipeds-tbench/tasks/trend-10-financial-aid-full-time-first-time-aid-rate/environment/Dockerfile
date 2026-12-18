FROM python:3.12.13-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl git jq nodejs npm \
    && rm -rf /var/lib/apt/lists/*

# Agent pre-installed at image build, so trial setup needs no live
# downloads (the framework gives agent setup a fixed six minutes; one
# slow package registry evening can kill a run inside it). Versions must
# match config/infrastructure.json - a test enforces this.
ENV NVM_DIR=/opt/nvm
RUN mkdir -p "$NVM_DIR" \
    && curl -fsSL --proto '=https' --tlsv1.2 -o /tmp/nvm-install.sh https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.2/install.sh \
    && echo "a909fdd01765379ebc5983674adafb8bc9de6d928bfa188761309d4a0c36be0f  /tmp/nvm-install.sh" | sha256sum -c - \
    && PROFILE=/dev/null bash /tmp/nvm-install.sh \
    && . "$NVM_DIR/nvm.sh" \
    && nvm install 22.23.2 \
    && nvm alias default 22.23.2 \
    && npm install --global opencode-ai@1.18.18 \
    && ln -sf "$NVM_DIR/versions/node/v22.23.2/bin/node" /usr/local/bin/node \
    && ln -sf "$NVM_DIR/versions/node/v22.23.2/bin/opencode" /usr/local/bin/opencode \
    && rm /tmp/nvm-install.sh \
    && opencode --version

WORKDIR /app
