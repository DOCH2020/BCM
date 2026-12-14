FROM ghcr.io/doch2020/bcm-ltc-merged:0.1.0-beta.2@sha256:c581f6c0a652b51a3edb18d3d7da5184deec1819d2a0d56ae646fe9b0b6ceddf

LABEL org.opencontainers.image.title="BCM LTC + DOGE + SOQ" \
      org.opencontainers.image.version="0.1.0-beta.2"

USER root
COPY configure_variant.py /tmp/configure_variant.py
COPY init_storage.py /opt/bcm/init_storage.py
COPY --from=artwork /bcm-soq-icon-3d-v1.png /opt/bcm/src/dashboard/soq-coin.png
RUN python3 /tmp/configure_variant.py && rm /tmp/configure_variant.py
USER 1000:1000
