import re
"""Modelos de entrada HTTP (pydantic), extraídos de aplicacion.py.

ARC-A01 (#334): viven aparte de la fábrica de la app para que los módulos
de rutas los importen sin circularidad.
"""
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .. import agente, canal_publico, roles
from .. import documento as documento_mod
from .. import leads as leads_mod
from ..tipos_habitacion import MAX_LOTE, PATRON_ID_TIPO, PATRON_PREFIJO



SIN_CAMA_ADICIONAL = "La V1 no admite cama adicional: si no caben, se ofrece otra habitación."


def _sin_cama_adicional(valor: bool | None) -> bool | None:
    """C01 (22-12-2026): la V1 no agrega camas ni personas extra a una habitación."""
    if valor:
        raise ValueError(SIN_CAMA_ADICIONAL)
    return valor

class Credenciales(BaseModel):
    usuario: str
    clave: str
    totp: str | None = Field(default=None, min_length=6, max_length=10)


class CodigoTotpIn(BaseModel):
    codigo: str = Field(min_length=6, max_length=10)


class ClaveActualIn(BaseModel):
    """SEC-A02 (#327): clave actual para reautenticar operaciones sensibles
    del segundo factor (reemplazar el autenticador o desactivarlo). Cualquier
    largo no vacío: la validación de la clave la hace `reautenticar_clave`
    (401), no el esquema — un 422 aquí filtraría el chequeo de autorización."""
    clave: str = Field(min_length=1)


MAX_ITEMS_EQUIPAMIENTO = 20
MAX_LARGO_ITEM_EQUIPAMIENTO = 40


class HabitacionIn(BaseModel):
    tipo: str = Field(min_length=1, max_length=50)
    capacidad: int = Field(gt=0, le=30)
    # Requisito 4.1 (#530): ficha completa. Un campo ausente no cambia lo guardado; `null` (o texto
    # vacío) borra el dato. Así los clientes que solo envían tipo y capacidad no pierden nada.
    camas: str | None = Field(default=None, max_length=120)
    bano: Literal["privado", "compartido"] | None = None
    equipamiento: list[str] | None = None

    @field_validator("tipo")
    @classmethod
    def _tipo_sin_bordes(cls, valor: str) -> str:
        valor = valor.strip()
        if not valor:
            raise ValueError("el tipo no puede quedar vacío")
        return valor

    @field_validator("camas")
    @classmethod
    def _camas_sin_bordes(cls, valor: str | None) -> str | None:
        return (valor or "").strip() or None

    @field_validator("equipamiento")
    @classmethod
    def _equipamiento_limpio(cls, valor: list[str] | None) -> list[str] | None:
        """Sin bordes, sin vacíos y sin repetidos (sin distinguir mayúsculas), en el orden dado."""
        if valor is None:
            return None
        items: list[str] = []
        vistos: set[str] = set()
        for item in valor:
            item = item.strip()
            if not item or item.casefold() in vistos:
                continue
            if len(item) > MAX_LARGO_ITEM_EQUIPAMIENTO:
                raise ValueError(f"cada elemento del equipamiento admite hasta {MAX_LARGO_ITEM_EQUIPAMIENTO} caracteres")
            vistos.add(item.casefold())
            items.append(item)
        if len(items) > MAX_ITEMS_EQUIPAMIENTO:
            raise ValueError(f"el equipamiento admite hasta {MAX_ITEMS_EQUIPAMIENTO} elementos")
        return items or None

    def ficha_enviada(self) -> dict:
        """Solo los campos de la ficha que vinieron en el cuerpo (los ausentes no se tocan)."""
        return {campo: getattr(self, campo) for campo in ("camas", "bano", "equipamiento") if campo in self.model_fields_set}


# spec-hotel-operacion-v1 §2.2: id estable y apto para URL (clave primaria).
PATRON_ID_HABITACION = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$"


class ServicioIn(BaseModel):
    en_servicio: bool
    motivo: str | None = Field(default=None, max_length=200)
    # Retiro por fechas [desde, hasta): con `hasta` la habitación vuelve sola a la venta ese día;
    # sin `hasta` queda retirada hasta que se reincorpore (2026-12-20).
    desde: date | None = None
    hasta: date | None = None

    @model_validator(mode="after")
    def _rango(self):
        if self.en_servicio and (self.desde or self.hasta):
            raise ValueError("las fechas solo aplican al retirar de operación")
        if self.desde and not self.hasta:
            raise ValueError("indica qué día vuelve a la venta cuando das la fecha de inicio")
        if self.hasta and self.hasta <= max(self.desde or date.today(), date.today()):
            raise ValueError("el día en que vuelve a la venta debe ser posterior al inicio y a hoy")
        return self


class HuespedIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=200)
    documento: str | None = Field(default=None, max_length=50)
    # #367: con tipo, el documento es obligatorio y se valida (RUT por dígito
    # verificador; pasaporte alfanumérico). Sin tipo se acepta el texto
    # heredado (conversiones y clientes anteriores).
    documento_tipo: Literal["rut", "pasaporte"] | None = None
    # #454: contacto del titular para confirmar y avisar; opcional para no romper clientes anteriores
    # (la pantalla /hotel/reserva sí exige al menos uno, salvo en reservas provisorias).
    correo: str | None = Field(default=None, max_length=120)
    telefono: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _contacto_valido(self):
        if self.correo is not None:
            self.correo = self.correo.strip().lower() or None
            if self.correo and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", self.correo):
                raise ValueError("correo inválido")
        if self.telefono is not None and self.telefono.strip():
            normalizado = canal_publico.telefono_e164(self.telefono)
            if normalizado is None:
                raise ValueError("teléfono inválido: de 8 a 15 dígitos")
            self.telefono = normalizado
        else:
            self.telefono = None
        return self

    @model_validator(mode="after")
    def _documento_valido(self):
        if self.documento_tipo is not None:
            try:
                self.documento = documento_mod.normalizar(self.documento_tipo, self.documento or "")
            except documento_mod.DocumentoInvalido as error:
                raise ValueError(str(error)) from error
        return self


