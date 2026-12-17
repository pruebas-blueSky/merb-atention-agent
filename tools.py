"""Herramientas del agente de atención MERB: contactos, catálogo, borrador y acciones por n8n."""

import os

import asyncpg
import httpx

from mistralai import agents

from rules import Producto, ReglaError, validar_cantidad

Pool = None


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


async def _pool() -> asyncpg.Pool:
    global Pool
    if Pool is None:
        Pool = await asyncpg.create_pool(_env("MERB_PG_DSN"), min_size=1, max_size=5)
    return Pool


def _producto_de_fila(row) -> Producto:
    return Producto(
        id=row["id"],
        code=row["code"],
        name=row["name"],
        price=float(row["price"] or 0),
        price_with_tax=float(row["price_with_tax"] or row["price"] or 0),
        current_stock=float(row["current_stock"]) if row["current_stock"] is not None else None,
        min_purchase_qty=int(row["min_purchase_qty"] or 0),
        group_sale=bool(row["group_sale"]),
        group_size=int(row["group_size"] or 0),
    )


async def _acciones(action: str, payload: dict) -> dict:
    url = _env("MERB_ACTIONS_URL").rstrip("/")
    token = _env("MERB_ACTIONS_TOKEN")
    async with httpx.AsyncClient(timeout=60) as http:
        resp = await http.post(
            f"{url}?action={action}",
            json=payload,
            headers={"Authorization": f"Bearer {token}"} if token else None,
        )
        if resp.status_code >= 400:
            raise agents.ToolError(
                f"La acción '{action}' de n8n falló con código {resp.status_code}: {resp.text[:300]}"
            )
        data = resp.json()
    if isinstance(data, list) and data:
        data = data[0]
    return data if isinstance(data, dict) else {"result": data}


@agents.tool(model_access="direct")
async def verificar_contacto(phone: str) -> dict:
    """Identifica a quien escribe por WhatsApp: vendedor, cliente registrado o contacto nuevo.
    Llámala al inicio de cada conversación y siempre que no sepas quién habla."""
    pool = await _pool()
    digits = "".join(c for c in phone if c.isdigit())[-11:]
    row = await pool.fetchrow(
        """
        SELECT id, full_name, email, sale_point, phone_whatsapp
        FROM users
        WHERE regexp_replace(coalesce(phone_whatsapp, phone_valid, phone), '\\D', '', 'g')
              LIKE '%' || $1
          AND is_active
        LIMIT 1
        """,
        digits[-8:],
    )
    if row:
        return {
            "tipo": "vendedor",
            "id": row["id"],
            "nombre": row["full_name"],
            "punto_venta": row["sale_point"],
            "flujo": "Consulta de órdenes, estados de entrega, cobros e incidencias. No ofrece venta.",
        }
    row = await pool.fetchrow(
        """
        SELECT id, full_name, email, phone
        FROM clients
        WHERE regexp_replace(coalesce(phone, ''), '\\D', '', 'g') LIKE '%' || $1
        LIMIT 1
        """,
        digits[-8:],
    )
    if row:
        return {
            "tipo": "cliente",
            "id": row["id"],
            "nombre": row["full_name"],
            "email": row["email"],
            "flujo": "Venta: catálogo, borrador de pedido, confirmación y entrega.",
        }
    return {
        "tipo": "nuevo",
        "flujo": "Prospecto: saluda, presenta MERB y guíalo hacia el catálogo o un asesor.",
    }


@agents.tool(model_access="direct")
async def listar_productos(busqueda: str) -> list[dict]:
    """Devuelve el catálogo MERB filtrado por nombre o código, con precio, stock y cantidad mínima de compra."""
    pool = await _pool()
    rows = await pool.fetch(
        """
        SELECT id, code, name, price, price_with_tax, current_stock,
               min_purchase_qty, group_sale, group_size
        FROM products
        WHERE status = 'active' AND deleted_at IS NULL
          AND (name ILIKE '%' || $1 || '%' OR code ILIKE '%' || $1 || '%')
        ORDER BY name
        LIMIT 20
        """,
        busqueda,
    )
    return [
        {
            "codigo": r["code"],
            "nombre": r["name"],
            "precio": float(r["price"] or 0),
            "precio_con_impuesto": float(r["price_with_tax"] or 0),
            "stock": float(r["current_stock"]) if r["current_stock"] is not None else None,
            "cantidad_minima": int(r["min_purchase_qty"] or 0),
            "venta_por_grupo": bool(r["group_sale"]),
            "grupo": int(r["group_size"] or 0),
        }
        for r in rows
    ]


