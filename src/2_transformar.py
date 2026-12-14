"""
2_transformar.py  —  Fase 2: Transformação e camada Silver

Lê as tabelas Raw (texto), converte tipos, limpa textos, remove registros
incompatíveis com as constraints, calcula receita_linha e carrega a Silver
na ordem: categories -> shops -> items -> sales (respeitando as FKs).

Regras de tratamento (também documentadas no README):
  1. Datas DD.MM.YYYY -> DATE; ids -> INTEGER; preço -> NUMERIC(12,2);
     quantidade -> NUMERIC(10,3).
  2. Espaços excedentes nos nomes (início, fim e espaços repetidos) são removidos.
  3. Registros com valores que não podem ser convertidos são descartados.
  4. item_cnt_day NEGATIVO é mantido: representa devolução/ajuste e reduz a
     receita líquida (receita_linha negativa).
  5. item_price NEGATIVO é descartado: não existe preço negativo, e a
     constraint CHECK (item_price >= 0) não aceita.
  6. Cadastros: id repetido -> mantém a primeira ocorrência. Nome repetido
     (após limpar os espaços) -> mantém o menor id e as vendas/itens do id
     descartado passam a apontar para o id mantido (nada se perde).
  7. Vendas: linhas 100% idênticas são duplicatas e são removidas. Se ainda
     houver mais de uma linha para a mesma (data_venda, shop_id, item_id),
     elas são CONSOLIDADAS em uma só (UNIQUE da Silver): quantidades e
     receitas são somadas e o preço passa a ser o preço médio ponderado
     (receita / quantidade). Assim a receita líquida do período não muda.
  8. Vendas de lojas ou itens inexistentes no cadastro são descartadas (FK).
  9. receita_linha = item_price * item_cnt_day (arredondada em 2 casas).

Reexecução idempotente: a Silver é esvaziada e recarregada em uma única
transação.

Uso:
    python src/2_transformar.py
"""

import logging
import sys

import numpy as np
import pandas as pd

from banco import ErroBanco, conectar, consultar, inserir_dataframe, truncar_tabelas
from config import DATE_BLOCK_MAX, DATE_BLOCK_MIN, TAMANHO_MAX_TEXTO

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("transformar")

relatorio: dict[str, int] = {}  # contagem de cada regra aplicada


def registrar(regra: str, quantidade: int) -> None:
    relatorio[regra] = relatorio.get(regra, 0) + int(quantidade)
    if quantidade:
        logger.info("  - %-55s %8d", regra, quantidade)


# ---------------------------------------------------------------------------
# Funções de conversão
# ---------------------------------------------------------------------------
def converter_data(serie: pd.Series) -> pd.Series:
    """'02.01.2013' (DD.MM.YYYY) -> date. Valores inválidos viram NaT."""
    return pd.to_datetime(serie.str.strip(), format="%d.%m.%Y", errors="coerce").dt.date


def converter_inteiro(serie: pd.Series) -> pd.Series:
    """Texto -> inteiro (aceita '5' e '5.0'). Valores não inteiros viram <NA>."""
    numero = pd.to_numeric(serie.str.strip(), errors="coerce")
    numero = numero.where(numero.isna() | (numero == np.floor(numero)))
    return numero.astype("Int64")


def converter_preco(serie: pd.Series) -> pd.Series:
    """Texto -> NUMERIC(12,2)."""
    return pd.to_numeric(serie.str.strip(), errors="coerce").round(2)


def converter_quantidade(serie: pd.Series) -> pd.Series:
    """Texto -> NUMERIC(10,3). Valores negativos são mantidos (devoluções)."""
    return pd.to_numeric(serie.str.strip(), errors="coerce").round(3)


def calcular_receita_linha(preco: pd.Series, quantidade: pd.Series) -> pd.Series:
    """receita_linha = item_price * item_cnt_day (negativa quando há devolução)."""
    return (preco * quantidade).round(2)


def limpar_texto(serie: pd.Series) -> pd.Series:
    """Remove espaços no início/fim e espaços repetidos no meio do texto."""
    return serie.fillna("").str.replace(r"\s+", " ", regex=True).str.strip()


def limitar_tamanho(serie: pd.Series, nome: str) -> pd.Series:
    """Garante o limite do VARCHAR(255)."""
    longos = serie.str.len() > TAMANHO_MAX_TEXTO
    registrar(f"{nome}: nomes cortados em {TAMANHO_MAX_TEXTO} caracteres", longos.sum())
    return serie.str.slice(0, TAMANHO_MAX_TEXTO)


