# MCP de Falabella Seller Center — Simple Gracia

Servidor MCP para el marketplace de Falabella (Chile). Lectura + escritura, mismo
patrón que tus MCP de Mercado Libre y Bsale (FastMCP, transporte streamable-HTTP,
desplegable en Render).

## Qué hace

**Lectura (18 tools en total):**
- `falabella_get_products` — publicaciones con filtros (live, inactive, sold-out, pending, rejected…), búsqueda, paginación.
- `falabella_get_orders` — pedidos por fecha/estado.
- `falabella_get_order_items` / `falabella_get_multiple_order_items` — items de pedido.
- `falabella_get_category_tree` / `falabella_get_category_attributes` — categorías y sus atributos obligatorios.
- `falabella_get_brands` — marcas.
- `falabella_get_shipment_providers` — couriers válidos.
- `falabella_get_qc_status` — estado de aprobación de fichas.
- `falabella_feed_list` / `falabella_feed_status` — estado de cargas (feeds).
- `falabella_sales_summary` — **resumen de ventas** agregado por periodo (pedidos, ingreso total, ticket promedio, desglose por estado). Pagina solo.
- `falabella_request` — escotilla genérica a cualquier Action de la API.

**Escritura (con guardrail `dry_run=True` que solo previsualiza):**
- `falabella_update_price_stock` — actualiza precio y/o stock de un SKU (ProductUpdate).
- `falabella_product_update` — ProductUpdate genérico con XML propio.
- `falabella_product_create` — crear publicaciones (ProductCreate, asíncrono → FeedID).
- `falabella_set_ready_to_ship` — marcar items listos para despacho.
- `falabella_set_status_canceled` — cancelar item de pedido.

## Autenticación

La API de Seller Center firma cada request con **HMAC-SHA256** usando tu `UserID` +
`API Key`. La API Key **nunca viaja**: solo firma. (Validado contra el vector de
prueba oficial de la documentación: coincide exacto.)

### Cómo obtener tus credenciales
1. Entra a tu Seller Center: https://sellercenter.falabella.com/
2. Settings (Configuración) → **Manage Users / Gestión de Usuarios**.
3. Copia tu **UserID** (es el email de la cuenta API) y genera/copia tu **API Key**.
4. No las pegues en el chat. Las cargas tú directo en Render como variables de entorno.

## Variables de entorno

| Variable | Valor |
| --- | --- |
| `FALABELLA_USER_ID` | tu UserID (email) |
| `FALABELLA_API_KEY` | tu API Key |
| `FALABELLA_API_URL` | `https://sellercenter-api.falabella.com/` (ya por defecto) |
| `MCP_AUTH_TOKEN` | opcional, protege el endpoint |

## Desplegar en Render (igual que MeLi/Bsale)

1. Crea un repo en GitHub con estos 3 archivos: `server.py`, `requirements.txt`, `render.yaml`.
2. En Render → **New > Blueprint** → conecta el repo. Detecta el `render.yaml`.
3. Pega `FALABELLA_USER_ID` y `FALABELLA_API_KEY` en el dashboard (vienen como `sync: false`).
4. Deploy. La URL del MCP será `https://<servicio>.onrender.com/mcp`.
5. Conéctala en Claude como conector MCP (streamable-HTTP).

## Probar la conexión

Una vez arriba, el primer llamado para validar todo:
- `falabella_get_orders` (trae los últimos 30 días por defecto), o
- `falabella_sales_summary` con `created_after="2026-01-01T00:00:00+00:00"`.

Si la firma o credenciales fallan, la API responde `E007: Login failed. Signature mismatch`
(revisa UserID/API Key) o `E003: Timestamp has expired` (reloj del server desfasado).

## Nota sobre "nivel Supermetrics"

Esta API es operacional (productos, stock, precios, pedidos). Para analítica usa
`falabella_sales_summary` + `falabella_get_orders`/`get_products`: con eso armas tus
dashboards de ventas, ticket y quiebres. La **publicidad** de Falabella (Retail Media)
va por otra plataforma aparte y **no** está en esta API.