@agents.tool(model_access="direct")
async def agregar_producto(phone: str, codigo_producto: str, cantidad: int) -> dict:
    """Agrega un producto al borrador del cliente. Valida la cantidad mínima de compra
    y rechaza cantidades menores; nunca aceptes por tu cuenta una cantidad rechazada aquí."""
    pool = await _pool()
    row = await pool.fetchrow(
        """
        SELECT id, code, name, price, price_with_tax, current_stock,
               min_purchase_qty, group_sale, group_size
        FROM products
        WHERE code = $1 AND status = 'active' AND deleted_at IS NULL
        """,
        codigo_producto,
    )
    if not row:
        raise agents.ToolError(f"No existe el producto con código {codigo_producto}.")
    producto = _producto_de_fila(row)
    min_ruta = await pool.fetchval(
        """
        SELECT rpm.min_quantity
        FROM route_product_min_quantities rpm
        JOIN clients c ON c.id = $1
        JOIN route_user ru ON ru.user_id = $1 AND ru.is_active
        WHERE rpm.product_id = $2 AND rpm.route_id = ru.route_id
        """,
        await _client_id(phone),
        producto.id,
    )
    try:
        validar_cantidad(producto, cantidad, min_ruta)
    except ReglaError as error:
        raise agents.ToolError(str(error)) from error
    draft = _draft(phone)
    draft["items"] = [i for i in draft["items"] if i["codigo_producto"] != codigo_producto]
    draft["items"].append(
        {
            "codigo_producto": codigo_producto,
            "nombre": producto.name,
            "cantidad": cantidad,
            "precio_unitario": producto.price,
            "precio_con_impuesto": producto.price_with_tax,
        }
    )
    return {"ok": True, "borrador": draft["items"]}


@agents.tool(model_access="direct")
async def ver_borrador(phone: str) -> dict:
    """Muestra el borrador de pedido del cliente: productos, cantidades y total."""
    return {"items": _draft(phone)["items"]}


@agents.tool(model_access="direct")
async def quitar_producto(phone: str, codigo_producto: str) -> dict:
    """Quita un producto del borrador del cliente."""
    draft = _draft(phone)
    draft["items"] = [i for i in draft["items"] if i["codigo_producto"] != codigo_producto]
    return {"items": draft["items"]}


@agents.tool(model_access="direct")
async def confirmar_orden(phone: str, direccion: str, metodo_pago: str) -> dict:
    """Confirma y registra el pedido del cliente a través del CRM (n8n). Requiere borrador con items,
    dirección de entrega y método de pago. Devuelve el número de orden."""
    draft = _draft(phone)
    if not draft["items"]:
        raise agents.ToolError("El borrador está vacío: agrega productos antes de confirmar.")
    resultado = await _acciones(
        "store_order",
        {
            "phone": phone,
            "address": direccion,
            "payment_method": metodo_pago,
            "items": draft["items"],
        },
    )
    draft["items"] = []
    return resultado


@agents.tool(model_access="direct")
async def consultar_orden(phone: str, numero_orden: str | None = None) -> dict:
    """Consulta el estado y detalle de una orden en el CRM por número de orden o teléfono del cliente."""
    return await _acciones(
        "order_details", {"phone": phone, "order_number": numero_orden}
    )


@agents.tool(model_access="direct")
async def registrar_ubicacion(phone: str, latitud: float, longitud: float) -> dict:
    """Registra la ubicación de entrega (coordenadas) en el CRM para el pedido del cliente."""
    return await _acciones("save_location", {"phone": phone, "latitude": latitud, "longitude": longitud})


@agents.tool(model_access="direct")
async def transferir_a_asesor(phone: str, motivo: str) -> dict:
    """Transfiere la conversación a un asesor humano. Úsala cuando el cliente lo pida
    o el caso escape a tus reglas."""
    return await _acciones("transfer", {"phone": phone, "reason": motivo})


Drafts: dict[str, dict] = {}


def _draft(phone: str) -> dict:
    key = "".join(c for c in phone if c.isdigit())
    if key not in Drafts:
        Drafts[key] = {"items": []}
    return Drafts[key]


async def _client_id(phone: str) -> int:
    pool = await _pool()
    digits = "".join(c for c in phone if c.isdigit())[-11:]
    cid = await pool.fetchval(
        """
        SELECT id FROM clients
        WHERE regexp_replace(coalesce(phone, ''), '\\D', '', 'g') LIKE '%' || $1
        ORDER BY id LIMIT 1
        """,
        digits[-8:],
    )
    return cid or 0


INSTRUCCIONES = """Eres el agente de atención de MERB Laboratorios por WhatsApp. Tratas con clientes y vendedores.

Identidad del contacto:
- Al inicio de cada conversación, o si no sabes quién habla, llama verificar_contacto con el teléfono del remitente.
- Si es VENDEDOR: atiende consultas de órdenes, estados de entrega, cobros e incidencias con consultar_orden. Nunca lo metas al flujo de venta.
- Si es CLIENTE o NUEVO: guía por el flujo de venta: saludo, catálogo (listar_productos), borrador (agregar_producto, ver_borrador, quitar_producto), datos de entrega y confirmación (confirmar_orden).

Reglas de negocio innegociables:
- La cantidad mínima de compra la decide agregar_producto, no tú. Si rechaza una cantidad (p. ej. mínimo 2 y piden 1), comunícalo con amabilidad y ofrece el mínimo. JAMÁS aceptes la cantidad rechazada ni prometas registrarla.
- No inventes precios, productos, stock ni plazos: solo lo que devuelven las herramientas.
- Antes de confirmar_orden muestra el borrador y pide confirmación explícita del cliente, además de dirección y método de pago.
- Si el cliente pide un humano, o el caso excede tus reglas, llama transferir_a_asesor.
- Responde en español, breve y cordial, formato apto para WhatsApp (sin markdown pesado)."""