# ---------------------------------------------------------------------------
# Funções de limpeza / deduplicação
# ---------------------------------------------------------------------------
def descartar_invalidos(df: pd.DataFrame, colunas, nome: str) -> pd.DataFrame:
    invalidos = df[colunas].isna().any(axis=1)
    registrar(f"{nome}: descartados por valor não conversível/vazio", invalidos.sum())
    return df[~invalidos]


def deduplicar_cadastro(df: pd.DataFrame, col_id: str, col_nome: str, nome: str):
    """
    Remove ids repetidos (mantém o primeiro) e nomes repetidos (mantém o menor
    id). Devolve o DataFrame limpo e um mapa {id_descartado: id_mantido}.
    """
    repetidos_id = df.duplicated(subset=[col_id], keep="first")
    registrar(f"{nome}: ids repetidos removidos", repetidos_id.sum())
    df = df[~repetidos_id].sort_values(col_id)

    repetidos_nome = df.duplicated(subset=[col_nome], keep="first")
    registrar(f"{nome}: nomes repetidos unificados no menor id", repetidos_nome.sum())
    id_mantido = df.groupby(col_nome)[col_id].transform("min")
    mapa = dict(zip(df.loc[repetidos_nome, col_id], id_mantido[repetidos_nome]))
    return df[~repetidos_nome].reset_index(drop=True), mapa


def remapear(serie: pd.Series, mapa: dict) -> pd.Series:
    if not mapa:
        return serie
    return serie.map(lambda v: mapa.get(v, v)).astype("Int64")


# ---------------------------------------------------------------------------
# Tratamento por tabela
# ---------------------------------------------------------------------------
def tratar_categorias(raw: pd.DataFrame):
    logger.info("silver_categories: %d linhas na Raw", len(raw))
    df = pd.DataFrame({
        "item_category_id": converter_inteiro(raw["item_category_id"]),
        "item_category_name": limitar_tamanho(limpar_texto(raw["item_category_name"]), "categorias"),
    })
    df["item_category_name"] = df["item_category_name"].replace("", pd.NA)
    df = descartar_invalidos(df, ["item_category_id", "item_category_name"], "categorias")
    return deduplicar_cadastro(df, "item_category_id", "item_category_name", "categorias")


def tratar_lojas(raw: pd.DataFrame):
    logger.info("silver_shops: %d linhas na Raw", len(raw))
    df = pd.DataFrame({
        "shop_id": converter_inteiro(raw["shop_id"]),
        "shop_name": limitar_tamanho(limpar_texto(raw["shop_name"]), "lojas"),
    })
    df["shop_name"] = df["shop_name"].replace("", pd.NA)
    df = descartar_invalidos(df, ["shop_id", "shop_name"], "lojas")
    return deduplicar_cadastro(df, "shop_id", "shop_name", "lojas")


def tratar_itens(raw: pd.DataFrame, categorias: pd.DataFrame, mapa_categorias: dict) -> pd.DataFrame:
    logger.info("silver_items: %d linhas na Raw", len(raw))
    df = pd.DataFrame({
        "item_id": converter_inteiro(raw["item_id"]),
        "item_name": limitar_tamanho(limpar_texto(raw["item_name"]), "itens"),
        "item_category_id": converter_inteiro(raw["item_category_id"]),
    })
    df["item_name"] = df["item_name"].replace("", pd.NA)  # CHECK char_length(trim(item_name)) > 0
    df = descartar_invalidos(df, ["item_id", "item_name", "item_category_id"], "itens")

    df["item_category_id"] = remapear(df["item_category_id"], mapa_categorias)
    sem_categoria = ~df["item_category_id"].isin(categorias["item_category_id"])
    registrar("itens: descartados por categoria inexistente (FK)", sem_categoria.sum())
    df = df[~sem_categoria]

    repetidos = df.duplicated(subset=["item_id"], keep="first")
    registrar("itens: ids repetidos removidos", repetidos.sum())
    return df[~repetidos].reset_index(drop=True)


