# Copyright 2026 jdaniel1609 (CoreBank Perú) - basado en Bank of Anthos (Google LLC, Apache 2.0)
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# Generador de carga CoreBank Perú: Python 3.12 + Locust (modo headless)
FROM python:3.12-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
WORKDIR /app
COPY --from=builder /install /usr/local
COPY locustfile.py .
ENV PYTHONUNBUFFERED=1 \
    GEVENT_SUPPORT=True \
    LOG_LEVEL=info
USER 1000
ENTRYPOINT locust --host="http://${FRONTEND_ADDR}" --loglevel "${LOG_LEVEL}" --headless --users="${USERS:-10}" --spawn-rate="${SPAWN_RATE:-1}" 2>&1