def _exigir_monto_agencia(canal: str, montos: list[int | None], con_otra_tarifa: bool) -> None:
    """Agencia externa (Booking, Airbnb): se registra el monto que cobró el sitio (alcance V1, 2026-12-22)."""
    if canal != "ota":
        if any(m is not None for m in montos):
            raise ValueError("monto_agencia_clp solo va en reservas de agencia externa (canal ota)")
        return
    if any(m is None for m in montos):
        raise ValueError("indica monto_agencia_clp: lo que cobró el sitio por toda la estadía")
    if con_otra_tarifa:
        raise ValueError("una reserva de agencia externa no lleva convenio ni upgrade a tarifa Single")


MontoAgencia = Field(default=None, gt=0, le=100_000_000)


class ReservaIn(BaseModel):
    habitacion_id: str = Field(min_length=1, max_length=50)
    inicio: date
    fin: date
    huesped: HuespedIn
    # #298 (DECISIÓN 2026-11-06): se persiste y se valida contra la capacidad
    # al confirmar; opcional porque no todo flujo lo conoce (conversiones).
    personas: int | None = Field(default=None, ge=1, le=30)
    # Entrega 1A.3: recargos de la política (llegada anticipada, salida tardía, etc.).
    hora_llegada: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    hora_salida: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    cama_adicional: bool | None = None
    ninos: int | None = Field(default=None, ge=1, le=30)
    mascotas: bool | None = None
    # #324: canal de origen para calcular ingresos por canal en el panel.
    canal: Literal["recepcion", "landing", "directo", "google", "ota", "telefono", "whatsapp", "otro"] = "recepcion"
    # SPEC-UPG-01: 1 persona, sin single libre, habitación superior cobrada a tarifa Single.
    upgrade_a_single: bool = False
    # SPEC-CONV-01 / SPEC-PROV-01: convenio tarifario vigente y reserva provisoria de empresa/institución.
    convenio_id: str | None = Field(default=None, max_length=50)
    cliente_id: str | None = Field(default=None, max_length=50)
    es_huesped_provisorio: bool = False
    # Agencia externa: total de la estadía que cobró el sitio, IVA incluido.
    monto_agencia_clp: int | None = MontoAgencia

    @field_validator("cama_adicional")
    @classmethod
    def _sin_cama(cls, valor):
        return _sin_cama_adicional(valor)

    @model_validator(mode="after")
    def _monto_agencia(self):
        _exigir_monto_agencia(self.canal, [self.monto_agencia_clp], bool(self.convenio_id or self.upgrade_a_single))
        return self


class ReceptorFacturaIn(BaseModel):
    """Datos del receptor de una factura (fase 1 contable)."""
    model_config = ConfigDict(extra="forbid")
    rut: str = Field(max_length=20)
    razon_social: str = Field(max_length=120)
    giro: str = Field(max_length=120)
    direccion: str = Field(max_length=160)
    comuna: str = Field(max_length=60)
    correo: str | None = Field(default=None, max_length=120)


class PagoIn(BaseModel):
    # Campos desconocidos (p. ej. «numero_tarjeta» o «cvv») se rechazan: PCI.
    model_config = ConfigDict(extra="forbid")
    monto_clp: int = Field(gt=0, le=1_000_000_000)
    clave: str = Field(min_length=1, max_length=100)
    modo: str = Field(pattern="^(manual|pasarela)$")
    # #365: un monto mayor que el saldo exige confirmación explícita.
    confirmar_exceso: bool = False
    # Fase 1 contable (2026-11-19): medio, documento tributario y voucher.
    medio: str | None = Field(default=None, pattern="^(efectivo|debito|credito|transferencia)$")
    documento_tipo: str | None = Field(default=None, pattern="^(boleta|factura|sin_documento)$")
    documento_folio: str | None = Field(default=None, max_length=20)
    receptor: ReceptorFacturaIn | None = None
    tarjeta_marca: str | None = Field(default=None, max_length=30)
    tarjeta_ultimos4: str | None = Field(default=None, max_length=4)
    codigo_autorizacion: str | None = Field(default=None, max_length=20)
    comprobante: str | None = Field(default=None, max_length=60)

    def datos_contables(self) -> dict:
        datos = self.model_dump(exclude={"monto_clp", "clave", "modo", "confirmar_exceso"}, exclude_none=True)
        return datos


class AperturaTurnoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fondo_inicial_clp: int = Field(ge=0, le=100_000_000)
    nota: str | None = Field(default=None, max_length=500)


class RetiroCajaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monto_clp: int = Field(gt=0, le=1_000_000_000)
    comprobante: str = Field(min_length=1, max_length=60)
    banco: str | None = Field(default=None, max_length=120)
    nota: str | None = Field(default=None, max_length=500)


class DepositoCierreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monto_clp: int = Field(ge=0, le=1_000_000_000)
    comprobante: str | None = Field(default=None, max_length=60)
    banco: str | None = Field(default=None, max_length=120)


class CierreTurnoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    arqueo: dict[str, int]
    declarado: dict[str, int] | None = None
    justificacion: str | None = Field(default=None, max_length=1000)
    deposito: DepositoCierreIn | None = None


class ReversoPagoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(min_length=1, max_length=300)


class CierreDiarioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fecha: date
    nota: str | None = Field(default=None, max_length=1000)
    confirmar_alertas: bool = False


class ReaperturaDiaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(min_length=1, max_length=500)


class CierreMensualIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    anio: int = Field(ge=2020, le=2100)
    mes: int = Field(ge=1, le=12)
    nota: str | None = Field(default=None, max_length=1000)
    confirmar_alertas: bool = False


class ReaperturaMesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(min_length=1, max_length=500)


class MovimientoDirectoIn(BaseModel):
    """Cargo, venta de mostrador o egreso operacional SIN habitación ni reserva."""
    model_config = ConfigDict(extra="forbid")
    tipo: Literal["cargo_directo", "egreso_operacional"] = "cargo_directo"
    categoria: Literal["cafeteria", "minibar", "estacionamiento", "servicio", "otro_ingreso", "gasto_operacional"] = "otro_ingreso"
    concepto: str | None = Field(default=None, max_length=200)
    monto_clp: int | None = Field(default=None, gt=0, le=1_000_000_000)
    producto_id: str | None = Field(default=None, pattern=r"^PRD-[A-Za-z0-9]{1,40}$")
    cantidad: int = Field(default=1, ge=1, le=1000)
    estado_cobro: Literal["cobrado", "pendiente"] = "cobrado"
    medio: str | None = Field(default=None, pattern="^(efectivo|debito|credito|transferencia)$")
    documento_tipo: str | None = Field(default=None, pattern="^(boleta|factura|sin_documento)$")
    documento_folio: str | None = Field(default=None, max_length=20)
    receptor: ReceptorFacturaIn | None = None
    tarjeta_marca: str | None = Field(default=None, max_length=30)
    tarjeta_ultimos4: str | None = Field(default=None, max_length=4)
    codigo_autorizacion: str | None = Field(default=None, max_length=20)
    comprobante: str | None = Field(default=None, max_length=60)
    nota: str | None = Field(default=None, max_length=500)

    def datos_pago(self) -> dict:
        return self.model_dump(
            include={"medio", "documento_tipo", "documento_folio", "receptor",
                     "tarjeta_marca", "tarjeta_ultimos4", "codigo_autorizacion", "comprobante"},
            exclude_none=True,
        )


class CobrarMovimientoDirectoIn(BaseModel):
    """Cobro posterior de un movimiento directo asentado como pendiente."""
    model_config = ConfigDict(extra="forbid")
    medio: str = Field(pattern="^(efectivo|debito|credito|transferencia)$")
    documento_tipo: str | None = Field(default=None, pattern="^(boleta|factura|sin_documento)$")
    documento_folio: str | None = Field(default=None, max_length=20)
    receptor: ReceptorFacturaIn | None = None
    tarjeta_marca: str | None = Field(default=None, max_length=30)
    tarjeta_ultimos4: str | None = Field(default=None, max_length=4)
    codigo_autorizacion: str | None = Field(default=None, max_length=20)
    comprobante: str | None = Field(default=None, max_length=60)

    def datos_pago(self) -> dict:
        return self.model_dump(exclude_none=True)


_PATRON_CORREO = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class UsuarioIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    rol: str = Field(pattern=roles.PATRON_ROL)
    clave: str = Field(min_length=6, max_length=200)
    # #352: correo de la cuenta Google con la que este usuario entra (opcional).
    email: str | None = Field(default=None, max_length=320, pattern=_PATRON_CORREO)

    @field_validator("email", mode="before")
    @classmethod
    def _email_minusculas(cls, valor):
        return valor.strip().lower() if isinstance(valor, str) and valor.strip() else None


class EmailUsuarioIn(BaseModel):
    """#352: vincula (o, con null, desvincula) el correo de Google de un usuario."""
    email: str | None = Field(default=None, max_length=320, pattern=_PATRON_CORREO)

    @field_validator("email", mode="before")
    @classmethod
    def _email_minusculas(cls, valor):
        return valor.strip().lower() if isinstance(valor, str) and valor.strip() else None


class ClaveIn(BaseModel):
    clave: str = Field(min_length=6, max_length=200)
    # Obligatoria cuando la sesión cambia su propia clave. Un administrador
    # que cambia la de otro usuario no la envía: es un reemplazo, no una
    # reautenticación.
    clave_actual: str | None = None


class MantenimientoIn(BaseModel):
    abierto: bool
    # #349: rango opcional [desde, hasta); sin fechas bloquea solo el día en curso.
    desde: date | None = None
    hasta: date | None = None

    @model_validator(mode="after")
    def _rango(self):
        if self.desde and self.hasta and self.hasta <= self.desde:
            raise ValueError("hasta debe ser posterior a desde")
        if self.hasta and not self.desde:
            raise ValueError("indica desde cuando das hasta")
        return self


class CargoIn(BaseModel):
    """#357: producto del catálogo + cantidad (precio automático), o concepto
    libre con monto (solo administración del hotel, con motivo en el front)."""
    producto_id: str | None = Field(default=None, max_length=40)
    cantidad: int = Field(default=1, ge=1, le=100)
    concepto: str | None = Field(default=None, min_length=1, max_length=200)
    monto_clp: int | None = Field(default=None, gt=0, le=1_000_000_000)

    @model_validator(mode="after")
    def _producto_o_concepto(self):
        if self.producto_id:
            if self.concepto is not None or self.monto_clp is not None:
                raise ValueError("con producto_id, el concepto y el precio salen del catálogo")
        elif not self.concepto or self.monto_clp is None:
            raise ValueError("indica producto_id, o concepto y monto_clp")
        return self


PATRON_CODIGO_PRODUCTO = r"^[A-Za-z0-9._/-]{1,60}$"


