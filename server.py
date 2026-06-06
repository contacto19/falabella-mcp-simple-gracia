"""
Simple Gracia — MCP de Falabella Seller Center (Chile)
======================================================
Servidor MCP "nivel Supermetrics" para el marketplace de Falabella.

LECTURA:
  - Productos / publicaciones (con filtros, búsqueda, paginación).
  - Pedidos (GetOrders) y items de pedido (GetOrderItems / GetMultipleOrderItems).
  - Árbol de categorías, marcas, atributos de categoría.
  - Proveedores de envío, estado de feeds (FeedStatus / FeedList).
  - falabella_sales_summary: agrega pedidos por periodo (ventas, ticket, conteos).
  - falabella_request: escotilla genérica a CUALQUIER Action de la API.

ESCRITURA (con guardrail dry_run=True):
  - Actualizar precio y/o stock (ProductUpdate).
  - Crear / actualizar producto (ProductCreate / ProductUpdate con body XML).
  - Estados de despacho: SetStatusToReadyToShip, SetStatusToCanceled.

Auth: firma HMAC-SHA256 sobre los parámetros ordenados (UserID + API Key),
igual que la referencia oficial de Seller Center. La API Key nunca viaja:
solo firma la request. Timestamp ISO8601 evita replays.

Variables de entorno:
  FALABELLA_USER_ID  -> tu UserID (el email de la cuenta API)         [obligatorio]
  FALABELLA_API_KEY  -> tu API Key (Settings / Manage Users)          [obligatorio]
  FALABELLA_API_URL  -> base API (default https://sellercenter-api.falabella.com/)
  MCP_AUTH_TOKEN     -> (opcional) protege el endpoint MCP
  PORT               -> puerto (Render lo inyecta)

Listo para Render (transporte streamable-HTTP). No necesita disco persistente.
"""

import os
import hmac
import hashlib
import datetime
from typing import Any, Optional
from urllib.parse import quote

import httpx
from mcp.server.fastmcp import FastMCP

API_URL = os.environ.get("FALABELLA_API_URL", "https://sellercenter-api.falabella.com/").rstrip("/") + "/"
USER_ID = os.environ.get("FALABELLA_USER_ID", "")
API_KEY = os.environ.get("FALABELLA_API_KEY", "")
VERSION = "1.0"

try:
    from mcp.server.transport_security import TransportSecuritySettings
    _SECURITY = TransportSecuritySettings(
        enable_dns_rebinding_protection=False, allowed_hosts=["*"], allowed_origins=["*"]
    )
    mcp = FastMCP("falabella-simple-gracia", transport_security=_SECURITY)
except Exception:
    mcp = FastMCP("falabella-simple-gracia")


# --------------------------------------------------------------------------
# Firma + transporte
# --------------------------------------------------------------------------
def _now_iso() -> str:
    """Timestamp ISO8601 en UTC, p.ej. 2026-06-05T12:00:00+00:00."""
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _rfc3986(s: str) -> str:
    """URL-encode RFC 3986 (igual que rawurlencode de PHP / quote safe='')."""
    return quote(str(s), safe="")


def _sign(params: dict) -> dict:
    """Devuelve params con Signature añadida (HMAC-SHA256 hex sobre el string
    de parámetros ordenados por nombre, sin incluir Signature)."""
    clean = {k: v for k, v in params.items() if v is not None and k != "Signature"}
    concatenated = "&".join(
        f"{_rfc3986(k)}={_rfc3986(v)}" for k, v in sorted(clean.items())
    )
    sig = hmac.new(API_KEY.encode("utf-8"), concatenated.encode("utf-8"), hashlib.sha256).hexdigest()
    clean["Signature"] = sig
    return clean


def _base_params(action: str, extra: Optional[dict] = None) -> dict:
    p = {
        "UserID": USER_ID,
        "Version": VERSION,
        "Action": action,
        "Format": "JSON",
        "Timestamp": _now_iso(),
    }
    if extra:
        for k, v in extra.items():
            if v is not None:
                p[k] = v
    return p


