ARG BASE=docker.io/library/ubuntu:24.04@sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852
FROM ${BASE} AS download
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl bzip2 && rm -rf /var/lib/apt/lists/*
WORKDIR /archive

FROM download AS monero-binary
RUN curl -fsSL --proto '=https' --retry 3 https://downloads.getmonero.org/cli/monero-linux-x64-v0.18.5.5.tar.bz2 -o node.tar.bz2 \
 && echo '143522112e46ff2a878e96986302da732fa51a34411e4a3a75e75c3775f82978  node.tar.bz2' | sha256sum -c - \
 && tar -xjf node.tar.bz2 --wildcards --strip-components=1 '*/monerod' \
 && test -x monerod

FROM download AS ravencoin-binary
RUN curl -fsSL --proto '=https' --retry 3 https://github.com/RavenProject/Ravencoin/releases/download/v4.8.0/raven-4.8.0-225491298-x86_64-linux-gnu.tar.gz -o node.tar.gz \
 && echo 'cb359b6a5b42e47068cd655231484fcc763d2f79eae5ea318b029c704a4dc020  node.tar.gz' | sha256sum -c - \
 && tar -xzf node.tar.gz --wildcards --strip-components=2 '*/bin/ravend' \
 && test -x ravend

FROM ${BASE} AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates python3 libatomic1 \
 && rm -rf /var/lib/apt/lists/* \
 && install -d -m 0700 -o 1000 -g 1000 /node /settings
COPY src/ /opt/bcm/
COPY --from=bcm-theme style.css /opt/bcm/bcm.css
COPY --from=bcm-theme bcm-logo.webp /opt/bcm/bcm-logo.webp
ENV HOME=/node PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
ENTRYPOINT ["python3", "/opt/bcm/app.py"]
CMD ["dashboard"]

FROM runtime AS monero
COPY --from=monero-binary /archive/monerod /usr/local/bin/monerod
COPY artwork/bcm-xmr-crystal.png /opt/bcm/coin.png
ENV BCM_CHAIN=xmr

FROM runtime AS ravencoin
COPY --from=ravencoin-binary /archive/ravend /usr/local/bin/ravend
COPY artwork/bcm-rvn-crystal.png /opt/bcm/coin.png
ENV BCM_CHAIN=rvn