class ProductoIn(BaseModel):
    nombre: str = Field(min_length=2, max_length=120)
    categoria: Literal["minibar", "cafeteria", "servicio", "extra"]
    precio_clp: int = Field(gt=0, le=100_000_000)
    controla_stock: bool = False
    stock: int = Field(default=0, ge=0, le=1_000_000)
    stock_minimo: int = Field(default=0, ge=0, le=1_000_000)
    codigo: str | None = Field(default=None, pattern=PATRON_CODIGO_PRODUCTO)


class ProductoCambioIn(BaseModel):
    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    categoria: Literal["minibar", "cafeteria", "servicio", "extra"] | None = None
    precio_clp: int | None = Field(default=None, gt=0, le=100_000_000)
    activo: bool | None = None
    controla_stock: bool | None = None
    stock_minimo: int | None = Field(default=None, ge=0, le=1_000_000)
    codigo: str | None = Field(default=None, pattern=PATRON_CODIGO_PRODUCTO)


class AjusteStockIn(BaseModel):
    delta: int = Field(ge=-100_000, le=100_000)
    motivo: str = Field(min_length=3, max_length=200)
    bodega_codigo: Literal["bodega_principal", "minibar", "cafeteria"] | None = None

    @model_validator(mode="after")
    def _no_cero(self):
        if self.delta == 0:
            raise ValueError("el ajuste no puede ser 0")
        return self


class TransferenciaStockIn(BaseModel):
    origen: Literal["bodega_principal", "minibar", "cafeteria"]
    destino: Literal["bodega_principal", "minibar", "cafeteria"]
    cantidad: int = Field(gt=0, le=100_000)
    motivo: str = Field(default="reposición interna", min_length=3, max_length=200)

    @model_validator(mode="after")
    def _bodegas_distintas(self):
        if self.origen == self.destino:
            raise ValueError("la bodega de origen y destino deben ser distintas")
        return self


class TransferenciaStockCoreIn(TransferenciaStockIn):
    producto_id: str = Field(min_length=3, max_length=60)


class CancelacionIn(BaseModel):
    """Cancelación de una reserva; perdonar la penalidad exige motivo (decisión 2026-12-21)."""
    perdonar_penalidad: bool = False
    motivo: str | None = Field(default=None, max_length=150)

    @model_validator(mode="after")
    def _motivo_al_perdonar(self):
        self.motivo = " ".join((self.motivo or "").split()) or None
        if self.perdonar_penalidad and len(self.motivo or "") < 3:
            raise ValueError("indica el motivo para no cobrar la penalidad")
        return self


class ReversoCargoIn(BaseModel):
    motivo: str = Field(min_length=3, max_length=150)


class DevolucionSaldoIn(BaseModel):
    """Q-HOT-03/04 (#91): devolución formal de saldo a favor (solo administración)."""
    monto_clp: int = Field(gt=0, le=1_000_000_000)
    medio: Literal["efectivo", "transferencia"] = "transferencia"
    motivo: str = Field(min_length=10, max_length=300)


class SolicitudPublicaIn(BaseModel):
    # Lista blanca: un campo no declarado es 422, no se ignora en silencio.
    model_config = ConfigDict(extra="forbid")

    # #346: la solicitud es por tipo. `habitacion_id` solo se acepta por
    # compatibilidad con el front ya desplegado y se traduce a su tipo; la
    # unidad nunca se guarda ni se devuelve al visitante.
    tipo: str | None = Field(default=None, min_length=1, max_length=50)
    habitacion_id: str | None = Field(default=None, min_length=1, max_length=50)
    inicio: date
    fin: date
    # #453: antes `personas` estaba declarado dos veces (Literal[1, 2] y luego int); valía solo la segunda.
    personas: int = Field(gt=0, le=canal_publico.MAX_PERSONAS)
    huesped_nombre: str = Field(min_length=1, max_length=120)
    huesped_contacto: str = Field(min_length=1, max_length=canal_publico.MAX_CONTACTO)
    referencia: str | None = Field(default=None, min_length=20, max_length=128)

    @model_validator(mode="after")
    def _tipo_o_unidad(self):
        if (self.tipo is None) == (self.habitacion_id is None):
            raise ValueError("indica tipo (o, por compatibilidad, habitacion_id), no ambos")
        return self


class RechazoSolicitudIn(BaseModel):
    motivo: str = Field(min_length=1, max_length=300)


class LeadPublicoIn(BaseModel):
    # Lista blanca: un campo no declarado es 422, no se ignora en silencio.
    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(min_length=1, max_length=leads_mod.MAX_NOMBRE)
    correo: str = Field(min_length=1, max_length=leads_mod.MAX_CORREO)
    telefono: str = Field(min_length=1, max_length=leads_mod.MAX_TELEFONO)
    huespedes: int | None = Field(default=None, ge=1, le=leads_mod.MAX_PERSONAS)
    check_in: date | None = None
    check_out: date | None = None
    mensaje: str | None = Field(default=None, max_length=leads_mod.MAX_MENSAJE)


class LeadEdicionIn(LeadPublicoIn):
    nota: str | None = Field(default=None, max_length=500)


class SolicitudEdicionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    huesped_nombre: str = Field(min_length=1, max_length=120)
    huesped_contacto: str = Field(min_length=1, max_length=canal_publico.MAX_CONTACTO)
    personas: int = Field(gt=0, le=canal_publico.MAX_PERSONAS)


class HuespedEdicionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(min_length=1, max_length=120)
    documento: str | None = Field(default=None, max_length=50)
    documento_tipo: Literal["rut", "pasaporte"] | None = None


class ClienteEdicionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rut: str = Field(min_length=1, max_length=20)
    nombre: str = Field(min_length=1, max_length=200)
    tipo: Literal["persona", "empresa"]
    giro: str | None = Field(default=None, max_length=200)
    direccion: str | None = Field(default=None, max_length=200)
    comuna: str | None = Field(default=None, max_length=100)
    correo: str | None = Field(default=None, max_length=320)
    telefono: str | None = Field(default=None, max_length=30)
    activo: bool = True


