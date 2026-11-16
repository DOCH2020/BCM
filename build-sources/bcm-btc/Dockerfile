ARG BASE_IMAGE=docker.io/library/ubuntu:24.04@sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852
FROM ${BASE_IMAGE} AS download
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
WORKDIR /download
RUN curl --fail --location --proto '=https' --tlsv1.2 --retry 3 -o bitcoin.tar.gz https://bitcoincore.org/bin/bitcoin-core-30.2/bitcoin-30.2-x86_64-linux-gnu.tar.gz \
 && echo '6aa7bb4feb699c4c6262dd23e4004191f6df7f373b5d5978b5bcdd4bb72f75d8  bitcoin.tar.gz' | sha256sum -c - \
 && tar -xzf bitcoin.tar.gz

FROM ${BASE_IMAGE}
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-zmq ca-certificates libatomic1 && rm -rf /var/lib/apt/lists/*
COPY --link --from=download /download/bitcoin-30.2/bin/bitcoind /download/bitcoin-30.2/bin/bitcoin-cli /usr/local/bin/
COPY --link --from=download /download/bitcoin-30.2/README.md /usr/share/bcm/NODE-README.md
COPY --link src/ /opt/bcm/src/
COPY --link tests/ /opt/bcm/tests/
COPY --link source-lock.json COPYRIGHT.md NODE-COPYING /usr/share/bcm/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/bcm/src:/opt/bcm/src/runtime:/opt/bcm/src/dashboard BTC_DASHBOARD_DIR=/opt/bcm/src/dashboard
RUN mkdir -p /node /pool /settings /telemetry && chown 1000:1000 /node /pool /settings /telemetry \
 && bitcoind --version > /usr/share/bcm/node-version.txt \
 && python3 -m compileall -q /opt/bcm/src
USER 1000:1000
WORKDIR /opt/bcm
RUN --network=none python3 -m unittest discover -s tests -v
RUN --network=none python3 tests/btc_regtest_e2e.py /opt/bcm/src
STOPSIGNAL SIGTERM
ENTRYPOINT ["python3", "/opt/bcm/src/runtime/run.py"]
CMD ["dashboard"]