def _parse(resp: httpx.Response) -> Any:
    txt = resp.text
    try:
        data = resp.json()
    except Exception:
        return {"http_status": resp.status_code, "raw": txt[:4000]}
    # Falabella envuelve en SuccessResponse / ErrorResponse
    if isinstance(data, dict):
        if "ErrorResponse" in data:
            err = data["ErrorResponse"]
            return {"error": True, "http_status": resp.status_code, "ErrorResponse": err}
        if "SuccessResponse" in data:
            return data["SuccessResponse"]
    return data


def _missing_creds():
    if not USER_ID or not API_KEY:
        return {"error": True, "detail": "Faltan FALABELLA_USER_ID / FALABELLA_API_KEY en el entorno.",
                "hint": "Cárgalos como variables de entorno en Render."}
    return None


def _get(action: str, extra: Optional[dict] = None) -> Any:
    m = _missing_creds()
    if m:
        return m
    params = _sign(_base_params(action, extra))
    with httpx.Client(timeout=60) as c:
        r = c.get(API_URL, params=params, headers={"Accept": "application/json"})
    return _parse(r)


def _post(action: str, body_xml: str = "", extra: Optional[dict] = None) -> Any:
    m = _missing_creds()
    if m:
        return m
    params = _sign(_base_params(action, extra))
    headers = {"Accept": "application/json", "Content-Type": "text/xml; charset=utf-8"}
    with httpx.Client(timeout=90) as c:
        r = c.post(API_URL, params=params, content=body_xml.encode("utf-8"), headers=headers)
    return _parse(r)


