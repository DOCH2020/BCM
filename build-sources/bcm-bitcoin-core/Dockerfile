ARG BASE_IMAGE=docker.io/library/ubuntu:24.04@sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852
FROM ${BASE_IMAGE} AS download
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
WORKDIR /download
RUN curl --fail --location --proto '=https' --tlsv1.2 --retry 3 \
      https://bitcoincore.org/bin/bitcoin-core-32.1/bitcoin-32.1-x86_64-linux-gnu.tar.gz -o bitcoin.tar.gz \
 && echo '61545c17c3120fb7412f896d248b11993af04ec8817aad3649c55b2afb044963  bitcoin.tar.gz' | sha256sum -c - \
 && tar -xzf bitcoin.tar.gz

FROM ${BASE_IMAGE}
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates libatomic1 python3 python3-zmq \
 && rm -rf /var/lib/apt/lists/* \
 && install -d -m 0700 -o 1000 -g 1000 /node /settings /pool /telemetry
COPY --from=download /download/bitcoin-32.1/bin/bitcoind /download/bitcoin-32.1/bin/bitcoin-cli /usr/local/bin/
COPY --from=download /download/bitcoin-32.1/README.md /usr/share/doc/bitcoin-core/README.md
COPY bcm-bitcoin-core/NODE-COPYING /usr/share/doc/bitcoin-core/COPYING
COPY bcm-bitcoin-core/src/init_storage.py /opt/bcm/init_storage.py
COPY bcm-btc/src/bcm/ /opt/bcm/src/bcm/
COPY bcm-btc/src/runtime/ /opt/bcm/src/runtime/
COPY bcm-btc/src/dashboard/server.py bcm-btc/src/dashboard/mining.html bcm-btc/src/dashboard/style.css \
     bcm-btc/src/dashboard/app.js bcm-btc/src/dashboard/peak.js bcm-btc/src/dashboard/round.js \
     bcm-btc/src/dashboard/bcm-logo.webp /opt/bcm/src/dashboard/
COPY bcm-bitcoin-core/src/btc-crystal-coin.png /opt/bcm/src/dashboard/btc-coin.png
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BTC_MINING_ONLY=1 \
    BTC_DASHBOARD_DIR=/opt/bcm/src/dashboard \
    PYTHONPATH=/opt/bcm/src:/opt/bcm/src/runtime:/opt/bcm/src/dashboard
USER 1000:1000
WORKDIR /opt/bcm
RUN --network=none --mount=type=bind,source=bcm-btc/tests,target=/opt/bcm/tests \
    python3 -m unittest discover -s tests -v \
 && python3 tests/btc_regtest_e2e.py /opt/bcm/src
STOPSIGNAL SIGTERM
ENTRYPOINT ["python3", "/opt/bcm/src/runtime/run.py"]
CMD ["dashboard"]
