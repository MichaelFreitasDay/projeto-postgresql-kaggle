"""
config.py
Parâmetros do projeto: leitura do .env, caminhos e constantes do escopo.

Nenhuma credencial fica no código. O PostgreSQL é configurado pelo arquivo
.env (veja .env.example) e o Kaggle pelo mecanismo oficial do kagglehub
(kaggle.json ou kagglehub.login()).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Caminhos
# ---------------------------------------------------------------------------
RAIZ_PROJETO = Path(__file__).resolve().parent.parent
DIR_DADOS = RAIZ_PROJETO / "data"
DIR_RAW = DIR_DADOS / "raw"

load_dotenv(RAIZ_PROJETO / ".env")

# ---------------------------------------------------------------------------
# PostgreSQL (lido do .env)
# ---------------------------------------------------------------------------
DB_CONFIG = {
    "host": os.getenv("PG_HOST", "localhost"),
    "port": int(os.getenv("PG_PORT", "5432")),
    "dbname": os.getenv("PG_DATABASE", "predict_future_sales"),
    "user": os.getenv("PG_USER", "postgres"),
    "password": os.getenv("PG_PASSWORD", ""),
}

# ---------------------------------------------------------------------------
# Kaggle
# ---------------------------------------------------------------------------
KAGGLE_COMPETICAO = "competitive-data-science-predict-future-sales"

# Arquivo CSV de origem de cada tabela Raw
ARQUIVOS_RAW = {
    "raw_sales": "sales_train.csv",
    "raw_items": "items.csv",
    "raw_categories": "item_categories.csv",
    "raw_shops": "shops.csv",
}

# Colunas esperadas em cada arquivo (mesmos nomes e ordem do Kaggle)
COLUNAS_RAW = {
    "raw_sales": ["date", "date_block_num", "shop_id", "item_id", "item_price", "item_cnt_day"],
    "raw_items": ["item_name", "item_id", "item_category_id"],
    "raw_categories": ["item_category_name", "item_category_id"],
    "raw_shops": ["shop_name", "shop_id"],
}

# ---------------------------------------------------------------------------
# Escopo e desempenho
# ---------------------------------------------------------------------------
DATE_BLOCK_MIN = 0    # janeiro/2013
DATE_BLOCK_MAX = 11   # dezembro/2013 -> 12 primeiros blocos mensais

CHUNK_SIZE = 100_000  # linhas lidas por vez do sales_train.csv
BATCH_SIZE = 5_000    # linhas por INSERT em lote

TAMANHO_MAX_TEXTO = 255  # VARCHAR(255) da camada Silver