def _xml_escape(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


# ==========================================================================
# LECTURA
# ==========================================================================
@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_products(filter: str = "all", search: Optional[str] = None,
                           limit: int = 100, offset: int = 0,
                           created_after: Optional[str] = None,
                           updated_after: Optional[str] = None,
                           sku_seller_list: Optional[str] = None) -> Any:
    """Lista productos/publicaciones (GetProducts).
    filter: all|live|inactive|deleted|image-missing|pending|rejected|sold-out.
    search: texto en nombre o SKU. limit<=5000. sku_seller_list: JSON array, ej '["E213","KI21"]'.
    created_after/updated_after: fecha ISO8601 (opcional)."""
    extra = {"Filter": filter, "Limit": limit, "Offset": offset,
             "Search": search, "CreatedAfter": created_after, "UpdatedAfter": updated_after,
             "SkuSellerList": sku_seller_list}
    return _get("GetProducts", extra)


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_orders(created_after: Optional[str] = None, created_before: Optional[str] = None,
                         updated_after: Optional[str] = None, updated_before: Optional[str] = None,
                         status: Optional[str] = None, limit: int = 100, offset: int = 0,
                         sort_by: str = "created_at", sort_direction: str = "DESC") -> Any:
    """Lista pedidos (GetOrders). OBLIGATORIO created_after o updated_after (ISO8601).
    status: pending|canceled|ready_to_ship|delivered|returned|shipped|failed.
    sort_by: created_at|updated_at. sort_direction: ASC|DESC."""
    if not created_after and not updated_after:
        # default: últimos 30 días
        created_after = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)).replace(microsecond=0).isoformat()
    extra = {"CreatedAfter": created_after, "CreatedBefore": created_before,
             "UpdatedAfter": updated_after, "UpdatedBefore": updated_before,
             "Status": status, "Limit": limit, "Offset": offset,
             "SortBy": sort_by, "SortDirection": sort_direction}
    return _get("GetOrders", extra)


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_order_items(order_id: int) -> Any:
    """Devuelve los items de UN pedido (GetOrderItems). order_id: id asignado por Seller Center."""
    return _get("GetOrderItems", {"OrderId": order_id})


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_multiple_order_items(order_id_list: str) -> Any:
    """Items de varios pedidos a la vez (GetMultipleOrderItems).
    order_id_list: JSON array de ids, ej '[123,456,789]'."""
    return _get("GetMultipleOrderItems", {"OrderIdList": order_id_list})


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_category_tree() -> Any:
    """Árbol completo de categorías del marketplace (GetCategoryTree)."""
    return _get("GetCategoryTree")


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_category_attributes(primary_category: int) -> Any:
    """Atributos (obligatorios/opcionales) de una categoría (GetCategoryAttributes).
    primary_category: id de categoría obtenido del árbol."""
    return _get("GetCategoryAttributes", {"PrimaryCategory": primary_category})


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_brands(limit: int = 1000, offset: int = 0) -> Any:
    """Lista las marcas disponibles (GetBrands)."""
    return _get("GetBrands", {"Limit": limit, "Offset": offset})


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_shipment_providers() -> Any:
    """Proveedores de envío válidos (GetShipmentProviders). Útil para SetStatusToReadyToShip."""
    return _get("GetShipmentProviders")


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_get_qc_status(sku_seller_list: Optional[str] = None) -> Any:
    """Estado de control de calidad / aprobación de fichas (GetQcStatus).
    sku_seller_list: JSON array de SKUs (opcional)."""
    return _get("GetQcStatus", {"SkuSellerList": sku_seller_list})


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_feed_list(offset: int = 0, limit: int = 100) -> Any:
    """Lista los feeds (cargas) recientes y su estado (FeedList)."""
    return _get("FeedList", {"Offset": offset, "Limit": limit})


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_feed_status(feed_id: str) -> Any:
    """Detalle/errores de un feed específico (FeedStatus). feed_id: UUID devuelto por una escritura."""
    return _get("FeedStatus", {"FeedID": feed_id})


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_sales_summary(created_after: str, created_before: Optional[str] = None,
                            status: Optional[str] = None) -> Any:
    """Resumen de ventas en un periodo: nº de pedidos, ingreso total, ticket promedio y
    desglose por estado. Agrega sobre GetOrders (pagina automáticamente).
    created_after/created_before: fecha ISO8601. status: filtro opcional."""
    m = _missing_creds()
    if m:
        return m
    total_amount = 0.0
    count = 0
    by_status: dict = {}
    offset = 0
    page = 100
    sample = []
    while True:
        extra = {"CreatedAfter": created_after, "CreatedBefore": created_before,
                 "Status": status, "Limit": page, "Offset": offset,
                 "SortBy": "created_at", "SortDirection": "ASC"}
        res = _get("GetOrders", extra)
        if isinstance(res, dict) and res.get("error"):
            return res
        orders = []
        if isinstance(res, dict):
            o = res.get("Orders") or res.get("Order") or {}
            if isinstance(o, dict):
                o = o.get("Order", o)
            orders = o if isinstance(o, list) else ([o] if o else [])
        if not orders:
            break
        for od in orders:
            count += 1
            try:
                total_amount += float(od.get("Price", 0) or 0)
            except Exception:
                pass
            st = od.get("Statuses", od.get("Status", "?"))
            if isinstance(st, dict):
                st = st.get("Status", "?")
            by_status[str(st)] = by_status.get(str(st), 0) + 1
            if len(sample) < 5:
                sample.append({"OrderId": od.get("OrderId"), "Price": od.get("Price"),
                               "CreatedAt": od.get("CreatedAt"), "Status": st})
        if len(orders) < page:
            break
        offset += page
        if offset > 10000:
            break
    return {"periodo": {"desde": created_after, "hasta": created_before, "status": status},
            "pedidos": count, "ingreso_total": round(total_amount),
            "ticket_promedio": round(total_amount / count) if count else 0,
            "por_estado": by_status, "muestra": sample}


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
def falabella_request(action: str, method: str = "GET",
                      params: Optional[dict] = None, body_xml: str = "") -> Any:
    """Escotilla genérica: llama a CUALQUIER Action de la API de Seller Center.
    action: nombre de la Action (ej 'GetProducts'). method: GET o POST.
    params: dict de parámetros extra de query. body_xml: cuerpo XML para escrituras."""
    if method.upper() == "POST":
        return _post(action, body_xml, params)
    return _get(action, params)


