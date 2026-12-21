# Tasa de fallos 5 % – 30 % por flujo

Cada flujo de CoreBank Perú tiene una **tasa de fallo objetivo** `r` sorteada con distribución uniforme en
`[FAULT_RATE_MIN, FAULT_RATE_MAX]` = **[5 %, 30 %]** y re-sorteada cada `FAULT_REROLL_SECONDS` (300 s).

Los flujos de escritura reparten el presupuesto a partes iguales entre loadgenerator y frontend, de modo que la
tasa combinada observada es `0.5·r_load + 0.5·r_front` ∈ [5 %, 30 %]. Los de lectura solo los puede romper el frontend.

| Flujo | Lo provoca el loadgenerator (funcional) | Lo inyecta el frontend (técnico) | Participación frontend |
|---|---|---|---|
| `login` | contraseña incorrecta, usuario inexistente | HTTP 500/503, timeout | 50 % |
| `signup` | usuario duplicado, contraseñas distintas, DNI vacío | HTTP 500/503, timeout | 50 % |
| `deposit` | monto 0, cuenta externa inválida, ruteo propio | HTTP 500/503, timeout, **401 aguas abajo** | 50 % |
| `payment` | saldo insuficiente, cuenta inválida, monto no numérico | HTTP 500/503, timeout, **401 aguas abajo** | 50 % |
| `consent` (Open Banking) | redirect_uri inválido, consentimiento denegado, CSRF inválido | HTTP 500/503, timeout | 50 % |
| `saldo` | — | **401 aguas abajo** o timeout hacia `balancereader` | 100 % |
| `historial` | — | **401 aguas abajo** o timeout hacia `transactionhistory` | 100 % |
| `contactos` | — | **401 aguas abajo** o timeout hacia `contacts` | 100 % |

## Tipos de fallo técnico

| `kind` | Qué ocurre | Qué verás en la herramienta de observabilidad |
|---|---|---|
| `http500` / `http503` | El frontend responde error sin llamar al backend | Error en el servicio `frontend`, log `FALLA_SIMULADA` |
| `timeout` | La llamada al backend usa timeout de 1 ms | Error de cliente en `frontend`; el backend sí procesa la petición |
| `auth` | El JWT viaja corrompido | **Error real 401 en `balancereader`/`ledgerwriter`/…**, causa raíz en otro namespace |

## Ver y ajustar

```bash
kubectl -n corebank-canales port-forward svc/frontend 8080:80 &
curl -s localhost:8080/fallas | jq        # tasas vigentes por flujo

kubectl -n corebank-canales edit configmap fault-config      # FAULT_RATE_MIN/MAX, FAULT_INJECTION_ENABLED=false...
kubectl -n corebank-canales rollout restart deploy/frontend
```

Cada fallo inyectado deja en el log del frontend una línea `FALLA_SIMULADA flujo=<f> tipo=<k> tasa_objetivo=<r>`.
En el loadgenerator los fallos funcionales aparecen en las estadísticas de Locust con el texto `funcional:<flujo>:<variante>:provocado`.

> Nota: además de estos fallos, un `payment` puede fallar por saldo real insuficiente si una cuenta nació con un
> depósito inicial bajo (p. ej. S/ 1,200) y recibió pagos grandes. Es un rechazo de negocio legítimo.