class ClienteAltaIn(ClienteEdicionIn):
    tipo: Literal["persona", "empresa"] = "empresa"


class LeadVinculoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cliente_id: str | None = Field(default=None, max_length=40)
    solicitud_id: str | None = Field(default=None, max_length=40)


class GestionLeadIn(BaseModel):
    estado: str = Field(min_length=1, max_length=20)
    nota: str | None = Field(default=None, max_length=500)


class ConsultaAgenteIn(BaseModel):
    canal_origen: str = Field(min_length=1, max_length=20)
    texto: str = Field(min_length=1, max_length=agente.MAX_TEXTO_CONSULTA)


class AprobacionBorradorIn(BaseModel):
    texto_editado: str | None = Field(default=None, max_length=4000)


class DescarteBorradorIn(BaseModel):
    motivo: str = Field(min_length=1, max_length=300)


class PoliticaAgenteIn(BaseModel):
    nivel: str | None = Field(default=None, pattern=r"^N[012]$")
    horario: str | None = Field(default=None, max_length=100)
    max_noches: int | None = Field(default=None, ge=1, le=30)
    max_personas: int | None = Field(default=None, ge=1, le=30)
    tope_mensual_clp: int | None = Field(default=None, ge=0)
    evaluacion_ref: str | None = Field(default=None, max_length=200)


class DocumentoHuespedIn(BaseModel):
    """D-ENT-01 (DECISIÓN 2026-11-06, #296 opción b): documento exigido antes
    de `en_estadia`. Las solicitudes públicas convierten sin documento, así
    que la entrada lo captura cuando la reserva aún no lo trae. El campo es
    opcional en el esquema (un cuerpo vacío es legal y lo resuelve el
    dominio con 409); la obligatoriedad la fija `cobro.entrada`."""
    documento: str | None = Field(default=None, min_length=1, max_length=50)
    documento_tipo: Literal["rut", "pasaporte"] | None = None
    # #360: recepción confirma la unidad al llegar; si difiere, se reasigna en
    # la misma transacción de la entrada.
    habitacion_id: str | None = Field(default=None, min_length=1, max_length=50)
    # SPEC-06: cuántas personas ingresan. El tope real es la capacidad de la habitación (409 en la entrada).
    personas: int | None = Field(default=None, ge=1, le=30)
    # Llegada antes de la hora (2026-12-21): sin este campo se rechaza como siempre (409). Perdonar exige motivo.
    llegada_anticipada: Literal["cobrar", "perdonar"] | None = None
    motivo: str | None = Field(default=None, max_length=150)

    @model_validator(mode="after")
    def _documento_valido(self):
        self.motivo = " ".join((self.motivo or "").split()) or None
        if self.llegada_anticipada == "perdonar" and len(self.motivo or "") < 3:
            raise ValueError("indica el motivo para no cobrar la llegada anticipada")
        if self.documento_tipo is not None:
            try:
                self.documento = documento_mod.normalizar(self.documento_tipo, self.documento or "")
            except documento_mod.DocumentoInvalido as error:
                raise ValueError(str(error)) from error
        return self


class VerificacionAseoIn(BaseModel):
    """#363: verificar la limpieza; al rechazar la observación es obligatoria."""
    aprobada: bool
    observacion: str | None = Field(default=None, max_length=500)


class ObservacionIn(BaseModel):
    texto: str = Field(min_length=2, max_length=500)


class ReasignacionIn(BaseModel):
    """#361: mover la reserva a otra habitación (conserva la tarifa pactada)."""
    habitacion_id: str = Field(min_length=1, max_length=50)
    motivo: str = Field(min_length=3, max_length=200)


# --- Entrega 1A: tipos de habitación y alta por lote -----------------------


PrecioEn = Literal["con_iva", "neto"]


class TipoHabitacionIn(BaseModel):
    tipo_id: str = Field(pattern=PATRON_ID_TIPO)
    nombre: str = Field(min_length=1, max_length=80)
    capacidad_base: int = Field(gt=0, le=30)
    precio_base_clp: int | None = Field(default=None, gt=0, le=100_000_000)
    # Cómo se ingresó el monto: con IVA (se guarda tal cual) o neto (se
    # convierte a con IVA con la tasa vigente; servicio/iva.py).
    precio_en: PrecioEn = "con_iva"
    orden: int = Field(default=100, ge=0, le=10_000)

    @field_validator("nombre")
    @classmethod
    def _nombre_sin_bordes(cls, valor: str) -> str:
        valor = valor.strip()
        if not valor:
            raise ValueError("el nombre no puede quedar vacío")
        return valor