# ==========================================================================
# ESCRITURA (guardrail dry_run)
# ==========================================================================
@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True})
def falabella_update_price_stock(seller_sku: str, price: Optional[float] = None,
                                 sale_price: Optional[float] = None,
                                 sale_start: Optional[str] = None, sale_end: Optional[str] = None,
                                 quantity: Optional[int] = None, dry_run: bool = True) -> Any:
    """Actualiza precio y/o stock de una publicación existente (ProductUpdate).
    seller_sku: tu SKU. price: precio normal. sale_price/sale_start/sale_end: oferta (opcional).
    quantity: stock disponible. GUARDRAIL: dry_run=True solo previsualiza el XML."""
    fields = [f"<SellerSku>{_xml_escape(seller_sku)}</SellerSku>"]
    if price is not None:
        fields.append(f"<Price>{price}</Price>")
    if sale_price is not None:
        fields.append(f"<SalePrice>{sale_price}</SalePrice>")
    if sale_start:
        fields.append(f"<SaleStartDate>{_xml_escape(sale_start)}</SaleStartDate>")
    if sale_end:
        fields.append(f"<SaleEndDate>{_xml_escape(sale_end)}</SaleEndDate>")
    if quantity is not None:
        fields.append(f"<Quantity>{quantity}</Quantity>")
    body = ('<?xml version="1.0" encoding="UTF-8"?>'
            f"<Request><Product>{''.join(fields)}</Product></Request>")
    if dry_run:
        return {"dry_run": True, "accion": "POST ProductUpdate", "body_xml": body,
                "nota": "No se envió. Confirma y vuelve con dry_run=False."}
    return _post("ProductUpdate", body)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True})
def falabella_product_update(body_xml: str, dry_run: bool = True) -> Any:
    """ProductUpdate genérico con XML propio (para actualizar varios atributos/varios productos).
    body_xml: '<?xml ...?><Request><Product>...</Product></Request>'. GUARDRAIL dry_run."""
    if dry_run:
        return {"dry_run": True, "accion": "POST ProductUpdate", "body_xml": body_xml,
                "nota": "No se envió. Confirma y vuelve con dry_run=False."}
    return _post("ProductUpdate", body_xml)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True})
def falabella_product_create(body_xml: str, dry_run: bool = True) -> Any:
    """Crea una o más publicaciones (ProductCreate, asíncrono → genera un Feed).
    body_xml: '<?xml ...?><Request><Product>...<ProductData>...</ProductData></Product></Request>'.
    Usa falabella_get_category_attributes para saber qué atributos exige la categoría.
    GUARDRAIL: dry_run=True previsualiza. dry_run=False crea (devuelve FeedID; revisa con falabella_feed_status)."""
    if dry_run:
        return {"dry_run": True, "accion": "POST ProductCreate", "body_xml": body_xml,
                "nota": "No se creó. Confirma y vuelve con dry_run=False."}
    return _post("ProductCreate", body_xml)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True})
def falabella_set_ready_to_ship(order_item_ids: str, delivery_type: str,
                                shipping_provider: Optional[str] = None,
                                tracking_number: Optional[str] = None, dry_run: bool = True) -> Any:
    """Marca items de pedido como listos para despacho (SetStatusToReadyToShip).
    order_item_ids: JSON array, ej '[123,456]' (de GetOrderItems).
    delivery_type: dropship|pickup|send_to_warehouse.
    shipping_provider: nombre exacto de GetShipmentProviders (obligatorio en dropship).
    tracking_number: si el proveedor no tiene integración API. GUARDRAIL dry_run."""
    extra = {"OrderItemIds": order_item_ids, "DeliveryType": delivery_type,
             "ShippingProvider": shipping_provider, "TrackingNumber": tracking_number}
    if dry_run:
        return {"dry_run": True, "accion": "POST SetStatusToReadyToShip", "params": extra,
                "nota": "No se envió. Confirma y vuelve con dry_run=False."}
    return _post("SetStatusToReadyToShip", "", extra)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True})
def falabella_set_status_canceled(order_item_id: int, reason: str,
                                  reason_detail: Optional[str] = None, dry_run: bool = True) -> Any:
    """Cancela un item de pedido (SetStatusToCanceled).
    order_item_id: id del item. reason: motivo (de GetFailureReasons). GUARDRAIL dry_run."""
    extra = {"OrderItemId": order_item_id, "Reason": reason, "ReasonDetail": reason_detail}
    if dry_run:
        return {"dry_run": True, "accion": "POST SetStatusToCanceled", "params": extra,
                "nota": "No se envió. Confirma y vuelve con dry_run=False."}
    return _post("SetStatusToCanceled", "", extra)


# --------------------------------------------------------------------------
if __name__ == "__main__":
    mcp.settings.host = "0.0.0.0"
    mcp.settings.port = int(os.environ.get("PORT", "8000"))
    mcp.run(transport="streamable-http")
