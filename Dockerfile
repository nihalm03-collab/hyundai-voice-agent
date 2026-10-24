FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# system deps needed either way (audio libs, build tools as fallback for PJSUA2)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential swig libasound2-dev libssl-dev git curl \
    && rm -rf /var/lib/apt/lists/*

# try the easy path first: pre-built PJSUA2 wheel
RUN pip install --no-cache-dir pjsua2-python \
    || echo "prebuilt wheel unavailable, will build from source below"

# fallback: build PJSUA2 from source if the wheel didn't install
RUN python3 -c "import pjsua2" 2>/dev/null || ( \
    git clone --depth 1 https://github.com/pjsip/pjproject.git /tmp/pjproject && \
    cd /tmp/pjproject && \
    echo "#define PJ_HAS_SSL_SOCK 1" >> pjlib/include/pj/config_site.h && \
    printf "CFLAGS += -fPIC\nCXXFLAGS += -fPIC\n" > user.mak && \
    ./configure && make dep && make && make install && \
    cd pjsip-apps/src/swig && make python && make install-python && \
    rm -rf /tmp/pjproject \
    )

RUN python3 -c "import pjsua2; print('PJSUA2 OK')"

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
RUN mkdir -p static/audio

EXPOSE 8127/udp
EXPOSE 8010/tcp

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010"]