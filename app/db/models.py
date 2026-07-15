from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class TituloMonitorado(Base):
    __tablename__ = "titulos_monitorados"

    titulo: Mapped[str] = mapped_column(Text, primary_key=True)
    data_vencimento: Mapped[date] = mapped_column(Date, nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    # Relationships
    precos_diarios: Mapped[list["PrecoDiario"]] = relationship(back_populates="titulo_rel")
    precos_intradia: Mapped[list["PrecoIntradia"]] = relationship(back_populates="titulo_rel")
    lotes: Mapped[list["Lote"]] = relationship(back_populates="titulo_rel")
    estado_ciclo: Mapped[Optional["EstadoCiclo"]] = relationship(back_populates="titulo_rel", uselist=False)
    alertas: Mapped[list["AlertaEnviado"]] = relationship(back_populates="titulo_rel")


class PrecoDiario(Base):
    __tablename__ = "precos_diarios"
    __table_args__ = (
        UniqueConstraint("titulo", "data_base", "fonte", name="uq_precos_diarios_titulo_data_fonte"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    titulo: Mapped[str] = mapped_column(Text, ForeignKey("titulos_monitorados.titulo"), nullable=False)
    data_base: Mapped[date] = mapped_column(Date, nullable=False)
    taxa_compra: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 4), nullable=True)
    taxa_venda: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 4), nullable=True)
    pu_compra: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 6), nullable=True)
    pu_venda: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 6), nullable=True)
    fonte: Mapped[str] = mapped_column(Text, nullable=False, default="csv_oficial_d0", server_default="'csv_oficial_d0'")

    titulo_rel: Mapped["TituloMonitorado"] = relationship(back_populates="precos_diarios")


class PrecoIntradia(Base):
    __tablename__ = "precos_intradia"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    titulo: Mapped[str] = mapped_column(Text, ForeignKey("titulos_monitorados.titulo"), nullable=False)
    coletado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=func.now(), server_default=func.now()
    )
    taxa_venda: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 4), nullable=True)
    pu_venda: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 6), nullable=True)
    mudou_desde_ultima_leitura: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    titulo_rel: Mapped["TituloMonitorado"] = relationship(back_populates="precos_intradia")


class Lote(Base):
    __tablename__ = "lotes"
    __table_args__ = (
        UniqueConstraint("titulo", "data_compra", "quantidade", "pu_compra", name="uq_lotes_identificacao"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    titulo: Mapped[str] = mapped_column(Text, ForeignKey("titulos_monitorados.titulo"), nullable=False)
    data_compra: Mapped[date] = mapped_column(Date, nullable=False)
    quantidade: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False)
    pu_compra: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False)
    taxa_contratada: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    valor_investido: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    data_venda: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    pu_venda: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 6), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="aberto", server_default="'aberto'")
    protocolo_origem: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    titulo_rel: Mapped["TituloMonitorado"] = relationship(back_populates="lotes")
    eventos_fiscais: Mapped[list["EventoFiscal"]] = relationship(back_populates="lote_rel", cascade="all, delete-orphan")


class EventoFiscal(Base):
    __tablename__ = "eventos_fiscais"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lote_id: Mapped[int] = mapped_column(Integer, ForeignKey("lotes.id"), nullable=False)
    tipo: Mapped[str] = mapped_column(Text, nullable=False)  # 'IR' | 'IOF' | 'taxa_B3' | 'taxa_custodia'
    valor: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    data_evento: Mapped[date] = mapped_column(Date, nullable=False)

    lote_rel: Mapped["Lote"] = relationship(back_populates="eventos_fiscais")


class EstadoCiclo(Base):
    __tablename__ = "estado_ciclo"

    titulo: Mapped[str] = mapped_column(Text, ForeignKey("titulos_monitorados.titulo"), primary_key=True)
    modo: Mapped[str] = mapped_column(Text, nullable=False, default="acumulando", server_default="'acumulando'")
    desde: Mapped[date] = mapped_column(Date, nullable=False, default=date.today, server_default=func.current_date())

    titulo_rel: Mapped["TituloMonitorado"] = relationship(back_populates="estado_ciclo")


class AlertaEnviado(Base):
    __tablename__ = "alertas_enviados"
    __table_args__ = (
        UniqueConstraint("titulo", "data_envio", "tipo_alerta", name="uq_alertas_titulo_data_tipo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    titulo: Mapped[str] = mapped_column(Text, ForeignKey("titulos_monitorados.titulo"), nullable=False)
    data_envio: Mapped[date] = mapped_column(Date, nullable=False)
    tipo_alerta: Mapped[str] = mapped_column(Text, nullable=False)

    titulo_rel: Mapped["TituloMonitorado"] = relationship(back_populates="alertas")