class TipoHabitacionEdicionIn(BaseModel):
    """Campos omitidos no cambian; `precio_base_clp: null` quita el precio base."""

    nombre: str | None = Field(default=None, min_length=1, max_length=80)
    capacidad_base: int | None = Field(default=None, gt=0, le=30)
    precio_base_clp: int | None = Field(default=None, gt=0, le=100_000_000)
    precio_en: PrecioEn = "con_iva"
    orden: int | None = Field(default=None, ge=0, le=10_000)
    activo: bool | None = None

    @field_validator("nombre")
    @classmethod
    def _nombre_sin_bordes(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        valor = valor.strip()
        if not valor:
            raise ValueError("el nombre no puede quedar vacío")
        return valor


class LoteHabitacionesIn(BaseModel):
    tipo_id: str = Field(pattern=PATRON_ID_TIPO)
    cantidad: int = Field(ge=1, le=MAX_LOTE)
    prefijo: str = Field(default="HAB-", pattern=PATRON_PREFIJO)
    desde_numero: int = Field(ge=0, le=99_999)
    digitos: int = Field(default=2, ge=1, le=5)
    capacidad: int | None = Field(default=None, gt=0, le=30)


class PrecioPropioIn(BaseModel):
    """Precio propio de una habitación (gana al base del tipo); null lo quita."""

    precio_clp: int | None = Field(gt=0, le=100_000_000)
    precio_en: PrecioEn = "con_iva"


class ExcepcionPrecioIn(BaseModel):
    """Excepción por fecha [fecha_desde, fecha_hasta) de un tipo o de una
    habitación. `precio_clp: null` = sin venta esas noches."""

    tipo_id: str | None = Field(default=None, min_length=1, max_length=50)
    habitacion_id: str | None = Field(default=None, min_length=1, max_length=50)
    fecha_desde: date
    fecha_hasta: date
    precio_clp: int | None = Field(gt=0, le=100_000_000)
    precio_en: PrecioEn = "con_iva"
    motivo: str | None = Field(default=None, max_length=120)


class TasaIvaIn(BaseModel):
    iva_porcentaje: Decimal = Field(ge=0, le=100, max_digits=6, decimal_places=3)


class PoliticasHotelIn(BaseModel):
    """Cuerpo completo de las políticas (el servidor valida y normaliza)."""

    model_config = ConfigDict(extra="forbid")
    cuerpo: dict


class SimulacionPoliticaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inicio: date
    fin: date
    habitacion_id: str | None = Field(default=None, max_length=50)
    precio_noche_clp: int | None = Field(default=None, gt=0, le=100_000_000)
    hora_llegada: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    hora_salida: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    cama_adicional: bool | None = None
    ninos: int | None = Field(default=None, ge=1, le=30)
    mascotas: bool | None = None

    @field_validator("cama_adicional")
    @classmethod
    def _sin_cama(cls, valor):
        return _sin_cama_adicional(valor)

    def extras(self) -> dict:
        return {
            clave: valor
            for clave, valor in {
                "hora_llegada": self.hora_llegada,
                "hora_salida": self.hora_salida,
                "cama_adicional": self.cama_adicional,
                "ninos": self.ninos,
                "mascotas": self.mascotas,
            }.items()
            if valor not in (None, False)
        }


# --- Carga amigable de productos (2026-11-19) ---

class LineaLeidaIn(BaseModel):
    """Fila de planilla o lectura del lector ya normalizada por el front."""
    model_config = ConfigDict(extra="forbid")
    codigo: str | None = Field(default=None, pattern=PATRON_CODIGO_PRODUCTO)
    nombre: str = Field(min_length=1, max_length=120)
    cantidad: float = Field(default=1, ge=0, le=100_000)
    unidad: str | None = Field(default=None, max_length=20)
    costo_unitario_clp: int | None = Field(default=None, ge=0, le=100_000_000)


class VistaPreviaImportacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origen: Literal["factura_xml", "planilla", "lector", "foto"]
    xml: str | None = Field(default=None, max_length=1_500_000)
    lineas: list[LineaLeidaIn] | None = Field(default=None, max_length=300)


class LineaImportacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accion: Literal["sumar", "crear", "omitir"]
    producto_id: str | None = Field(default=None, pattern=r"^PRD-[A-Za-z0-9]{1,40}$")
    nombre: str = Field(min_length=2, max_length=120)
    categoria: Literal["minibar", "cafeteria", "servicio", "extra"] = "minibar"
    codigo: str | None = Field(default=None, pattern=PATRON_CODIGO_PRODUCTO)
    cantidad: int = Field(default=0, ge=0, le=100_000)
    costo_unitario_clp: int | None = Field(default=None, ge=0, le=100_000_000)
    precio_clp: int | None = Field(default=None, gt=0, le=100_000_000)
    controla_stock: bool = True


class ImportacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origen: Literal["factura_xml", "planilla", "lector"]
    xml: str | None = Field(default=None, max_length=1_500_000)
    lineas: list[LineaImportacionIn] = Field(min_length=1, max_length=300)


# --- Facturas de proveedores: bandeja de documentos (2026-11-19) ---

class DocumentoXmlIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    xml: str = Field(min_length=1, max_length=1_500_000)


class LineaDocumentoIn(BaseModel):
    """Línea escrita o corregida a mano en un documento (sin IA o con errores)."""
    model_config = ConfigDict(extra="forbid")
    codigo: str | None = Field(default=None, max_length=60)
    nombre: str = Field(min_length=1, max_length=120)
    cantidad: float | None = Field(default=None, ge=0, le=100_000)
    unidad: str | None = Field(default=None, max_length=20)
    costo_unitario_clp: int | None = Field(default=None, ge=0, le=100_000_000)
    monto_neto_clp: int | None = Field(default=None, ge=-1_000_000_000, le=1_000_000_000)
    descuento_clp: int | None = Field(default=None, ge=0, le=1_000_000_000)
    nota: str | None = Field(default=None, max_length=120)


class DocumentoCambioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clase: Literal["factura", "nota_credito", "pedido", "desconocido"] | None = None
    emisor_rut: str | None = Field(default=None, max_length=15)
    emisor_razon_social: str | None = Field(default=None, max_length=150)
    folio: str | None = Field(default=None, pattern=r"^\d{1,12}$")
    fecha_emision: date | None = None
    monto_neto_clp: int | None = Field(default=None, ge=0, le=10_000_000_000)
    monto_exento_clp: int | None = Field(default=None, ge=0, le=10_000_000_000)
    iva_clp: int | None = Field(default=None, ge=0, le=10_000_000_000)
    monto_total_clp: int | None = Field(default=None, ge=0, le=10_000_000_000)
    lineas: list[LineaDocumentoIn] | None = Field(default=None, max_length=300)


class LineaConfirmacionDocumentoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accion: Literal["sumar", "crear", "omitir"]
    producto_id: str | None = Field(default=None, pattern=r"^PRD-[A-Za-z0-9]{1,40}$")
    nombre: str = Field(min_length=2, max_length=120)
    nombre_proveedor: str | None = Field(default=None, max_length=120)
    codigo_proveedor: str | None = Field(default=None, max_length=60)
    categoria: Literal["minibar", "cafeteria", "servicio", "extra"] = "minibar"
    codigo: str | None = Field(default=None, pattern=PATRON_CODIGO_PRODUCTO)
    cantidad: float = Field(default=0, ge=0, le=100_000)
    unidades_por_paquete: int = Field(default=1, ge=1, le=10_000)
    costo_unitario_clp: int | None = Field(default=None, ge=0, le=100_000_000)
    precio_clp: int | None = Field(default=None, gt=0, le=100_000_000)
    controla_stock: bool = True
    recordar: bool = True


class ConfirmacionDocumentoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lineas: list[LineaConfirmacionDocumentoIn] = Field(min_length=1, max_length=300)
    pedido_id: str | None = Field(default=None, pattern=r"^DOC-[a-f0-9]{12}$")


class LineaNotaCreditoStockIn(BaseModel):
    """Línea con devolución física de stock para aplicar una nota de crédito (#402)."""
    model_config = ConfigDict(extra="forbid")
    producto_id: str = Field(pattern=r"^PRD-[A-Za-z0-9]{1,40}$")
    cantidad: float = Field(gt=0, le=100_000)
    unidades_por_paquete: int = Field(default=1, ge=1, le=10_000)
    bodega_codigo: str | None = Field(default=None, max_length=40)


class AplicarNotaCreditoIn(BaseModel):
    """Vincula una nota de crédito de proveedor (DTE 61) a su factura cargada (#402 / PUR-004)."""
    model_config = ConfigDict(extra="forbid")
    factura_id: str = Field(pattern=r"^DOC-[a-f0-9]{12}$")
    lineas_stock: list[LineaNotaCreditoStockIn] = Field(default_factory=list, max_length=300)
    monto_rebaja_clp: int | None = Field(default=None, ge=0, le=10_000_000_000)
    motivo: str | None = Field(default=None, max_length=200)


class PagoCxpIn(BaseModel):
    """Abono o pago a proveedor sobre una cuenta por pagar (#402 / PUR-004)."""
    model_config = ConfigDict(extra="forbid")
    monto_clp: int = Field(gt=0, le=10_000_000_000)
    medio: Literal["transferencia", "efectivo", "cheque", "tarjeta"] = "transferencia"
    comprobante: str | None = Field(default=None, max_length=60)
    motivo: str | None = Field(default=None, max_length=200)


class EquivalenciaCambioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    producto_id: str | None = Field(default=None, pattern=r"^PRD-[A-Za-z0-9]{1,40}$")
    unidades_por_paquete: int | None = Field(default=None, ge=1, le=10_000)
    nota: str | None = Field(default=None, max_length=120)


class OcupacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adultos: int = Field(ge=1, le=30)
    ninos: int = Field(default=0, ge=0, le=30)


class ReservaHuespedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    huesped_id: str | None = Field(default=None, max_length=40)
    rol: Literal["titular", "acompanante"] = "acompanante"
    es_nino: bool = False
    nombre: str | None = Field(default=None, min_length=1, max_length=200)
    documento_tipo: Literal["rut", "pasaporte"] | None = None
    documento: str | None = Field(default=None, max_length=50)
    nacionalidad: str | None = Field(default=None, max_length=80)
    fecha_nacimiento: date | None = None
    telefono: str | None = Field(default=None, max_length=40)
    correo: str | None = Field(default=None, max_length=120)
    notas: str | None = Field(default=None, max_length=400)


class ReservaHuespedEdicionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    es_nino: bool | None = None
    nombre: str | None = Field(default=None, min_length=1, max_length=200)
    documento_tipo: Literal["rut", "pasaporte"] | None = None
    documento: str | None = Field(default=None, max_length=50)
    nacionalidad: str | None = Field(default=None, max_length=80)
    fecha_nacimiento: date | None = None
    telefono: str | None = Field(default=None, max_length=40)
    correo: str | None = Field(default=None, max_length=120)
    notas: str | None = Field(default=None, max_length=400)


class ComisionMedioItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    medio: Literal["efectivo", "debito", "credito", "transferencia"]
    proveedor: str = Field(default="general", min_length=1, max_length=60)
    porcentaje_comision: float = Field(default=0.0, ge=0.0, le=30.0)
    iva_comision: bool = True
    dias_habiles_abono: int = Field(default=0, ge=0, le=30)
    cuenta_deposito: str | None = Field(default=None, max_length=80)
    mapeo_columnas: dict[str, str] = Field(default_factory=dict)


class ComisionesMediosIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    medios: list[ComisionMedioItemIn] = Field(min_length=1, max_length=4)


class CartolaVistaPreviaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contenido_csv: str = Field(min_length=1, max_length=2_000_000)
    mapeo_columnas: dict[str, str] | None = None


class CartolaImportarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    banco: str = Field(min_length=1, max_length=80)
    cuenta: str = Field(min_length=1, max_length=60)
    periodo: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    contenido_csv: str = Field(min_length=1, max_length=2_000_000)
    mapeo_columnas: dict[str, str] | None = None


class EmparejarBancarioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cartola_movimiento_id: str = Field(min_length=1, max_length=50)
    caja_movimiento_id: str = Field(min_length=1, max_length=50)
    monto_asignado_clp: int = Field(gt=0, le=10_000_000_000)
    comision_clp: int = Field(default=0, ge=0, le=1_000_000_000)
    justificacion: str = Field(min_length=1, max_length=400)


class GrupoHabitacionIn(BaseModel):
    """Habitación individual dentro de una reserva de grupo (PR B / RES-007)."""
    model_config = ConfigDict(extra="forbid")
    habitacion_id: str = Field(min_length=1, max_length=50)
    inicio: date
    fin: date
    adultos: int = Field(default=1, ge=1, le=30)
    ninos: int = Field(default=0, ge=0, le=30)
    titular_aloja: bool = True
    hora_llegada: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    hora_salida: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    cama_adicional: bool | None = None
    mascotas: bool | None = None
    monto_agencia_clp: int | None = MontoAgencia
    huespedes: list[ReservaHuespedIn] | None = Field(default=None, max_length=30)

    @field_validator("cama_adicional")
    @classmethod
    def _sin_cama(cls, valor):
        return _sin_cama_adicional(valor)

    @model_validator(mode="after")
    def _fechas_validas(self):
        if self.fin <= self.inicio:
            raise ValueError("la fecha de Salida debe ser posterior a la Llegada")
        return self


class GrupoIn(BaseModel):
    """Cabecera y habitaciones de un grupo bajo un titular (PR B / RES-007)."""
    model_config = ConfigDict(extra="forbid")
    titular: HuespedIn
    habitaciones: list[GrupoHabitacionIn] = Field(min_length=1, max_length=20)
    canal: Literal["recepcion", "landing", "directo", "google", "ota", "telefono", "whatsapp", "otro"] = "recepcion"
    notas: str | None = Field(default=None, max_length=500)
    convenio_id: str | None = Field(default=None, max_length=50)
    cliente_id: str | None = Field(default=None, max_length=50)
    es_huesped_provisorio: bool = False

    @model_validator(mode="after")
    def _monto_agencia(self):
        _exigir_monto_agencia(self.canal, [h.monto_agencia_clp for h in self.habitaciones], bool(self.convenio_id))
        return self


class GrupoReservaIn(BaseModel):
    """Alta de una habitación nueva o vínculo de una reserva existente en un grupo."""
    model_config = ConfigDict(extra="forbid")
    reserva_id: str | None = Field(default=None, max_length=50)
    habitacion_id: str | None = Field(default=None, min_length=1, max_length=50)
    inicio: date | None = None
    fin: date | None = None
    adultos: int = Field(default=1, ge=1, le=30)
    ninos: int = Field(default=0, ge=0, le=30)
    titular_aloja: bool | None = None
    hora_llegada: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    hora_salida: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    cama_adicional: bool | None = None
    mascotas: bool | None = None
    monto_agencia_clp: int | None = MontoAgencia
    huespedes: list[ReservaHuespedIn] | None = Field(default=None, max_length=30)

    @field_validator("cama_adicional")
    @classmethod
    def _sin_cama(cls, valor):
        return _sin_cama_adicional(valor)

    @model_validator(mode="after")
    def _modo_valido(self):
        if self.reserva_id:
            if self.habitacion_id or self.inicio or self.fin:
                raise ValueError("indica reserva_id para vincular, o habitacion_id con fechas para crear")
            return self
        if not self.habitacion_id or not self.inicio or not self.fin:
            raise ValueError("indica habitacion_id, inicio y fin (o reserva_id para vincular una existente)")
        if self.fin <= self.inicio:
            raise ValueError("la fecha de Salida debe ser posterior a la Llegada")
        if self.titular_aloja is None:
            self.titular_aloja = False
        return self


class GrupoEntradaIn(BaseModel):
    """Llegada en lote de habitaciones del grupo (PR B / RES-007)."""
    model_config = ConfigDict(extra="forbid")
    documento: str | None = Field(default=None, max_length=50)
    documento_tipo: Literal["rut", "pasaporte"] | None = None
    reserva_ids: list[str] | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _doc_valido(self):
        if self.documento_tipo is not None:
            try:
                self.documento = documento_mod.normalizar(self.documento_tipo, self.documento or "")
            except documento_mod.DocumentoInvalido as error:
                raise ValueError(str(error)) from error
        return self


class ClienteCreditoIn(BaseModel):
    """Contable 2.2 (#392): política de crédito por cliente/empresa (PCI: sin PAN ni CVV)."""
    model_config = ConfigDict(extra="forbid")
    politica_credito: Literal["pago_al_registrarse", "credito_autorizado", "garantia_salida"]
    cupo_credito_clp: int = Field(default=0, ge=0, le=10_000_000_000)
    plazo_dias: int = Field(default=0, ge=0, le=365)
    garantia_tarjeta_marca: str | None = Field(default=None, max_length=30)
    garantia_tarjeta_ultimos4: str | None = Field(default=None, max_length=4)


class SalidaCreditoIn(BaseModel):
    """Contable 2.2 (#392 / REC-003): Salida física dejando cuenta por cobrar trazable."""
    model_config = ConfigDict(extra="forbid")
    cliente_id: str = Field(min_length=1, max_length=50)
    confirmar_exceso_cupo: bool = False
    nota: str | None = Field(default=None, max_length=300)


class AbonoCxcIn(BaseModel):
    """Contable 2.2 (#392): abono append-only a una cuenta por cobrar."""
    model_config = ConfigDict(extra="forbid")
    monto_clp: int = Field(gt=0, le=10_000_000_000)
    medio: Literal["efectivo", "debito", "credito", "transferencia"]
    comprobante: str | None = Field(default=None, max_length=60)
    nota: str | None = Field(default=None, max_length=300)
