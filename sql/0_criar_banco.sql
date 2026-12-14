-- ============================================================================
-- 0_criar_banco.sql
-- Cria o database e as 8 tabelas do projeto (4 Raw + 4 Silver).
--
-- Execução (psql):
--   psql -U postgres -h localhost -f sql/0_criar_banco.sql
--
-- O script pode ser executado novamente: ele recria as tabelas do zero.
-- ============================================================================

-- 1) Database --------------------------------------------------------------
-- CREATE DATABASE não aceita IF NOT EXISTS; o \gexec só cria se não existir.
SELECT 'CREATE DATABASE predict_future_sales ENCODING ''UTF8'''
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'predict_future_sales')\gexec

\connect predict_future_sales
SET client_min_messages = warning;

-- Remove objetos antigos (Gold depende da Silver, Silver tem FKs entre si)
DROP VIEW  IF EXISTS vw_gold_category_performance;
DROP TABLE IF EXISTS gold_sales_monthly_shop;
DROP TABLE IF EXISTS silver_sales;
DROP TABLE IF EXISTS silver_items;
DROP TABLE IF EXISTS silver_shops;
DROP TABLE IF EXISTS silver_categories;
DROP TABLE IF EXISTS raw_sales;
DROP TABLE IF EXISTS raw_items;
DROP TABLE IF EXISTS raw_categories;
DROP TABLE IF EXISTS raw_shops;

-- 2) Camada RAW -------------------------------------------------------------
-- Cópia fiel dos arquivos do Kaggle: mesmos nomes de colunas, tudo como TEXT,
-- sem PK, FK ou constraints (formatos originais de data e valores preservados).

CREATE TABLE raw_sales (
    date            TEXT,
    date_block_num  TEXT,
    shop_id         TEXT,
    item_id         TEXT,
    item_price      TEXT,
    item_cnt_day    TEXT
);

CREATE TABLE raw_items (
    item_name         TEXT,
    item_id           TEXT,
    item_category_id  TEXT
);

CREATE TABLE raw_categories (
    item_category_name  TEXT,
    item_category_id    TEXT
);

CREATE TABLE raw_shops (
    shop_name  TEXT,
    shop_id    TEXT
);

-- 3) Camada SILVER ----------------------------------------------------------
-- Dados limpos, tipados e relacionados.

CREATE TABLE silver_categories (
    item_category_id    INTEGER       NOT NULL,
    item_category_name  VARCHAR(255)  NOT NULL,
    CONSTRAINT pk_silver_categories      PRIMARY KEY (item_category_id),
    CONSTRAINT uq_silver_categories_nome UNIQUE (item_category_name)
);

CREATE TABLE silver_shops (
    shop_id    INTEGER       NOT NULL,
    shop_name  VARCHAR(255)  NOT NULL,
    CONSTRAINT pk_silver_shops      PRIMARY KEY (shop_id),
    CONSTRAINT uq_silver_shops_nome UNIQUE (shop_name)
);

CREATE TABLE silver_items (
    item_id           INTEGER       NOT NULL,
    item_name         VARCHAR(255)  NOT NULL,
    item_category_id  INTEGER       NOT NULL,
    CONSTRAINT pk_silver_items            PRIMARY KEY (item_id),
    CONSTRAINT ck_silver_items_nome       CHECK (char_length(trim(item_name)) > 0),
    CONSTRAINT fk_silver_items_categoria  FOREIGN KEY (item_category_id)
        REFERENCES silver_categories (item_category_id)
);

CREATE TABLE silver_sales (
    id_venda        BIGSERIAL,
    data_venda      DATE           NOT NULL,
    date_block_num  INTEGER        NOT NULL,
    shop_id         INTEGER        NOT NULL,
    item_id         INTEGER        NOT NULL,
    item_price      NUMERIC(12,2)  NOT NULL,
    item_cnt_day    NUMERIC(10,3)  NOT NULL,   -- negativos = devoluções/ajustes (válidos)
    receita_linha   NUMERIC(14,2)  NOT NULL,   -- item_price * item_cnt_day
    CONSTRAINT pk_silver_sales          PRIMARY KEY (id_venda),
    CONSTRAINT fk_silver_sales_loja     FOREIGN KEY (shop_id) REFERENCES silver_shops (shop_id),
    CONSTRAINT fk_silver_sales_item     FOREIGN KEY (item_id) REFERENCES silver_items (item_id),
    CONSTRAINT ck_silver_sales_preco    CHECK (item_price >= 0),
    CONSTRAINT ck_silver_sales_bloco    CHECK (date_block_num BETWEEN 0 AND 11),
    CONSTRAINT uq_silver_sales_venda    UNIQUE (data_venda, shop_id, item_id)
);

-- Índices para as junções e filtros mais usados na camada Gold
CREATE INDEX ix_silver_items_categoria ON silver_items (item_category_id);
CREATE INDEX ix_silver_sales_loja      ON silver_sales (shop_id);
CREATE INDEX ix_silver_sales_item      ON silver_sales (item_id);
CREATE INDEX ix_silver_sales_bloco     ON silver_sales (date_block_num);
