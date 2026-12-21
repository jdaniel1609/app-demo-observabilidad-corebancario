# Copyright 2026 jdaniel1609 (CoreBank Perú) - basado en el loadgenerator de Bank of Anthos
# (Google LLC, Apache 2.0)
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
"""Generador de carga de CoreBank Perú (Locust).

Cubre TODOS los flujos de la aplicación sin intervención manual:

  * Apertura de cuenta / onboarding  (/signup)  + depósito inicial aleatorio
  * Inicio y cierre de sesión        (/login, /logout)
  * Saldo disponible e historial     (/home: saldo + movimientos + contactos)
  * Depósito                         (/deposit)
  * Envío de pago                    (/payment)
  * Autorización Open Banking        (/consent -> /openbanking/callback)

Montos en SOLES (PEN):
  * depósito inicial  : aleatorio entre S/ 1,000 y S/ 1,000,000
  * depósitos         : aleatorio entre S/ 1 y S/ 10,000   (el core rechaza monto <= 0)
  * pagos             : aleatorio entre S/ 10 y S/ 10,000

Fallos funcionales: cada flujo tiene una tasa objetivo aleatoria entre 5 % y
30 % (se re-sortea cada LOAD_FAULT_REROLL_SECONDS). El loadgenerator provoca
la parte funcional (credenciales inválidas, montos inválidos, saldo
insuficiente, consentimiento denegado...) y el frontend la parte técnica
(HTTP 500/503, timeouts, 401 aguas abajo). Ver docs/FALLOS.md.
"""

import json
import logging
import os
import random
import re
import string
import threading
import time
import uuid
from urllib.parse import parse_qs, urlparse

from locust import HttpUser, between, task

# --------------------------------------------------------------------------- config
PASSWORD = os.getenv("DEMO_PASSWORD", "corebank-demo")
LOCAL_ROUTING = os.getenv("LOCAL_ROUTING_NUM", "883745000")
OAUTH_REDIRECT_URI = os.getenv(
    "OAUTH_REDIRECT_URI",
    "http://frontend.corebank-canales.svc.cluster.local/openbanking/callback")
OAUTH_APP_NAME = os.getenv("OAUTH_APP_NAME", "Asistente Financiero Demo")


def _f(name, default):
    return float(os.getenv(name, default))


INITIAL_DEPOSIT_MIN = _f("INITIAL_DEPOSIT_MIN", "1000")
INITIAL_DEPOSIT_MAX = _f("INITIAL_DEPOSIT_MAX", "1000000")
DEPOSIT_MIN = _f("DEPOSIT_MIN", "1")
DEPOSIT_MAX = _f("DEPOSIT_MAX", "10000")
PAYMENT_MIN = _f("PAYMENT_MIN", "10")
PAYMENT_MAX = _f("PAYMENT_MAX", "10000")
FAULT_MIN = _f("LOAD_FAULT_RATE_MIN", "0.05")
FAULT_MAX = _f("LOAD_FAULT_RATE_MAX", "0.30")
FAULT_REROLL = _f("LOAD_FAULT_REROLL_SECONDS", "300")
WAIT_MIN = _f("WAIT_MIN_SECONDS", "1")
WAIT_MAX = _f("WAIT_MAX_SECONDS", "3")

# Parte de la tasa objetivo que provoca el loadgenerator (el resto la inyecta el frontend)
LOAD_SHARE = {"login": 0.5, "signup": 0.5, "consent": 0.5, "deposit": 0.5, "payment": 0.5}

NOMBRES = ["Luis", "María", "Carlos", "Rosa", "José", "Ana", "Miguel", "Lucía", "Jorge",
           "Carmen", "Juan", "Elena", "Pedro", "Sofía", "Diego", "Valeria", "Andrés", "Camila"]
APELLIDOS = ["Quispe", "Huamán", "Flores", "Rodríguez", "García", "Mamani", "Chávez",
             "Torres", "Vargas", "Rojas", "Ramírez", "Sánchez", "Condori", "Ccori", "Paredes"]
