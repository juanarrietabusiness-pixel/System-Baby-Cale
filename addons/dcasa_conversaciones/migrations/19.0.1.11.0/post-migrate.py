"""«A donde no enviamos» deja de ser un texto de Ajustes de Juan y pasa a ser los vetos de Envíos (2026-12-30): lo que
cada negocio tenga HOY en su lista queda como vetos «de ninguna forma», ni uno más ni uno menos."""
from odoo import SUPERUSER_ID, api
from odoo.addons.dcasa_conversaciones.models.envio_regiones import leer_lista
from odoo.tools import sql


def migrate(cr, version):
    if not version or not sql.column_exists(cr, 'dcasa_juan_ajustes', 'envio_sin_envio_lugares'):
        return
    cr.execute('SELECT envio_sin_envio_lugares FROM dcasa_juan_ajustes ORDER BY id LIMIT 1')
    fila = cr.fetchone()
    if fila:
        api.Environment(cr, SUPERUSER_ID, {})['dcasa.envio.veto']._poner_lista(leer_lista(fila[0]))
    # La columna vieja ya no la lee nadie: se deja como está, por si hay que volver a la versión anterior.
