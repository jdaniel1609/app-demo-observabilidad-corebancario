# Arquitectura de CoreBank Perú

## Servicios

| Servicio | Origen | Tecnología | Puerto | Namespace | Réplicas |
|---|---|---|---|---|:-:|
| frontend | **propio** (modificado de Bank of Anthos) | Python 3.12 · Flask · gunicorn | 8080 (Service 80) | corebank-canales | 3 |
| userservice | imagen oficial BoA v0.6.11 | Python · Flask | 8080 | corebank-identidad | 2 |
| contacts | imagen oficial BoA v0.6.11 | Python · Flask | 8080 | corebank-identidad | 2 |
| accounts-db | imagen oficial BoA v0.6.11 | PostgreSQL | 5432 | corebank-identidad | 1 |
| ledgerwriter | imagen oficial BoA v0.6.11 | Java · Spring Boot | 8080 | corebank-ledger | 3 |
| balancereader | imagen oficial BoA v0.6.11 | Java · Spring Boot | 8080 | corebank-ledger | 2 |
| transactionhistory | imagen oficial BoA v0.6.11 | Java · Spring Boot | 8080 | corebank-ledger | 2 |
| ledger-db | imagen oficial BoA v0.6.11 | PostgreSQL | 5432 | corebank-ledger | 1 |
| loadgenerator | **propio** (reescrito) | Python 3.12 · Locust | — | corebank-load | 2 |

## Comunicación entre namespaces

Los servicios se llaman con nombre DNS completo, definido en el ConfigMap `service-api-config`:

```
ledgerwriter.corebank-ledger.svc.cluster.local:8080
balancereader.corebank-ledger.svc.cluster.local:8080
transactionhistory.corebank-ledger.svc.cluster.local:8080
userservice.corebank-identidad.svc.cluster.local:8080
contacts.corebank-identidad.svc.cluster.local:8080
frontend.corebank-canales.svc.cluster.local:80
```

Un pod no puede leer ConfigMaps ni Secrets de otro namespace, por eso `environment-config`, `demo-data-config` y el
secreto `jwt-key` se declaran en cada dominio que los usa.

## Seguridad

* JWT **RS256**: `userservice` firma con la llave privada (solo existe en `corebank-identidad`); el resto valida con la pública.
* Las llaves se generan al desplegar (`scripts/deploy.sh`); no hay secretos en el repositorio.
* Contenedores sin root, `readOnlyRootFilesystem`, sin escalado de privilegios, `capabilities: drop all`.
* Solo `frontend` se expone (`Service` tipo `LoadBalancer`).

## Flujo de una operación (pago)

1. `POST /payment` en `frontend` → valida JWT y CSRF.
2. `frontend` → `ledgerwriter` (`POST /transactions`): valida JWT, formato de cuentas y monto > 0, consulta el saldo en `balancereader` y escribe el asiento en `ledger-db`.
3. `balancereader` y `transactionhistory` detectan el nuevo asiento (polling 100 ms) y actualizan sus cachés.
4. `frontend` redirige a `/home`, que lee **en paralelo** saldo, historial y contactos.

## Qué no es un bug

* `format_currency` muestra `S/`, pero el core guarda céntimos sin moneda: la moneda es una convención de la capa de canales.
* `ENABLE_TRACING=false` y `ENABLE_METRICS=false` son deliberados (ver README).
