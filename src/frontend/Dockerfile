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

# Frontend CoreBank Perú: Python 3.12 + Flask + gunicorn. SIN instrumentación de observabilidad.
FROM python:3.12-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
WORKDIR /app
COPY --from=builder /install /usr/local
ENV PYTHONUNBUFFERED=1 \
    LOG_LEVEL=info \
    PORT=8080
COPY . .
RUN find . -type f -exec chmod a+r '{}' ';'
USER 1000
EXPOSE 8080
CMD gunicorn -b :$PORT --threads 4 --log-config logging.conf --log-level=$LOG_LEVEL "frontend:create_app()"