CUENTAS_DESTINO = [str(random.randint(1111100000, 1111199999)) for _ in range(50)]
CUENTAS = []  # usuarios ya creados (para provocar "usuario duplicado")
CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')


class PlanFallos:
    """Tasa de fallo aleatoria (5 %-30 %) por flujo, re-sorteada cada cierto tiempo."""

    def __init__(self):
        self._lock = threading.Lock()
        self._rates = {}
        self._rolled = 0.0

    def _reroll(self):
        now = time.monotonic()
        if self._rates and now - self._rolled < FAULT_REROLL:
            return
        with self._lock:
            self._rates = {f: random.uniform(FAULT_MIN, FAULT_MAX) for f in LOAD_SHARE}
            self._rolled = now
            logging.info("Tasas objetivo por flujo: %s",
                         {k: round(v, 3) for k, v in self._rates.items()})

    def debe_fallar(self, flujo):
        self._reroll()
        return random.random() < self._rates[flujo] * LOAD_SHARE[flujo]


PLAN = PlanFallos()


def nuevo_usuario():
    return "cb" + "".join(random.choices(string.ascii_lowercase + string.digits, k=10))


def monto(minimo, maximo):
    return f"{random.uniform(minimo, maximo):.2f}"


def cuenta_nueva():
    return str(random.randint(2000000000, 2999999999))


def exito_en_url(resp):
    return parse_qs(urlparse(resp.url).query).get("success") == ["true"]


