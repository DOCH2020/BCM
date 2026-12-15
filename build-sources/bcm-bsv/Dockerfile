FROM docker.io/bitcoinsv/bitcoin-sv:1.2.3@sha256:d96fe4786a00e5fc10bc9e0e76a6006376f9472d4eb74d07e4c1e0d019493d33 AS svnode
FROM ghcr.io/doch2020/bcm-bitcoin-core:0.1.0-beta.1@sha256:2f525011fe150c1c50afa3137145dd98fb78e62e179222c7ca0b28c014a0aacf AS runtime

LABEL org.opencontainers.image.title="BCM Bitcoin SV SOLO development runtime"
COPY bcm-btc/src/bcm/btc_solo_builder.py bcm-btc/src/bcm/btc_solo_runtime.py bcm-btc/src/bcm/btc_transport.py /opt/bcm/src/bcm/
COPY bcm-bsv/src/ /opt/bcm/bsv/
ENTRYPOINT ["python3", "/opt/bcm/bsv/app.py"]
CMD ["dashboard"]

FROM runtime AS regtest
COPY --from=svnode /usr/local/bin/bitcoind /opt/svnode/bitcoind
COPY bcm-bsv/tests/ /opt/bcm/bsv/tests/
COPY bcm-btc/tests/ /opt/bcm/btc-tests/

FROM runtime AS package
