"""El Yappy Comercial de la empresa en el pie de los documentos (lote del jefe, 1.9).

Un dato, un solo dueño: ``res.company.dcasa_yappy_comercial`` (``dcasa_base``). Con valor, el pie de la factura y de
la cotización dicen «Pague con Yappy Comercial: @…»; vacío, el documento queda letra por letra como el aprobado
(``test_documentos_intactos``). El nombre de prueba es inventado.
"""
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .documentos import DocumentosDePrueba, comparar_con_lo_aprobado
from .test_documentos_intactos import INFORME_COTIZACION, INFORME_FACTURA

YAPPY_DE_PRUEBA = '@tiendadeprueba'


@tagged('post_install', '-at_install')
class TestYappyEnElPie(DocumentosDePrueba):

    def test_yappy_en_el_pie_de_la_factura_y_la_cotizacion(self):
        self.company.dcasa_yappy_comercial = YAPPY_DE_PRUEBA
        factura = self.html(INFORME_FACTURA, self.factura_completa(), normalizado=False)
        cotizacion = self.html(INFORME_COTIZACION, self.cotizacion(), normalizado=False)
        for nombre, documento in (('factura', factura), ('cotización', cotizacion)):
            with self.subTest(documento=nombre):
                self.assertIn('Pague con Yappy Comercial:', documento)
                self.assertIn(YAPPY_DE_PRUEBA, documento)

    def test_vacio_no_se_imprime_y_el_documento_queda_como_el_aprobado(self):
        self.company.dcasa_yappy_comercial = False
        factura = self.factura_completa()
        self.assertNotIn('Yappy Comercial', self.html(INFORME_FACTURA, factura, normalizado=False))
        comparar_con_lo_aprobado(self, 'factura_completa', self.html(INFORME_FACTURA, factura))

    def test_se_guarda_con_arroba_y_sin_espacios(self):
        self.company.dcasa_yappy_comercial = '  tiendadeprueba '
        self.assertEqual(self.company.dcasa_yappy_comercial, YAPPY_DE_PRUEBA)
        self.company.dcasa_yappy_comercial = ''
        self.assertFalse(self.company.dcasa_yappy_comercial)

    def test_un_nombre_que_no_sirve_no_se_guarda(self):
        for malo in ('@x', '@con espacio raro!', '@' + 'a' * 41):
            with self.subTest(malo=malo), self.assertRaises(ValidationError):
                with self.env.cr.savepoint():
                    self.company.dcasa_yappy_comercial = malo
                    self.company.flush_recordset()
