# CoreBank Perú · app-demo-observabilidad-corebancario

> **Aplicación demo de un core bancario peruano, SIN ninguna instrumentación de observabilidad en su código.**
> Pensada para demostrar cómo se observa una aplicación "a ciegas" con cualquier herramienta
> (Dynatrace OneAgent, Datadog, New Relic, Elastic…) o como punto de partida para instrumentarla con OpenTelemetry.

**Origen:** este proyecto nació como una referencia directa de **[Bank of Anthos](https://github.com/GoogleCloudPlatform/bank-of-anthos)**
(Google Cloud, licencia Apache 2.0). Reutiliza sus microservicios de backend tal cual y reescribe el
`frontend` y el `loadgenerator` para el contexto peruano. Detalle en [NOTICE](NOTICE).

## La familia de 3 repositorios

| # | Repositorio | De qué trata |
|:-:|---|---|
| 1 | **[app-demo-observabilidad-corebancario](https://github.com/jdaniel1609/app-demo-observabilidad-corebancario)** ← *estás aquí* | La aplicación **base y limpia**: cero OpenTelemetry. Se observa con agentes externos (p. ej. Dynatrace OneAgent) sin tocar el código. |
| 2 | [app-demo-observabilidad-corebancario-otel-zerocode](https://github.com/jdaniel1609/app-demo-observabilidad-corebancario-otel-zerocode) | La misma app + **OpenTelemetry zero-code** (OpenTelemetry Operator inyecta agentes Java/Python sin cambiar código) + Collector. |
| 3 | [app-demo-observabilidad-corebancario-otel-hibrido](https://github.com/jdaniel1609/app-demo-observabilidad-corebancario-otel-hibrido) | **Híbrido**: zero-code **+** instrumentación en código (SDK de OTel) con atributos de negocio: moneda `PEN`, monto en soles, motivo de rechazo. |

> La instrumentación 100 % manual se excluyó a propósito: en la práctica nadie instrumenta a mano servidores HTTP, drivers SQL ni la propagación `traceparent`.

## ¿Qué es CoreBank Perú?

Un banco ficticio con los apartados mínimos de un core bancario, **en español y en soles (S/)**:

| Apartado | Ruta | Servicio que lo atiende |
|---|---|---|
| Inicio / cierre de sesión | `/login`, `/logout` | `frontend` → `userservice` (JWT RS256) |
| Apertura de cuenta (onboarding con **DNI**, departamento, código postal) | `/signup` | `frontend` → `userservice` → `accounts-db` |
| **Saldo disponible** | `/home` | `frontend` → `balancereader` → `ledger-db` |
| **Historial de movimientos** | `/home` | `frontend` → `transactionhistory` → `ledger-db` |
| Contactos / destinatarios | `/home` | `frontend` → `contacts` → `accounts-db` |
| **Depósito** | `/deposit` | `frontend` → `ledgerwriter` → `ledger-db` |
| **Enviar un pago** | `/payment` | `frontend` → `ledgerwriter` (valida saldo) → `ledger-db` |
| **Autorización Open Banking** (consentimiento OAuth) | `/consent` → `/openbanking/callback` | `frontend` (simula la app de terceros) |

## Arquitectura (AKS / EKS)

```mermaid
flowchart LR
  LG["loadgenerator x2<br/>(Locust)"] --> FE
  subgraph canales["ns corebank-canales"]
    FE["frontend x3<br/>(Python/Flask)"]
  end
  subgraph identidad["ns corebank-identidad"]
    US["userservice x2"]
    CT["contacts x2"]
    ADB[("accounts-db<br/>PostgreSQL")]
    US --> ADB
    CT --> ADB
  end
  subgraph ledger["ns corebank-ledger"]
    LW["ledgerwriter x3"]
    BR["balancereader x2"]
    TH["transactionhistory x2"]
    LDB[("ledger-db<br/>PostgreSQL")]
    LW --> BR
    LW --> LDB
    BR --> LDB
    TH --> LDB
  end
  FE --> US
  FE --> CT
  FE --> LW
  FE --> BR
  FE --> TH
  subgraph load["ns corebank-load"]
    LG
  end
```

| Namespace | Dominio | Workloads (réplicas) |
|---|---|---|
| `corebank-canales` | Banca por Internet | `frontend` (3) · Service `LoadBalancer` |
| `corebank-identidad` | Clientes y contactos | `userservice` (2), `contacts` (2), `accounts-db` (1, StatefulSet) |
| `corebank-ledger` | Core contable en soles | `ledgerwriter` (3), `balancereader` (2), `transactionhistory` (2), `ledger-db` (1, StatefulSet) |
| `corebank-load` | Tráfico sintético | `loadgenerator` (2) |

**Totales:** 4 namespaces · 7 Deployments · 2 StatefulSets · **18 pods** (2 o 3 réplicas por microservicio; las bases de datos tienen 1).

### Dimensionamiento

| Concepto | Valor |
|---|---|
| Requests de la app | ≈ **2.1 vCPU** y ≈ **3.9 GiB** de RAM |
| Limits de la app | ≈ 5.6 vCPU y ≈ 7.7 GiB |
| Nodos recomendados | **3 × (2 vCPU / 8 GiB)** o **2 × (4 vCPU / 16 GiB)**, `x86_64`/`amd64` (las imágenes Java/PostgreSQL de Bank of Anthos no son ARM) |
| AKS | `Standard_D2s_v5` ×3 o `Standard_D4s_v5` ×2 |
| EKS | `t3.large` ×3 o `t3.xlarge` ×2 (o `m6i.large`/`m6i.xlarge`) |
| Disco por nodo | 30–50 GB SSD |

Deja ~1 vCPU / 1.5 GiB extra por nodo para el agente de observabilidad y `kube-system`.

## Montos en soles (PEN)

El `loadgenerator` genera importes aleatorios:

| Operación | Rango |
|---|---|
| Depósito inicial (al abrir la cuenta) | **S/ 1,000 – S/ 1,000,000** |
| Depósitos continuos | **S/ 1 – S/ 10,000** (el core rechaza montos ≤ 0; ver `DEPOSIT_MIN`) |
| Pagos | **S/ 10 – S/ 10,000** |

Internamente el core guarda **céntimos** (enteros), igual que Bank of Anthos.

## Tasa de fallos 5 % – 30 % por flujo

**Todos** los flujos (login, onboarding, saldo, historial, contactos, depósito, pago, consentimiento Open Banking) tienen una tasa de fallo objetivo **aleatoria entre 5 % y 30 %**, re-sorteada cada 5 min para que las gráficas "respiren". Se reparte entre:

* **Fallos funcionales** (los provoca el `loadgenerator`): contraseña incorrecta, DNI vacío, usuario duplicado, monto cero, saldo insuficiente, cuenta inválida, consentimiento denegado…
* **Fallos técnicos** (los inyecta el `frontend`): HTTP 500/503, timeouts y JWT corrompido que produce **401 reales** en el servicio de destino.

Consulta las tasas vigentes en vivo: `GET /fallas` del frontend. Detalle en [docs/FALLOS.md](docs/FALLOS.md).

## Despliegue

### 0. Imágenes propias
Solo `frontend` y `loadgenerator` se construyen desde este repo (el resto son las imágenes oficiales de Bank of Anthos `v0.6.11`). El workflow [`build-images.yml`](.github/workflows/build-images.yml) las publica en GHCR al hacer push a `main`:

```
ghcr.io/jdaniel1609/app-demo-observabilidad-corebancario/frontend:1.0.0
ghcr.io/jdaniel1609/app-demo-observabilidad-corebancario/loadgenerator:1.0.0
```

> Tras la primera publicación, en GitHub → *Packages* → cada paquete → *Package settings* → **Change visibility → Public** para que el clúster pueda descargarlas sin credenciales. (Alternativa: `./scripts/build-push-images.sh <tu-registro>` para usar ACR/ECR.)

### 1. Crear el clúster
```bash
# AKS (3 nodos 2 vCPU/8 GiB)
az group create -n rg-corebank -l eastus2
az aks create -g rg-corebank -n aks-corebank --node-count 3 --node-vm-size Standard_D2s_v5 --generate-ssh-keys
az aks get-credentials -g rg-corebank -n aks-corebank

# EKS (3 nodos 2 vCPU/8 GiB)
eksctl create cluster --name eks-corebank --region us-east-1 --node-type t3.large --nodes 3
```

### 2. Desplegar (un solo comando)
```bash
./scripts/deploy.sh          # crea namespaces, genera el secreto JWT, aplica todo y espera a que esté listo
./scripts/status.sh          # estado de los 4 namespaces y URL del frontend
```
`kubectl apply -k k8s` es el núcleo; el script añade lo que Kubernetes no puede declarar sin versionar secretos: **las llaves JWT se generan en el momento** (privada solo en `corebank-identidad`, pública en los otros dominios).

### 3. Usar
```bash
kubectl -n corebank-canales get svc frontend      # EXTERNAL-IP → http://<ip>
./scripts/load.sh stop | start 2 | logs           # controlar el generador de carga
./scripts/undeploy.sh                             # borrar todo
```
Usuario demo precargado: `testuser` / `bankofanthos`.

### Prueba local sin Kubernetes
```bash
cd dev && ./gen-keys.sh && docker compose --profile load up -d --build   # http://localhost:8080
```

## Cómo observarla (sin tocar el código)

Esta es la app **virgen**. Ejemplo con **Dynatrace**: instala el Dynatrace Operator y un `DynaKube` con `cloudNativeFullStack` (o `applicationMonitoring`) cuyo `namespaceSelector` abarque `corebank.pe/dominio` (`canales`, `identidad`, `ledger`), y OneAgent descubrirá servicios, trazas distribuidas Python ↔ Java ↔ PostgreSQL, JVM, Kubernetes y logs. Todos los namespaces llevan la etiqueta `corebank.pe/dominio` y los pods `team`, `tier`, `application`, útiles para tags y ruteo de alertas por equipo. Las skills de Dynatrace del workspace (`dt-setup-oneagent`, `dt-obs-kubernetes`…) guían la instalación.

Los manifiestos mantienen `ENABLE_TRACING=false` y `ENABLE_METRICS=false`: se eliminó el exportador propietario de Google Cloud Trace que traía Bank of Anthos, para que la app sea neutral en AKS/EKS.

## Estructura

```
.
├── src/frontend/         # Python/Flask en español + soles + inyección de fallos (sin OTel)
├── src/loadgenerator/    # Locust: todos los flujos, montos en soles, fallos funcionales
├── k8s/                  # Kustomize: 00-namespaces + canales/identidad/ledger/load
├── scripts/              # deploy, undeploy, status, load, build-push-images
├── dev/                  # docker compose para probar localmente
├── docs/                 # ARQUITECTURA.md, FALLOS.md
└── .github/workflows/    # build-images.yml (GHCR)
```

## Limitaciones conocidas

* Los backends Java/Python **no se modificaron**, por eso las cuentas conservan el formato de Bank of Anthos: **10 dígitos** y código interbancario de **9 dígitos** (no el CCI peruano de 20 dígitos). El DNI se guarda en el campo `ssn`; el departamento en `state` (2 letras).
* Las bases de datos usan `emptyDir` (se reinician con los datos demo). Para persistir, cambiar a `volumeClaimTemplates`.
* Imágenes de Bank of Anthos fijadas por digest a `v0.6.11`.

## Licencia y atribución

Apache License 2.0. Obra derivada de [Bank of Anthos](https://github.com/GoogleCloudPlatform/bank-of-anthos) © Google LLC. Ver [LICENSE](LICENSE) y [NOTICE](NOTICE). Proyecto independiente: no es un producto oficial de Google ni de Dynatrace.
