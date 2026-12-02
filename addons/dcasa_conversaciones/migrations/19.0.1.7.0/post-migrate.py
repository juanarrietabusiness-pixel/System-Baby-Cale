"""El asistente de las clientas se llama «Caleb» (el dueño de Baby Caleb, 2026-12-02).

Hasta ahora hablaba sin nombre propio («Somos Baby Caleb Panamá»). El nombre vive en Ajustes de Juan
(``nombre_asistente``); la bienvenida se cambia solo si todavía dice una de las de fábrica: lo que alguien ya editó en
Ajustes no se pisa.
"""
NOMBRE = 'Caleb'
BIENVENIDA_NUEVA = 'Buenas, un gusto atenderle. Soy Caleb, de Baby Caleb Panamá 👼🏻'
BIENVENIDAS_DE_FABRICA = (
    'Buenas, un gusto atenderle. Somos Baby Caleb Panamá 👼🏻',
    "Hola, soy Juan de D'CASA.",
)
NOMBRES_DE_D_CASA = ("el equipo de D'CASA", "D'CASA Panamá", "D'CASA")


def migrate(cr, version):
    cr.execute('UPDATE dcasa_juan_ajustes SET nombre_asistente = %s WHERE nombre_asistente IS NULL', [NOMBRE])
    cr.execute('UPDATE dcasa_juan_ajustes SET mensaje_bienvenida = %s WHERE mensaje_bienvenida IN %s',
               [BIENVENIDA_NUEVA, BIENVENIDAS_DE_FABRICA])
    cr.execute('UPDATE dcasa_juan_ajustes SET nombre_publico = %s WHERE nombre_publico IN %s',
               ['Baby Caleb Panamá', NOMBRES_DE_D_CASA])
