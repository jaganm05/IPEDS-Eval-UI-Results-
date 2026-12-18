# The agent's container. One per trial, never reused.
#
# It starts from nothing: no ~/.claude, no CLAUDE.md, no plugins, no hooks, no
# memory. That is what `claude --bare` would give us, except --bare refuses to
# read an OAuth token and this runs on a subscription. The container buys the
# clean room without giving up the auth path.
FROM node:22.23.2-slim

ARG CLAUDE_CODE_VERSION=2.1.237
RUN npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} \
    && npm cache clean --force

# The instruction says to write /logs/artifacts/answer.json, and in a container
# that path is real - so the committed prompt runs verbatim, with no rewriting.
RUN mkdir -p /logs/artifacts /work
WORKDIR /work

# Claude Code refuses bypassPermissions as root unless it believes it is
# sandboxed. It is: this container is discarded after one trial.
ENV IS_SANDBOX=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    CLAUDE_CONFIG_DIR=/work/.claude

ENTRYPOINT ["claude"]
