"""Initial schema and seeding of Tesouro IPCA+ 2040

Revision ID: 001_initial_schema
Revises: 
Create Date: 2026-07-14 20:31:00.000000

"""
from datetime import date
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '001_initial_schema'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Tabela titulos_monitorados
    titulos_table = op.create_table(
        'titulos_monitorados',
        sa.Column('titulo', sa.Text(), nullable=False),
        sa.Column('data_vencimento', sa.Date(), nullable=False),
        sa.Column('ativo', sa.Boolean(), server_default='true', nullable=False),
        sa.PrimaryKeyConstraint('titulo')
    )

    # 2. Tabela precos_diarios
    op.create_table(
        'precos_diarios',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('titulo', sa.Text(), nullable=False),
        sa.Column('data_base', sa.Date(), nullable=False),
        sa.Column('taxa_compra', sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column('taxa_venda', sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column('pu_compra', sa.Numeric(precision=14, scale=6), nullable=True),
        sa.Column('pu_venda', sa.Numeric(precision=14, scale=6), nullable=True),
        sa.Column('fonte', sa.Text(), server_default='csv_oficial_d0', nullable=False),
        sa.ForeignKeyConstraint(['titulo'], ['titulos_monitorados.titulo'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('titulo', 'data_base', 'fonte', name='uq_precos_diarios_titulo_data_fonte')
    )

    # 3. Tabela precos_intradia
    op.create_table(
        'precos_intradia',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('titulo', sa.Text(), nullable=False),
        sa.Column('coletado_em', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('taxa_venda', sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column('pu_venda', sa.Numeric(precision=14, scale=6), nullable=True),
        sa.Column('mudou_desde_ultima_leitura', sa.Boolean(), server_default='true', nullable=False),
        sa.ForeignKeyConstraint(['titulo'], ['titulos_monitorados.titulo'], ),
        sa.PrimaryKeyConstraint('id')
    )

    # 4. Tabela lotes
    op.create_table(
        'lotes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('titulo', sa.Text(), nullable=False),
        sa.Column('data_compra', sa.Date(), nullable=False),
        sa.Column('quantidade', sa.Numeric(precision=14, scale=6), nullable=False),
        sa.Column('pu_compra', sa.Numeric(precision=14, scale=6), nullable=False),
        sa.Column('taxa_contratada', sa.Numeric(precision=8, scale=4), nullable=False),
        sa.Column('valor_investido', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('data_venda', sa.Date(), nullable=True),
        sa.Column('pu_venda', sa.Numeric(precision=14, scale=6), nullable=True),
        sa.Column('status', sa.Text(), server_default='aberto', nullable=False),
        sa.Column('protocolo_origem', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['titulo'], ['titulos_monitorados.titulo'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('titulo', 'data_compra', 'quantidade', 'pu_compra', name='uq_lotes_identificacao')
    )

    # 5. Tabela eventos_fiscais
    op.create_table(
        'eventos_fiscais',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('lote_id', sa.Integer(), nullable=False),
        sa.Column('tipo', sa.Text(), nullable=False),
        sa.Column('valor', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('data_evento', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['lote_id'], ['lotes.id'], ),
        sa.PrimaryKeyConstraint('id')
    )

    # 6. Tabela estado_ciclo
    estado_ciclo_table = op.create_table(
        'estado_ciclo',
        sa.Column('titulo', sa.Text(), nullable=False),
        sa.Column('modo', sa.Text(), server_default='acumulando', nullable=False),
        sa.Column('desde', sa.Date(), server_default=sa.text('CURRENT_DATE'), nullable=False),
        sa.ForeignKeyConstraint(['titulo'], ['titulos_monitorados.titulo'], ),
        sa.PrimaryKeyConstraint('titulo')
    )

    # 7. Tabela alertas_enviados
    op.create_table(
        'alertas_enviados',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('titulo', sa.Text(), nullable=False),
        sa.Column('data_envio', sa.Date(), nullable=False),
        sa.Column('tipo_alerta', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['titulo'], ['titulos_monitorados.titulo'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('titulo', 'data_envio', 'tipo_alerta', name='uq_alertas_titulo_data_tipo')
    )

    # SEEDING: Tesouro IPCA+ 2040
    op.bulk_insert(
        titulos_table,
        [
            {
                'titulo': 'Tesouro IPCA+ 2040',
                'data_vencimento': date(2040, 8, 15),
                'ativo': True
            }
        ]
    )

    op.bulk_insert(
        estado_ciclo_table,
        [
            {
                'titulo': 'Tesouro IPCA+ 2040',
                'modo': 'acumulando',
                'desde': date.today()
            }
        ]
    )


def downgrade() -> None:
    op.drop_table('alertas_enviados')
    op.drop_table('estado_ciclo')
    op.drop_table('eventos_fiscais')
    op.drop_table('lotes')
    op.drop_table('precos_intradia')
    op.drop_table('precos_diarios')
    op.drop_table('titulos_monitorados')
