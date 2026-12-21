# Copyright 2026 jdaniel1609 (CoreBank Perú)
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

"""Inyección de fallos técnicos para la demo de observabilidad CoreBank Perú.

Cada flujo del banco (login, signup, consent, deposit, payment, saldo,
historial, contactos) tiene una tasa de fallo objetivo que se sortea al azar
entre FAULT_RATE_MIN (5 %) y FAULT_RATE_MAX (30 %) y se vuelve a sortear cada
FAULT_REROLL_SECONDS segundos, para que las gráficas de error "respiren".

Los flujos de escritura comparten el presupuesto de fallos con el generador de
carga (el loadgenerator provoca la otra mitad con errores funcionales). Por eso
cada flujo tiene un ``share``: fracción de la tasa objetivo que inyecta el
frontend. Los flujos de lectura (saldo, historial, contactos) solo los puede
fallar el frontend (share = 1.0).

Tipos de fallo (``kind``):
  http500 / http503  -> el frontend responde error sin llamar al backend.
  timeout            -> la llamada al backend usa un timeout de 1 ms (error real
                        de cliente; el backend sí recibe/procesa la petición).
  auth               -> se corrompe el JWT enviado al backend, que responde 401
                        (error real aguas abajo, visible en el servicio Java/Python).
"""

import os
import random
import time

from flask import abort

# flujo -> fracción de la tasa objetivo que inyecta el frontend
FLOW_SHARE = {
    "login": 0.5,
    "signup": 0.5,
    "consent": 0.5,
    "deposit": 0.5,
    "payment": 0.5,
    "saldo": 1.0,
    "historial": 1.0,
    "contactos": 1.0,
}

# kinds permitidos por tipo de flujo y su peso
READ_KINDS = (("auth", 60), ("timeout", 40))
WRITE_KINDS = (("http500", 30), ("http503", 25), ("timeout", 25), ("auth", 20))
AUTH_FLOW_KINDS = (("http500", 35), ("http503", 35), ("timeout", 30))

KINDS_BY_FLOW = {
    "login": AUTH_FLOW_KINDS,
    "signup": AUTH_FLOW_KINDS,
    "consent": AUTH_FLOW_KINDS,
    "deposit": WRITE_KINDS,
    "payment": WRITE_KINDS,
    "saldo": READ_KINDS,
    "historial": READ_KINDS,
    "contactos": READ_KINDS,
}

CLIENT_TIMEOUT_FAULT = 0.001  # segundos


class FaultInjector:
    """Decide cuándo y cómo fallar cada flujo."""

    def __init__(self, logger):
        self.logger = logger
        self.enabled = os.getenv("FAULT_INJECTION_ENABLED", "true").lower() == "true"
        self.rate_min = float(os.getenv("FAULT_RATE_MIN", "0.05"))
        self.rate_max = float(os.getenv("FAULT_RATE_MAX", "0.30"))
        self.reroll_seconds = int(os.getenv("FAULT_REROLL_SECONDS", "300"))
        seed = os.getenv("FAULT_SEED")
        self._rng = random.Random(int(seed)) if seed else random.Random()
        self._rates = {}
        self._rolled_at = 0.0
        self._reroll(force=True)
        self.logger.info(
            "Inyección de fallos %s (tasa por flujo entre %.0f%% y %.0f%%, resorteo cada %ss)",
            "ACTIVADA" if self.enabled else "DESACTIVADA",
            self.rate_min * 100, self.rate_max * 100, self.reroll_seconds)

    def _reroll(self, force=False):
        now = time.monotonic()
        if not force and now - self._rolled_at < self.reroll_seconds:
            return
        self._rates = {flow: self._rng.uniform(self.rate_min, self.rate_max)
                       for flow in FLOW_SHARE}
        self._rolled_at = now

    def target_rate(self, flow):
        """Tasa de fallo objetivo (total, frontend + loadgenerator) del flujo."""
        self._reroll()
        return self._rates[flow]

    def effective_rate(self, flow):
        """Probabilidad con la que el frontend inyecta fallo en el flujo."""
        return self.target_rate(flow) * FLOW_SHARE[flow]

    def snapshot(self):
        """Estado actual para el endpoint /fallas."""
        self._reroll()
        return {
            "habilitado": self.enabled,
            "rango": [self.rate_min, self.rate_max],
            "resorteo_segundos": self.reroll_seconds,
            "flujos": {
                flow: {
                    "tasa_objetivo_total": round(self._rates[flow], 4),
                    "participacion_frontend": FLOW_SHARE[flow],
                    "prob_frontend": round(self._rates[flow] * FLOW_SHARE[flow], 4),
                }
                for flow in FLOW_SHARE
            },
        }

    def roll(self, flow):
        """Devuelve el tipo de fallo a inyectar en este request, o None."""
        if not self.enabled:
            return None
        if self._rng.random() >= self.effective_rate(flow):
            return None
        kinds, weights = zip(*KINDS_BY_FLOW[flow])
        kind = self._rng.choices(kinds, weights=weights, k=1)[0]
        self.logger.error(
            "FALLA_SIMULADA flujo=%s tipo=%s tasa_objetivo=%.3f",
            flow, kind, self.target_rate(flow))
        return kind

    @staticmethod
    def corrupt_token(token):
        """Invalida la firma del JWT para provocar un 401 real en el backend."""
        return token[:-6] + "XXXXXX" if token else "token-invalido"

    @staticmethod
    def raise_http(kind):
        """Corta el request con 500/503 si el kind es de tipo HTTP."""
        if kind == "http500":
            abort(500, description="Error interno simulado (CoreBank Perú)")
        if kind == "http503":
            abort(503, description="Servicio no disponible simulado (CoreBank Perú)")

    def apply_to_api_call(self, kind, api_call):
        """Aplica el fallo a una lectura (saldo / historial / contactos)."""
        if kind == "auth":
            token = api_call.api_request.headers.get("Authorization", "").replace("Bearer ", "")
            api_call.api_request.headers = {
                "Authorization": "Bearer " + self.corrupt_token(token)}
        elif kind == "timeout":
            api_call.api_request.timeout = CLIENT_TIMEOUT_FAULT
