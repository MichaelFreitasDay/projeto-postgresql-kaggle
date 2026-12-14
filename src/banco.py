"""
banco.py
Conexão com o PostgreSQL e funções utilitárias para executar comandos,
inserir em lote e consultar dados.
"""

import logging
from contextlib import contextmanager

import pandas as pd
import psycopg2
from psycopg2 import sql
from psycopg2.extras import execute_values

from config import BATCH_SIZE, DB_CONFIG

logger = logging.getLogger(__name__)


class ErroBanco(Exception):
    """Erro de conexão ou de execução no PostgreSQL."""


@contextmanager
def conectar():
    """
    Abre uma conexão e controla a transação:
    - commit se o bloco terminar sem erro;
    - rollback se ocorrer qualquer exceção (o banco volta ao estado anterior).
    """
    try:
        conexao = psycopg2.connect(**DB_CONFIG)
    except psycopg2.OperationalError as erro:
        raise ErroBanco(
            f"Não foi possível conectar ao PostgreSQL em "
            f"{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['dbname']}. "
            f"Confira o arquivo .env e se o banco foi criado com 0_criar_banco.sql. "
            f"Detalhe: {erro}"
        ) from erro

    try:
        yield conexao
        conexao.commit()
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def executar(conexao, comando, parametros=None):
    """Executa um comando SQL (DDL ou DML) na conexão informada."""
    with conexao.cursor() as cursor:
        cursor.execute(comando, parametros)


def truncar_tabelas(conexao, tabelas):
    """Esvazia as tabelas e reinicia os contadores (reexecução idempotente)."""
    comando = sql.SQL("TRUNCATE TABLE {} RESTART IDENTITY CASCADE").format(
        sql.SQL(", ").join(sql.Identifier(t) for t in tabelas)
    )
    executar(conexao, comando)


def inserir_em_lote(conexao, tabela, colunas, linhas, tamanho_lote=BATCH_SIZE):
    """
    Insere uma lista de tuplas em lote com execute_values.
    Retorna a quantidade de linhas inseridas.
    """
    if not linhas:
        return 0

    comando = sql.SQL("INSERT INTO {} ({}) VALUES %s").format(
        sql.Identifier(tabela),
        sql.SQL(", ").join(sql.Identifier(c) for c in colunas),
    )
    with conexao.cursor() as cursor:
        execute_values(cursor, comando.as_string(cursor), linhas, page_size=tamanho_lote)
    return len(linhas)


def inserir_dataframe(conexao, tabela, df, tamanho_lote=BATCH_SIZE):
    """Insere um DataFrame (nomes das colunas = nomes das colunas da tabela)."""
    df = df.astype(object).where(pd.notna(df), None)
    linhas = list(df.itertuples(index=False, name=None))
    return inserir_em_lote(conexao, tabela, list(df.columns), linhas, tamanho_lote)


def consultar(comando, parametros=None):
    """Executa um SELECT e devolve o resultado como DataFrame."""
    with conectar() as conexao, conexao.cursor() as cursor:
        cursor.execute(comando, parametros)
        colunas = [c.name for c in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=colunas)


def executar_script(comando):
    """Abre uma conexão, executa um ou mais comandos e faz commit."""
    with conectar() as conexao:
        executar(conexao, comando)


def contar_linhas(tabela):
    """Quantidade de linhas de uma tabela."""
    comando = sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(tabela))
    with conectar() as conexao, conexao.cursor() as cursor:
        cursor.execute(comando)
        return cursor.fetchone()[0]
