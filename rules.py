"""Reglas de negocio de MERB: cantidades mínimas y venta por grupos."""

from dataclasses import dataclass


class ReglaError(Exception):
    """Error de validación que el agente comunica al cliente tal cual."""


@dataclass(frozen=True)
class Producto:
    id: int
    code: str
    name: str
    price: float
    price_with_tax: float
    current_stock: float
    min_purchase_qty: int
    group_sale: bool
    group_size: int


def cantidad_minima_efectiva(
    producto: Producto, min_por_ruta: int | None = None
) -> int:
    if min_por_ruta is not None and min_por_ruta > 0:
        return max(min_por_ruta, producto.min_purchase_qty or 0)
    return producto.min_purchase_qty or 0


def validar_cantidad(producto: Producto, cantidad: int, min_por_ruta: int | None = None) -> int:
    if cantidad is None or not isinstance(cantidad, int) or isinstance(cantidad, bool):
        raise ReglaError("La cantidad debe ser un número entero.")
    if cantidad <= 0:
        raise ReglaError("La cantidad debe ser al menos 1 unidad.")
    minimo = cantidad_minima_efectiva(producto, min_por_ruta)
    if cantidad < minimo:
        raise ReglaError(
            f"La cantidad mínima de {producto.name} es {minimo} unidades. "
            f"No se puede agregar {cantidad}. Ofrece al cliente comprar {minimo} unidades."
        )
    if producto.group_sale and producto.group_size and producto.group_size > 1:
        if cantidad % producto.group_size != 0:
            raise ReglaError(
                f"{producto.name} se vende en grupos de {producto.group_size} unidades. "
                f"La cantidad debe ser múltiplo de {producto.group_size}."
            )
    if producto.current_stock is not None and cantidad > producto.current_stock:
        raise ReglaError(
            f"Solo hay {producto.current_stock} unidades de {producto.name} disponibles."
        )
    return cantidad
