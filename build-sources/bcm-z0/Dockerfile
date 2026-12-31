FROM debian:bookworm-slim AS fetch
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl
WORKDIR /release
RUN curl -fsSL --retry 3 https://github.com/z0-Network/z0/releases/download/v3.0.1/z0-3.0.1-gdb20455-x86_64-linux-gnu.tar.gz -o /tmp/z.tar.gz && \
 echo "1110c19774f8c85e0c9b317937855d1eaa4b6fc5349506a93d0eed2bd541f549  /tmp/z.tar.gz" | sha256sum -c - && \
 tar -xzf /tmp/z.tar.gz --strip-components=1
RUN curl -fsSL --retry 3 https://github.com/DigiByte-Core/digibyte/releases/download/v9.26.7/digibyte-9.26.7-x86_64-linux-gnu.tar.gz -o /tmp/d.tar.gz && \
 echo "85f1a587e7d45fc63ef65cbbd0e5fa56f6d94f2f5cd7657a8d02ba66638cd8d6  /tmp/d.tar.gz" | sha256sum -c - && \
 tar -xzf /tmp/d.tar.gz --strip-components=1 digibyte-9.26.7/bin/digibyted
FROM python:3.12-slim-bookworm AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6
COPY --from=fetch /release/bin/z0d /release/bin/digibyted /usr/local/bin/
COPY --from=fetch /release/network /bundle
COPY --from=fetch /release/systemd/env/main.env /main.env
WORKDIR /app
COPY public public
COPY server.py relay.py parent_block.py ./
COPY --from=fetch /release/LICENSE /release/THIRD_PARTY_NOTICES.md /usr/share/doc/z0/
COPY DigiByte-COPYING /usr/share/doc/digibyte/COPYING
USER 1000:1000
CMD ["python","-Bu","server.py","--node"]

ENV HOME=/chain

