"""Punto único de arranque del ERP Gestión Judicial.

start.py no contiene rutas ni reglas de negocio. La aplicación y sus rutas
viven en main.py; agenda_service.py concentra exclusivamente la lógica de
agenda/vencimientos y se registra una sola vez durante el bootstrap.
"""
from __future__ import annotations

import os
import threading
import time

from dotenv import load_dotenv
import uvicorn

load_dotenv()

import agenda_service
import db
import main
import migrate
import security
import session_store
import schema_preflight
import sms_cartera_runtime
import sms_saldo_service
import sms_router
import usuarios_service
from observability import log_msg

def _verificar_dependencias_sms() -> None:
    """Verificación de contrato SMS antes de aceptar tráfico."""
    required = {
        "sms_router.router": getattr(sms_router, "router", None),
        "sms_router._candidatos_cartera": getattr(sms_router, "_candidatos_cartera", None),
        "sms_router._reclamar_lote": getattr(sms_router, "_reclamar_lote", None),
        "sms_saldo_service.calcular_saldo_ph": getattr(sms_saldo_service, "calcular_saldo_ph", None),
        "sms_saldo_service.enriquecer_candidatos": getattr(sms_saldo_service, "enriquecer_candidatos", None),
        "sms_saldo_service.actualizar_item_cola": getattr(sms_saldo_service, "actualizar_item_cola", None),
        "sms_cartera_runtime.install": getattr(sms_cartera_runtime, "install", None),
    }
    faltantes = [nombre for nombre, obj in required.items() if obj is None]
    if faltantes:
        raise RuntimeError(
            "[SMS PREFLIGHT] Dependencias SMS ausentes: " + ", ".join(faltantes)
        )



def _ejecutar_mantenimiento_segundo_plano() -> None:
    """Tareas no estructurales que no deben modificar el esquema al arrancar."""
    time.sleep(1)
    log_msg("⚙️ [BACKGROUND]", "Iniciando verificaciones de mantenimiento no estructural...")
    try:
        migrated = security.migrate_legacy_passwords(db.POOL)
        if migrated:
            log_msg("🔑 [SEGURIDAD]", f"Contraseñas heredadas migradas: {migrated}")
    except Exception as exc:
        log_msg("⚠️ [SEGURIDAD]", f"Aviso en migración de credenciales: {exc}")
    try:
        perfiles = usuarios_service.ensure_perfiles_schema()
        log_msg(
            "👤 [PERFILES]",
            "Esquema de perfiles verificado",
            migrados_admin=perfiles.get("migrados_admin", 0),
        )
    except Exception as exc:
        log_msg("⚠️ [PERFILES]", f"Aviso al asegurar perfiles: {exc!r}")
    try:
        session_store.ensure_schema()
    except Exception as exc:
        log_msg("⚠️ [SESIONES]", f"Aviso al asegurar sesiones_revocadas: {exc!r}")
    log_msg("✅ [BACKGROUND]", "Mantenimiento no estructural completado")


if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))

    # El pool de PostgreSQL sigue siendo perezoso; esta llamada solo instala
    # la capa de acceso, no fuerza una conexión contra Neon.
    db.install_psycopg2_pool()
    import modo_pruebas

    if modo_pruebas.activo():
        log_msg(
            "🧪 [MODO PRUEBAS]",
            f"Esquema {modo_pruebas.esquema()}; public no se usa para escrituras",
        )

    # Bloquea el despliegue (Render conserva la versión anterior) si hay
    # migraciones pendientes o rotas. Ver MIGRATIONS_MODE en migrate.py.
    log_msg("🧱 [MIGRACIONES]", "Verificando migraciones antes del tráfico...")
    try:
        if modo_pruebas.activo():
            aplicadas = migrate.apply_pending(log=lambda m: log_msg("🧱 [MIGRACIONES]", m))
            log_msg("🧱 [MIGRACIONES]", f"Modo pruebas: migraciones aplicadas solo en el esquema de pruebas: {aplicadas or 'ninguna'}")
        migrate.ensure_up_to_date(log=lambda m: log_msg("🧱 [MIGRACIONES]", m))
    except migrate.MigrationError as exc:
        log_msg("❌ [MIGRACIONES]", f"Arranque abortado: {exc}")
        raise SystemExit(1)

    log_msg("🔧 [SCHEMA PREFLIGHT]", "Verificando contrato estructural antes del tráfico...")
    schema_preflight.verify()
    log_msg("✅ [SCHEMA PREFLIGHT]", "Contrato estructural verificado.")

    _verificar_dependencias_sms()
    sms_router._ensure_sms_schema()

    # proceso_partes es la relación canónica persistida; Fase 14 eliminó
    # el runtime de compatibilidad. No hay sincronizadores legacy al arrancar.

    # SMS agrega cartera procesal a la cartera PH sin usar pretensiones como saldo.
    sms_cartera_runtime.install()

    # Registro único de las rutas de agenda sobre main.app. No hay lógica de
    # negocio ni duplicación de endpoints dentro del arranque.
    agenda_service.register_routes()

    hilo_mantenimiento = threading.Thread(
        target=_ejecutar_mantenimiento_segundo_plano,
        daemon=True,
        name="erp-mantenimiento",
    )
    hilo_mantenimiento.start()

    def _preparar_libreoffice() -> None:
        try:
            import acuerdo_export

            acuerdo_export.asegurar_libreoffice_portable()
            log_msg("📄 [ACUERDO]", "LibreOffice listo para el PDF del posible acuerdo")
        except Exception as exc:
            log_msg("⚠️ [ACUERDO]", f"No se pudo preparar LibreOffice: {exc}")

    threading.Thread(
        target=_preparar_libreoffice,
        daemon=True,
        name="libreoffice-portable",
    ).start()

    def _rellenar_saldos() -> None:
        try:
            import crm_service

            hechos = crm_service.backfill_liquidaciones_pendientes()
            log_msg("💧 [CRM]", f"Saldos del mes completados: {hechos}")
            # Probabilidad de pago: se recalcula una vez al mes, junto con la liquidación.
            import crm_probabilidad_service

            calculadas = crm_probabilidad_service.recalcular_mes()
            log_msg("📈 [CRM]", f"Probabilidad de pago del mes calculada: {calculadas}")
        except Exception as exc:
            log_msg("⚠️ [CRM]", f"No se pudieron completar los saldos: {exc}")

    threading.Thread(
        target=_rellenar_saldos,
        daemon=True,
        name="crm-saldos",
    ).start()

    log_msg("🚀 [ARRANQUE]", f"Iniciando ERP en puerto {port}...")
    uvicorn.run("main:app", host="0.0.0.0", port=port)
