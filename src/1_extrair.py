"""
1_extrair.py  —  Fase 1: Extração e camada Raw

1. Baixa a competição Predict Future Sales do Kaggle com o kagglehub.
2. Lê os quatro arquivos usados no projeto preservando o conteúdo original
   (tudo como texto, sem converter datas nem valores).
3. Lê o sales_train.csv em chunks e mantém apenas date_block_num entre 0 e 11.
4. Carrega as tabelas raw_sales, raw_items, raw_categories e raw_shops.

Reexecução idempotente: as tabelas Raw são esvaziadas (TRUNCATE) e
recarregadas dentro da MESMA transação. Se algo falhar, é feito rollback e
a Raw anterior continua intacta; se der certo, não há registros duplicados.

Uso:
    python src/1_extrair.py                 # baixa do Kaggle e carrega a Raw
    python src/1_extrair.py --sem-download  # usa os arquivos já em data/raw
"""

import argparse
import logging
import shutil
import sys
import zipfile
from pathlib import Path

import pandas as pd

from banco import ErroBanco, conectar, inserir_dataframe, truncar_tabelas
from config import (
    ARQUIVOS_RAW,
    CHUNK_SIZE,
    COLUNAS_RAW,
    DATE_BLOCK_MAX,
    DATE_BLOCK_MIN,
    DIR_RAW,
    KAGGLE_COMPETICAO,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("extrair")


class ErroExtracao(Exception):
    """Falha no download ou na leitura dos arquivos do Kaggle."""


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------
def baixar_competicao(destino: Path = DIR_RAW) -> Path:
    """
    Baixa os arquivos da competição para data/raw usando o kagglehub.
    A autenticação usa o mecanismo oficial do kagglehub (access_token, kaggle.json,
    variável KAGGLE_API_TOKEN ou kagglehub.login()).
    """
    try:
        import kagglehub
    except ImportError as erro:
        raise ErroExtracao("Biblioteca kagglehub não instalada (pip install -r requirements.txt).") from erro

    destino.mkdir(parents=True, exist_ok=True)
    logger.info("Baixando a competição '%s' do Kaggle...", KAGGLE_COMPETICAO)

    try:
        # Baixa para o cache do kagglehub (reaproveitado nas próximas execuções)
        # e depois copia os arquivos para data/raw.
        caminho = Path(kagglehub.competition_download(KAGGLE_COMPETICAO))
    except Exception as erro:
        raise ErroExtracao(
            "Falha no download do Kaggle. Verifique: (1) se você aceitou as regras da "
            "competição em kaggle.com/competitions/" + KAGGLE_COMPETICAO + "/rules; "
            "(2) se o token do Kaggle está configurado (access_token, kaggle.json "
            "ou variável KAGGLE_API_TOKEN). "
            f"Detalhe: {erro}"
        ) from erro

    _copiar_arquivos(caminho, destino)
    _descompactar_se_necessario(destino)
    logger.info("Arquivos disponíveis em %s", destino)
    return destino


def _copiar_arquivos(origem: Path, destino: Path) -> None:
    """Copia para data/raw os CSVs (ou .zip) usados no projeto."""
    if origem.is_file():
        shutil.copy2(origem, destino / origem.name)
        return
    for arquivo in origem.rglob("*"):
        if arquivo.is_file() and (arquivo.name in ARQUIVOS_RAW.values() or arquivo.suffix == ".zip"):
            shutil.copy2(arquivo, destino / arquivo.name)


def _descompactar_se_necessario(pasta: Path) -> None:
    """Se o Kaggle entregar .zip, extrai os CSVs necessários."""
    for compactado in pasta.glob("*.zip"):
        with zipfile.ZipFile(compactado) as zf:
            for nome in zf.namelist():
                if Path(nome).name in ARQUIVOS_RAW.values() and not (pasta / Path(nome).name).exists():
                    zf.extract(nome, pasta)


def validar_arquivos(pasta: Path = DIR_RAW) -> None:
    faltando = [a for a in ARQUIVOS_RAW.values() if not (pasta / a).exists()]
    if faltando:
        raise ErroExtracao(f"Arquivos não encontrados em {pasta}: {', '.join(faltando)}")


# ---------------------------------------------------------------------------
# Leitura (preserva os valores originais como texto)
# ---------------------------------------------------------------------------
def _ler_csv_texto(caminho: Path, **kwargs):
    """dtype=str + keep_default_na=False: nada é convertido nem trocado por NaN."""
    return pd.read_csv(caminho, dtype=str, keep_default_na=False, encoding="utf-8", **kwargs)


def _validar_colunas(tabela: str, colunas) -> None:
    esperadas = COLUNAS_RAW[tabela]
    if list(colunas) != esperadas:
        raise ErroExtracao(
            f"Colunas inesperadas em {ARQUIVOS_RAW[tabela]}: {list(colunas)} (esperado: {esperadas})"
        )


def carregar_cadastro(conexao, tabela: str, pasta: Path = DIR_RAW) -> int:
    """Carrega items, item_categories ou shops na tabela Raw correspondente."""
    df = _ler_csv_texto(pasta / ARQUIVOS_RAW[tabela])
    _validar_colunas(tabela, df.columns)
    total = inserir_dataframe(conexao, tabela, df)
    logger.info("%-15s %10d linhas carregadas", tabela, total)
    return total


def filtrar_escopo(chunk: pd.DataFrame) -> pd.DataFrame:
    """Mantém apenas date_block_num entre DATE_BLOCK_MIN e DATE_BLOCK_MAX (0 a 11)."""
    bloco = pd.to_numeric(chunk["date_block_num"], errors="coerce")
    return chunk[bloco.between(DATE_BLOCK_MIN, DATE_BLOCK_MAX)]


def carregar_vendas(conexao, pasta: Path = DIR_RAW) -> tuple[int, int]:
    """Lê o sales_train.csv em chunks, filtra o escopo e insere na raw_sales."""
    lidas = carregadas = 0
    leitor = _ler_csv_texto(pasta / ARQUIVOS_RAW["raw_sales"], chunksize=CHUNK_SIZE)

    for numero, chunk in enumerate(leitor, start=1):
        if numero == 1:
            _validar_colunas("raw_sales", chunk.columns)
        lidas += len(chunk)
        no_escopo = filtrar_escopo(chunk)
        carregadas += inserir_dataframe(conexao, "raw_sales", no_escopo)
        logger.info("chunk %3d | lidas: %9d | no escopo (blocos %d-%d): %9d",
                    numero, lidas, DATE_BLOCK_MIN, DATE_BLOCK_MAX, carregadas)

    logger.info("%-15s %10d linhas carregadas (de %d lidas)", "raw_sales", carregadas, lidas)
    return lidas, carregadas


# ---------------------------------------------------------------------------
# Orquestração
# ---------------------------------------------------------------------------
def carregar_raw(pasta: Path = DIR_RAW) -> None:
    """Esvazia e recarrega as 4 tabelas Raw em uma única transação."""
    with conectar() as conexao:
        truncar_tabelas(conexao, list(ARQUIVOS_RAW))
        for tabela in ("raw_categories", "raw_shops", "raw_items"):
            carregar_cadastro(conexao, tabela, pasta)
        carregar_vendas(conexao, pasta)
    logger.info("Camada Raw carregada com sucesso.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Extração Kaggle -> camada Raw")
    parser.add_argument("--sem-download", action="store_true",
                        help="não baixa do Kaggle; usa os arquivos que já estão em data/raw")
    args = parser.parse_args()

    try:
        if not args.sem_download:
            baixar_competicao()
        validar_arquivos()
        carregar_raw()
    except (ErroExtracao, ErroBanco) as erro:
        logger.error(str(erro))
        return 1
    except Exception:
        logger.exception("Erro inesperado na extração. Nenhuma alteração foi gravada na Raw.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