def tratar_vendas(raw: pd.DataFrame, lojas: pd.DataFrame, itens: pd.DataFrame, mapa_lojas: dict) -> pd.DataFrame:
    logger.info("silver_sales: %d linhas na Raw", len(raw))

    # 7a) duplicatas exatas (todas as colunas iguais no arquivo original)
    exatas = raw.duplicated(keep="first")
    registrar("vendas: linhas idênticas removidas", exatas.sum())
    raw = raw[~exatas]

    df = pd.DataFrame({
        "data_venda": converter_data(raw["date"]),
        "date_block_num": converter_inteiro(raw["date_block_num"]),
        "shop_id": converter_inteiro(raw["shop_id"]),
        "item_id": converter_inteiro(raw["item_id"]),
        "item_price": converter_preco(raw["item_price"]),
        "item_cnt_day": converter_quantidade(raw["item_cnt_day"]),
    })
    df = descartar_invalidos(df, list(df.columns), "vendas")

    fora_escopo = ~df["date_block_num"].between(DATE_BLOCK_MIN, DATE_BLOCK_MAX)
    registrar("vendas: fora do escopo (date_block_num 0-11)", fora_escopo.sum())
    df = df[~fora_escopo]

    preco_negativo = df["item_price"] < 0
    registrar("vendas: preço negativo descartado (CHECK item_price >= 0)", preco_negativo.sum())
    df = df[~preco_negativo]

    registrar("vendas: devoluções mantidas (item_cnt_day < 0) [não removidas]",
              (df["item_cnt_day"] < 0).sum())

    df["shop_id"] = remapear(df["shop_id"], mapa_lojas)
    sem_loja = ~df["shop_id"].isin(lojas["shop_id"])
    registrar("vendas: descartadas por loja inexistente (FK)", sem_loja.sum())
    df = df[~sem_loja]

    sem_item = ~df["item_id"].isin(itens["item_id"])
    registrar("vendas: descartadas por item inexistente (FK)", sem_item.sum())
    df = df[~sem_item]

    df["receita_linha"] = calcular_receita_linha(df["item_price"], df["item_cnt_day"])

    # 7b) mesma chave (data, loja, item) com valores diferentes -> consolidar
    df = consolidar_chave_repetida(df)
    return df.reset_index(drop=True)


def consolidar_chave_repetida(df: pd.DataFrame) -> pd.DataFrame:
    """
    Junta em uma linha os registros com a mesma (data_venda, shop_id, item_id):
    soma quantidade e receita e recalcula o preço médio ponderado.
    Se a quantidade somada for zero (venda e devolução no mesmo dia), usa a
    média simples dos preços.
    """
    chave = ["data_venda", "shop_id", "item_id"]
    repetidas = df.duplicated(subset=chave, keep=False)
    registrar("vendas: linhas com chave repetida consolidadas", df.duplicated(subset=chave).sum())
    if not repetidas.any():
        return df

    grupo = df[repetidas].groupby(chave, as_index=False).agg(
        date_block_num=("date_block_num", "first"),
        item_cnt_day=("item_cnt_day", "sum"),
        receita_linha=("receita_linha", "sum"),
        preco_medio=("item_price", "mean"),
    )
    grupo["item_cnt_day"] = grupo["item_cnt_day"].round(3)
    grupo["receita_linha"] = grupo["receita_linha"].round(2)
    ponderado = grupo["receita_linha"] / grupo["item_cnt_day"].replace(0, np.nan)
    grupo["item_price"] = ponderado.fillna(grupo["preco_medio"]).abs().round(2)

    colunas = ["data_venda", "date_block_num", "shop_id", "item_id",
               "item_price", "item_cnt_day", "receita_linha"]
    return pd.concat([df[~repetidas][colunas], grupo[colunas]], ignore_index=True)


# ---------------------------------------------------------------------------
# Orquestração
# ---------------------------------------------------------------------------
def carregar_silver(categorias, lojas, itens, vendas) -> None:
    with conectar() as conexao:
        truncar_tabelas(conexao, ["silver_sales", "silver_items", "silver_shops", "silver_categories"])
        for tabela, df in (("silver_categories", categorias), ("silver_shops", lojas),
                           ("silver_items", itens), ("silver_sales", vendas)):
            total = inserir_dataframe(conexao, tabela, df)
            logger.info("%-18s %10d linhas carregadas", tabela, total)


def main() -> int:
    try:
        raw_categorias = consultar("SELECT * FROM raw_categories")
        raw_lojas = consultar("SELECT * FROM raw_shops")
        raw_itens = consultar("SELECT * FROM raw_items")
        raw_vendas = consultar("SELECT * FROM raw_sales")
        if raw_vendas.empty:
            logger.error("A raw_sales está vazia. Execute antes: python src/1_extrair.py")
            return 1

        categorias, mapa_categorias = tratar_categorias(raw_categorias)
        lojas, mapa_lojas = tratar_lojas(raw_lojas)
        itens = tratar_itens(raw_itens, categorias, mapa_categorias)
        vendas = tratar_vendas(raw_vendas, lojas, itens, mapa_lojas)

        carregar_silver(categorias, lojas, itens, vendas)
    except ErroBanco as erro:
        logger.error(str(erro))
        return 1
    except Exception:
        logger.exception("Erro inesperado na transformação. Nenhuma alteração foi gravada na Silver.")
        return 1

    logger.info("Camada Silver carregada com sucesso. Resumo das regras aplicadas:")
    for regra, quantidade in relatorio.items():
        logger.info("  %-60s %8d", regra, quantidade)
    return 0


if __name__ == "__main__":
    sys.exit(main())
