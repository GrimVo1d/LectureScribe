FROM python:3.13-alpine AS build
RUN apk add --no-cache build-base cmake curl linux-headers
WORKDIR /src
RUN curl -fsSL --retry 3 https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/v1.9.6 -o whisper.tgz \
    && echo '7ab15dc88022d2425ad94dcffd8abbf1b6d7018089b4e48d6b40780738e0b445  whisper.tgz' | sha256sum -c - \
    && tar xzf whisper.tgz --strip-components=1 \
    && cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
       -DGGML_NATIVE=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF \
    && cmake --build build --target whisper-cli --parallel 4 \
    && strip build/bin/whisper-cli

FROM python:3.13-alpine AS runtime
RUN apk add --no-cache ffmpeg libstdc++ libgomp
COPY --from=build /src/build/bin/whisper-cli /usr/local/bin/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
USER 1000:1000
ENTRYPOINT ["python", "-B", "transcribe.py"]

FROM runtime AS dev
USER root
RUN pip install --no-cache-dir --disable-pip-version-check pytest==9.2.0 ruff==0.17.7
USER 1000:1000
ENTRYPOINT ["python", "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q"]
