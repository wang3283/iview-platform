# iView model service (X-AnyLabeling-Server with the iView models). Needs an NVIDIA GPU.
FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime

RUN apt-get update && apt-get install -y --no-install-recommends git curl libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/iview-model-server
COPY install.sh run.sh download_weights.sh ./
COPY overlay ./overlay
RUN bash install.sh /opt/xal

ENV XAL_PORT=8008
EXPOSE 8008
CMD ["bash", "run.sh", "/opt/xal"]
