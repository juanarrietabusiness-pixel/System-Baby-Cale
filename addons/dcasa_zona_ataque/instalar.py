"""Al instalar: la lista se llena en el primer ciclo del cron, no durante el despliegue (con muchas conversaciones, la
primera pasada no debe alargar la instalación)."""


def al_instalar(env):
    cron = env.ref('dcasa_zona_ataque.ir_cron_zona', raise_if_not_found=False)
    if cron:
        cron._trigger()
