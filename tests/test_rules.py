import unittest

from rules import Producto, ReglaError, cantidad_minima_efectiva, validar_cantidad


def producto(**overrides) -> Producto:
    base = dict(
        id=1,
        code="MERB-001",
        name="Paracetamol 500mg",
        price=1.0,
        price_with_tax=1.12,
        current_stock=100,
        min_purchase_qty=2,
        group_sale=False,
        group_size=0,
    )
    base.update(overrides)
    return Producto(**base)


class CantidadMinima(unittest.TestCase):
    def test_rechaza_uno_cuando_minimo_es_dos(self):
        with self.assertRaises(ReglaError) as ctx:
            validar_cantidad(producto(), 1)
        self.assertIn("mínima", str(ctx.exception))
        self.assertIn("2", str(ctx.exception))

    def test_acepta_minimo_exacto(self):
        self.assertEqual(validar_cantidad(producto(), 2), 2)

    def test_minimo_por_ruta_gana_si_es_mayor(self):
        self.assertEqual(cantidad_minima_efectiva(producto(), 6), 6)
        self.assertEqual(cantidad_minima_efectiva(producto(), 1), 2)

    def test_cantidad_invalida(self):
        for bad in (0, -3):
            with self.assertRaises(ReglaError):
                validar_cantidad(producto(), bad)

    def test_grupo_debe_ser_multiplo(self):
        p = producto(group_sale=True, group_size=3, min_purchase_qty=3)
        with self.assertRaises(ReglaError) as ctx:
            validar_cantidad(p, 4)
        self.assertIn("grupos de 3", str(ctx.exception))
        self.assertEqual(validar_cantidad(p, 6), 6)

    def test_stock_insuficiente(self):
        p = producto(current_stock=5)
        with self.assertRaises(ReglaError) as ctx:
            validar_cantidad(p, 10)
        self.assertIn("Solo hay 5 unidades", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