class ClienteCoreBank(HttpUser):
    """Un cliente del banco que opera de forma continua."""

    wait_time = between(WAIT_MIN, WAIT_MAX)

    def on_start(self):
        self.username = None
        self.logged_in = False
        self.csrf = ""

    # ------------------------------------------------------------------ utilidades
    def _leer_csrf(self, html):
        match = CSRF_RE.search(html or "")
        if match:
            self.csrf = match.group(1)

    @staticmethod
    def _cerrar(resp, ok, flujo, variante=None, detalle=""):
        """Marca éxito/fallo en Locust. Un fallo funcional provocado cuenta como fallo."""
        if variante:
            sufijo = "inesperadamente_ok" if ok else "provocado"
            resp.failure(f"funcional:{flujo}:{variante}:{sufijo}")
        elif ok:
            resp.success()
        else:
            resp.failure(f"{flujo}:status={resp.status_code}:{detalle}")

    # ---------------------------------------------------------------- onboarding
    def _signup(self, permitir_fallo):
        username = nuevo_usuario()
        data = {
            "username": username,
            "password": PASSWORD,
            "password-repeat": PASSWORD,
            "firstname": random.choice(NOMBRES),
            "lastname": f"{random.choice(APELLIDOS)} {random.choice(APELLIDOS)}",
            "birthday": f"{random.randint(1960, 2005)}-{random.randint(1, 12):02d}-{random.randint(1, 28):02d}",
            "timezone": "-5",
            "address": "Av. Javier Prado Este 1234, San Isidro, Lima",
            "country": "Perú",
            "state": "LM",
            "zip": "15036",
            "ssn": f"{random.randint(10000000, 79999999)}",  # DNI (8 dígitos)
        }
        variante = None
        if permitir_fallo and PLAN.debe_fallar("signup"):
            variante = random.choice(["usuario_duplicado", "password_distinta", "dni_vacio"])
            if variante == "usuario_duplicado":
                data["username"] = random.choice(CUENTAS) if CUENTAS else "testuser"
            elif variante == "password_distinta":
                data["password-repeat"] = PASSWORD + "x"
            else:
                data["ssn"] = ""
        with self.client.post("/signup", data=data, name="POST /signup",
                              catch_response=True) as resp:
            ok = resp.status_code == 200 and urlparse(resp.url).path == "/home"
            self._cerrar(resp, ok, "signup", variante, resp.url)
            if ok:
                self.username = data["username"]
                self.logged_in = True
                self._leer_csrf(resp.text)
                if len(CUENTAS) < 500:
                    CUENTAS.append(self.username)
            return ok

    def _deposito_inicial(self):
        """Depósito inicial aleatorio S/ 1,000 - S/ 1,000,000 (reintenta si falla un 5xx simulado)."""
        for _ in range(4):
            if self._deposit(permitir_fallo=False,
                             importe=monto(INITIAL_DEPOSIT_MIN, INITIAL_DEPOSIT_MAX),
                             nombre="POST /deposit (inicial)"):
                return True
        return False

    # ------------------------------------------------------------------- sesión
    def _login(self, permitir_fallo):
        data = {"username": self.username, "password": PASSWORD}
        variante = None
        if permitir_fallo and PLAN.debe_fallar("login"):
            variante = random.choice(["password_incorrecta", "usuario_inexistente"])
            if variante == "password_incorrecta":
                data["password"] = PASSWORD + "x"
            else:
                data["username"] = nuevo_usuario()
        with self.client.post("/login", data=data, name="POST /login",
                              catch_response=True) as resp:
            ok = resp.status_code == 200 and urlparse(resp.url).path == "/home"
            self._cerrar(resp, ok, "login", variante, resp.url)
            if ok:
                self.logged_in = True
                self._leer_csrf(resp.text)
            return ok

    def _logout(self):
        with self.client.post("/logout", name="POST /logout", catch_response=True) as resp:
            if resp.status_code < 400:
                resp.success()
            else:
                resp.failure(f"logout:{resp.status_code}")
        self.logged_in = False
        self.csrf = ""

    def _asegurar_sesion(self):
        """Garantiza una sesión válida sin provocar fallos funcionales."""
        if self.logged_in:
            return True
        if self.username and self._login(permitir_fallo=False):
            return True
        for _ in range(3):
            if self._signup(permitir_fallo=False):
                self._deposito_inicial()
                return True
        return False

    # -------------------------------------------------------------- operaciones
    def _home(self):
        with self.client.get("/home", name="GET /home (saldo+historial+contactos)",
                             catch_response=True) as resp:
            if resp.status_code == 200:
                self._leer_csrf(resp.text)
                resp.success()
            else:
                resp.failure(f"home:status={resp.status_code}")
                if urlparse(resp.url).path == "/login":
                    self.logged_in = False

    def _deposit(self, permitir_fallo, importe=None, nombre="POST /deposit"):
        importe = importe or monto(DEPOSIT_MIN, DEPOSIT_MAX)
        variante = None
        cuenta = {"account_num": random.choice(CUENTAS_DESTINO), "routing_num": "111111111"}
        data = {"amount": importe, "uuid": uuid.uuid4().hex, "csrf_token": self.csrf}
        if permitir_fallo and PLAN.debe_fallar("deposit"):
            variante = random.choice(["monto_cero", "cuenta_externa_invalida", "ruteo_propio"])
            if variante == "monto_cero":
                data["amount"] = "0.00"
            elif variante == "cuenta_externa_invalida":
                cuenta["account_num"] = "12345"
            else:
                data.update({"account": "add", "external_account_num": cuenta_nueva(),
                             "external_routing_num": LOCAL_ROUTING})
        if "account" not in data:
            if not variante and random.random() < 0.2:
                data.update({"account": "add", "external_account_num": cuenta_nueva(),
                             "external_routing_num": "111111111",
                             "external_label": f"Cuenta externa {random.randint(1000, 9999)}"})
            else:
                data["account"] = json.dumps(cuenta)
        with self.client.post("/deposit", data=data, name=nombre, catch_response=True) as resp:
            ok = resp.status_code == 200 and exito_en_url(resp)
            self._cerrar(resp, ok, "deposit", variante, resp.url)
            return ok

    def _payment(self, permitir_fallo):
        variante = None
        data = {"account_num": random.choice(CUENTAS_DESTINO),
                "amount": monto(PAYMENT_MIN, PAYMENT_MAX),
                "uuid": uuid.uuid4().hex, "csrf_token": self.csrf}
        if permitir_fallo and PLAN.debe_fallar("payment"):
            variante = random.choice(["saldo_insuficiente", "cuenta_invalida", "monto_invalido"])
            if variante == "saldo_insuficiente":
                data["amount"] = "5000000.00"
            elif variante == "cuenta_invalida":
                data["account_num"] = "12345"
            else:
                data["amount"] = "abc"
        elif random.random() < 0.3:  # destinatario nuevo -> se registra como contacto
            sufijo = random.choice(string.ascii_lowercase)
            data.update({"account_num": "add", "contact_account_num": cuenta_nueva(),
                         "contact_label": f"Contacto {random.randint(1000, 9999)}{sufijo}"})
        with self.client.post("/payment", data=data, name="POST /payment",
                              catch_response=True) as resp:
            ok = resp.status_code == 200 and exito_en_url(resp)
            self._cerrar(resp, ok, "payment", variante, resp.url)
            return ok

    def _open_banking(self, permitir_fallo):
        state = uuid.uuid4().hex[:16]
        # Quitar el consentimiento previo para que el cliente vea la pantalla /consent
        for cookie in list(self.client.cookies):
            if cookie.name == "consented":
                self.client.cookies.clear(cookie.domain, cookie.path, cookie.name)
        variante = None
        params = {"state": state, "redirect_uri": OAUTH_REDIRECT_URI,
                  "app_name": OAUTH_APP_NAME}
        csrf_override = None
        consent = "true"
        if permitir_fallo and PLAN.debe_fallar("consent"):
            variante = random.choice(["redirect_invalido", "consentimiento_denegado",
                                      "csrf_invalido"])
            if variante == "redirect_invalido":
                params["redirect_uri"] = "http://app-maliciosa.example.com/callback"
            elif variante == "consentimiento_denegado":
                consent = "false"
            else:
                csrf_override = "csrf-invalido"
        with self.client.get("/consent", params=params, name="GET /consent",
                             catch_response=True) as resp:
            self._leer_csrf(resp.text)
            if variante == "redirect_invalido":
                self._cerrar(resp, False, "consent", variante)
                return False
            if resp.status_code != 200:
                resp.failure(f"consent_page:status={resp.status_code}")
                return False
            resp.success()
        post_params = {"consent": consent, "state": state, "redirect_uri": OAUTH_REDIRECT_URI}
        with self.client.post("/consent", params=post_params,
                              data={"csrf_token": csrf_override or self.csrf},
                              name="POST /consent", catch_response=True) as resp:
            ok = resp.status_code == 200 and urlparse(resp.url).path == "/openbanking/exito"
            self._cerrar(resp, ok, "consent", variante, resp.url)
            return ok

    # -------------------------------------------------------------------- tareas
    @task(10)
    def saldo_e_historial(self):
        if self._asegurar_sesion():
            self._home()

    @task(4)
    def depositar(self):
        if self._asegurar_sesion():
            self._deposit(permitir_fallo=True)
            self._home()

    @task(4)
    def pagar(self):
        if self._asegurar_sesion():
            self._payment(permitir_fallo=True)
            self._home()

    @task(2)
    def autorizar_open_banking(self):
        if self._asegurar_sesion():
            self._open_banking(permitir_fallo=True)

    @task(2)
    def reingresar(self):
        """Cierra sesión y vuelve a ingresar (con fallo funcional posible)."""
        if self.logged_in:
            self._logout()
        if self.username:
            self._login(permitir_fallo=True)

    @task(1)
    def abrir_cuenta(self):
        """Onboarding de un cliente nuevo + depósito inicial."""
        if self.logged_in:
            self._logout()
        if self._signup(permitir_fallo=True):
            self._deposito_inicial()
