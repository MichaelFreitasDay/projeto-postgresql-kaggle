# Pipeline de Dados de Varejo — Python + PostgreSQL + Arquitetura Medallion

Projeto avaliativo **Análise de Dados com Python [T8] — Módulo 1, Semana 14**.

Pipeline construído do zero que baixa a base pública *Predict Future Sales* do Kaggle, preserva os dados originais na camada **Raw**, limpa, tipa e relaciona os registros na camada **Silver** (PostgreSQL com PK, FK, NOT NULL, CHECK e UNIQUE) e produz métricas, tabelas e gráficos de negócio na camada **Gold**.

---

## 1. Problema de negócio e objetivo

Uma rede de varejo contratou uma consultoria de dados para organizar o seu histórico de vendas. Os arquivos operacionais não chegam prontos para análise: datas vêm como texto, preços precisam ser convertidos, as tabelas precisam ser relacionadas e o histórico original precisa ser preservado para auditoria.

**Objetivo:** construir um pipeline reproduzível (Raw → Silver → Gold) que transforme arquivos brutos em informação confiável e responda às perguntas de negócio:

1. Quais são as 5 lojas com maior receita líquida no período?
2. Quais são os 10 itens com maior quantidade líquida vendida?
3. Qual mês apresentou a maior receita líquida?
4. Quais são as 5 categorias com maior receita líquida?
5. Qual loja comercializou a maior diversidade de itens distintos?
6. Quais categorias apresentaram o maior volume de devoluções (`item_cnt_day` negativo)?

## 2. Fonte dos dados

[Kaggle — Predict Future Sales](https://www.kaggle.com/competitions/competitive-data-science-predict-future-sales) (competição `competitive-data-science-predict-future-sales`). Dados diários de vendas de janeiro/2013 a outubro/2015.

| Arquivo | Uso no projeto |
|---|---|
| `sales_train.csv` | Vendas diárias por loja e item: `date`, `date_block_num`, `shop_id`, `item_id`, `item_price`, `item_cnt_day` |
| `items.csv` | Cadastro dos itens e sua categoria |
| `item_categories.csv` | Cadastro das categorias de itens |
| `shops.csv` | Cadastro das lojas |

## 3. Escopo

Para reduzir o tempo de execução, o projeto trabalha com os **12 primeiros blocos mensais** (`date_block_num` de **0 a 11**, janeiro a dezembro de 2013). O filtro é aplicado **na extração** (`1_extrair.py`), durante a leitura em chunks do `sales_train.csv`, e reforçado na Silver por uma constraint `CHECK (date_block_num BETWEEN 0 AND 11)`. As constantes ficam em `src/config.py` (`DATE_BLOCK_MIN = 0`, `DATE_BLOCK_MAX = 11`).

## 4. Arquitetura (Medallion)

```mermaid
flowchart LR
    K[(Kaggle<br/>Predict Future Sales)] -->|kagglehub| F[data/raw/*.csv]
    F -->|1_extrair.py<br/>chunks + filtro 0-11| R[RAW<br/>raw_sales · raw_items<br/>raw_categories · raw_shops]
    R -->|2_transformar.py<br/>tipagem · limpeza · integridade| S[SILVER<br/>silver_sales · silver_items<br/>silver_categories · silver_shops]
    S -->|3_analise.ipynb<br/>JOIN + GROUP BY| G[GOLD<br/>gold_sales_monthly_shop<br/>vw_gold_category_performance]
    G --> A[Perguntas de negócio<br/>tabelas + gráficos]
```

| Camada | O que é | Onde fica |
|---|---|---|
| **Raw** | Cópia fiel dos registros do escopo. Mesmos nomes de colunas dos CSVs, tudo `TEXT`, sem PK/FK — formatos originais de data e valores preservados. | `raw_sales`, `raw_items`, `raw_categories`, `raw_shops` |
| **Silver** | Dados limpos, tipados e relacionados, com PK, FK, NOT NULL, CHECK e UNIQUE. | `silver_sales`, `silver_items`, `silver_categories`, `silver_shops` |
| **Gold** | Métricas e agregações para análise. | `gold_sales_monthly_shop` (tabela), `vw_gold_category_performance` (VIEW), `notebooks/3_analise.ipynb` |

### Diagrama das relações (Silver)

```mermaid
erDiagram
    silver_categories ||--o{ silver_items : "item_category_id"
    silver_items      ||--o{ silver_sales : "item_id"
    silver_shops      ||--o{ silver_sales : "shop_id"

    silver_categories {
        INTEGER item_category_id PK
        VARCHAR item_category_name "NOT NULL, UNIQUE"
    }
    silver_shops {
        INTEGER shop_id PK
        VARCHAR shop_name "NOT NULL, UNIQUE"
    }
    silver_items {
        INTEGER item_id PK
        VARCHAR item_name "NOT NULL, CHECK trim > 0"
        INTEGER item_category_id FK
    }
    silver_sales {
        BIGSERIAL id_venda PK
        DATE data_venda "NOT NULL"
        INTEGER date_block_num "NOT NULL, 0 a 11"
        INTEGER shop_id FK
        INTEGER item_id FK
        NUMERIC item_price "12,2 - CHECK >= 0"
        NUMERIC item_cnt_day "10,3 - negativos permitidos"
        NUMERIC receita_linha "14,2 - preco x qtd"
    }
```

`UNIQUE (data_venda, shop_id, item_id)` em `silver_sales`.

## 5. Tecnologias

Python 3.10+ · pandas · psycopg2 · python-dotenv · kagglehub · PostgreSQL 14+ · Jupyter · matplotlib · seaborn · Git/GitHub.

## 6. Estrutura do repositório

```
projeto-postgresql-kaggle/
├── data/
│   └── raw/                 # arquivos do Kaggle (ignorados no Git)
├── notebooks/
│   └── 3_analise.ipynb      # Fase 3 — Gold: perguntas, SQL, gráficos, tabela e VIEW
├── src/
│   ├── config.py            # parâmetros, leitura do .env, DATE_BLOCK_MAX = 11
│   ├── banco.py             # conexão PostgreSQL, execução e inserção em lote
│   ├── 1_extrair.py         # Fase 1 — download Kaggle + chunks + carga Raw
│   └── 2_transformar.py     # Fase 2 — conversão, limpeza, integridade + carga Silver
├── sql/
│   └── 0_criar_banco.sql    # Fase 0 — database + 8 tabelas (4 Raw + 4 Silver)
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## 7. Como configurar e executar

### 7.1 Pré-requisitos
- Python 3.10 ou superior
- PostgreSQL 14 ou superior (com o `psql` no PATH, ou pgAdmin)
- Conta no Kaggle

### 7.2 Ambiente Python
```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
```

### 7.3 Credenciais do PostgreSQL (`.env`)
```bash
copy .env.example .env      # Windows   (Linux/macOS: cp .env.example .env)
```
Edite o `.env` com host, porta, usuário e senha do seu PostgreSQL. O `.env` está no `.gitignore` e **nunca** é versionado; o código lê as variáveis por meio do `python-dotenv` (`src/config.py`).

### 7.4 Autenticação no Kaggle
1. Acesse a página da competição e clique em **Join Competition / I Understand and Accept** nas regras (sem isso o download é negado).
2. Em *Kaggle → Settings → API Tokens → Generate New Token*, copie o token (começa com `KGAT_`) e salve-o no arquivo:
   - Windows: `C:\Users\<seu_usuario>\.kaggle\access_token`
   - Linux/macOS: `~/.kaggle/access_token`

   Alternativas: chave antiga (*Create Legacy API Key*), que baixa o `kaggle.json` para a mesma pasta, ou `python -c "import kagglehub; kagglehub.login()"`.

O token do Kaggle fica no mecanismo oficial da ferramenta, fora do repositório e fora do código.

### 7.5 Execução do pipeline (na raiz do projeto)
```bash
# Fase 0 — cria o database e as 8 tabelas
psql -U postgres -h localhost -f sql/0_criar_banco.sql

# Fase 1 — download Kaggle + carga Raw
python src/1_extrair.py

# Fase 2 — tratamento + carga Silver
python src/2_transformar.py

# Fase 3 — Gold e análises
jupyter notebook notebooks/3_analise.ipynb      # Kernel > Restart & Run All
```

> No pgAdmin: execute primeiro apenas o `CREATE DATABASE predict_future_sales;`, conecte-se ao banco criado e rode o restante do script a partir de `DROP VIEW IF EXISTS ...`.

`1_extrair.py --sem-download` reutiliza os CSVs já existentes em `data/raw` (útil sem internet).

### 7.6 Reexecução idempotente
- `1_extrair.py` e `2_transformar.py` fazem `TRUNCATE` e recarga **na mesma transação**: se houver erro, é feito *rollback* e a camada anterior continua intacta; se der certo, não há registros duplicados.
- No notebook, a tabela Gold é recriada (`DROP TABLE IF EXISTS` + `CREATE TABLE AS`) e a VIEW é recriada (`DROP VIEW IF EXISTS` + `CREATE VIEW`).
- `0_criar_banco.sql` só cria o database se ele não existir e recria as tabelas do zero.

## 8. Tratamento de dados (camada Silver)

Funções específicas em `src/2_transformar.py`:

| Função | O que faz |
|---|---|
| `converter_data` | `date` `DD.MM.YYYY` → `DATE` (`data_venda`) |
| `converter_inteiro` | `date_block_num`, `shop_id`, `item_id`, `item_category_id` → `INTEGER` |
| `converter_preco` | `item_price` → `NUMERIC(12,2)` |
| `converter_quantidade` | `item_cnt_day` → `NUMERIC(10,3)`, **mantendo negativos** |
| `calcular_receita_linha` | `receita_linha = item_price * item_cnt_day` |
| `limpar_texto` | Remove espaços no início/fim e espaços repetidos em nomes de lojas, itens e categorias |
| `deduplicar_cadastro` / `consolidar_chave_repetida` | Remove duplicidades incompatíveis com PK/UNIQUE (regras abaixo) |

**Carga na ordem das FKs:** categories → shops → items → sales.

### Regras de limpeza e de deduplicação

| # | Situação | Regra aplicada | Motivo |
|---|---|---|---|
| 1 | `item_cnt_day < 0` | **Mantido** | Representa devolução/ajuste. Reduz a receita líquida (`receita_linha` negativa). Remover seria distorcer o resultado. |
| 2 | `item_price < 0` | Descartado | Preço negativo não existe no negócio e viola `CHECK (item_price >= 0)`. |
| 3 | Linhas 100% idênticas em `sales_train` | Mantida uma ocorrência | Duplicidade de carga. |
| 4 | Mesma (`data_venda`, `shop_id`, `item_id`) com valores diferentes | **Consolidadas** em uma linha: soma das quantidades e das receitas; preço = média ponderada (receita ÷ quantidade) | Atende ao `UNIQUE` sem perder receita nem quantidade. |
| 5 | Id repetido em cadastro | Mantida a primeira ocorrência | `PRIMARY KEY`. |
| 6 | Nome repetido em cadastro (após limpar espaços) | Mantido o menor id; itens/vendas do id descartado passam a apontar para o mantido | `UNIQUE` no nome, sem perder vendas. |
| 7 | Venda de loja/item inexistente no cadastro; item de categoria inexistente | Descartado | Integridade referencial (FK). |
| 8 | Valor não conversível (data, número) ou nome vazio | Descartado | `NOT NULL` / `CHECK (char_length(trim(item_name)) > 0)`. |

O `2_transformar.py` registra no log a quantidade de linhas afetadas por cada regra.

## 9. Camada Gold

| Objeto | Grão | Métricas |
|---|---|---|
| `gold_sales_monthly_shop` (tabela) | 1 linha por mês e loja (PK `date_block_num, shop_id`) | receita líquida, unidades líquidas, unidades devolvidas, itens distintos, registros |
| `vw_gold_category_performance` (VIEW) | 1 linha por categoria | receita líquida, unidades vendidas/devolvidas/líquidas, taxa de devolução, preço médio, itens distintos |

Ambos usam `JOIN` com os cadastros e `GROUP BY`. O notebook confere que a receita da Gold é idêntica à da Silver.

| Pergunta | Fonte da resposta |
|---|---|
| 1 — Top 5 lojas por receita líquida | SQL direto na Silver |
| 2 — Top 10 itens por quantidade líquida | SQL direto na Silver |
| 3 — Mês de maior receita líquida | `gold_sales_monthly_shop` |
| 4 — Top 5 categorias por receita líquida | `vw_gold_category_performance` |
| 5 — Loja com maior diversidade de itens | SQL direto na Silver |
| 6 — Categorias com mais devoluções | `vw_gold_category_performance` |

## 10. Perguntas de negócio — respostas e principais insights

### Resultado da carga

| Tabela | Raw | Silver | Diferença |
|---|---:|---:|---:|
| shops | 60 | 60 | 0 |
| categories | 84 | 84 | 0 |
| items | 22.170 | 22.170 | 0 |
| sales | 1.267.562 | 1.267.550 | 12 |

Diferença em `sales`: 1 linha idêntica removida, 1 venda com preço negativo descartada e 10 linhas com chave repetida consolidadas. **3.071 devoluções foram mantidas.** Do `sales_train.csv` (2.935.849 linhas), 1.267.562 estão no escopo (blocos 0 a 11).

Totais da Silver (2013): **receita líquida de 1.217.524.585,80 RUB** e **1.562.731 unidades líquidas**.

### Respostas

| # | Pergunta | Resposta |
|---|---|---|
| 1 | 5 lojas com maior receita líquida | 31 Москва ТЦ "Семеновский" (87,8 mi RUB · 7,2%), 25 Москва ТРК "Атриум" (75,6 mi · 6,2%), 54 Химки ТЦ "Мега" (64,0 mi · 5,3%), 28 Москва ТЦ "МЕГА Теплый Стан" II (56,0 mi · 4,6%), 42 СПб ТК "Невский Центр" (48,2 mi · 4,0%) |
| 2 | 10 itens com maior quantidade líquida | 1º sacola da marca 1С Интерес (id 20949, 63.748 un.); depois Diablo III PC (12.214), GTA V PS3 (11.981), GTA V Xbox 360 (7.649), The Last of Us PS3 (6.430), StarCraft II: HotS (5.924), Battlefield 3 PC (5.640), Crysis 3 PC (5.330), FIFA 14 PC (5.114) e Метро: Луч надежды (4.988) |
| 3 | Mês com maior receita líquida | **Dezembro/2013**, com 207,6 mi RUB (cerca do dobro da média mensal de 101,5 mi) |
| 4 | 5 categorias com maior receita líquida | Игры - PS3 (226,4 mi · 18,6%), Игры PC - Стандартные издания (120,7 mi · 9,9%), Игры - XBOX 360 (114,8 mi · 9,4%), Кино - DVD (87,0 mi · 7,1%), Игровые консоли - PS4 (78,6 mi · 6,5%) |
| 5 | Loja com maior diversidade de itens | Loja 54 Химки ТЦ "Мега", com 10.427 itens distintos (69,7% dos itens vendidos na rede) |
| 6 | Categorias com maior volume de devoluções | Игры PC - Стандартные издания (442 un.), Игры - PS3 (388), Кино - Blu-Ray (371), Кино - DVD (340), Игры - XBOX 360 (211) |

### Principais insights

- **Receita distribuída:** as 5 maiores lojas somam 27,3% da receita, todas em grandes shoppings (4 em Moscou e região, 1 em São Petersburgo).
- **Giro não é receita:** o item mais vendido é uma sacola de 4,88 RUB (63.748 unidades, apenas 0,3 mi RUB), enquanto o GTA V para PS3 vendeu 11.981 unidades e gerou 30,6 mi RUB.
- **Sazonalidade:** de setembro a dezembro estão 47% da receita anual; dezembro sozinho responde por 17% do ano. O menor mês foi maio (65,1 mi RUB).
- **Games puxam o faturamento:** jogos de PS3, PC e Xbox 360 somam 37,9% da receita. Os consoles de PS4 entram no top 5 com só 3.766 unidades, pelo preço médio de 22,5 mil RUB.
- **Devoluções baixas:** 3.070 registros de devolução; a taxa fica abaixo de 0,7% das unidades vendidas em todas as categorias do top 10. A maior taxa proporcional é a de Blu-Ray 3D (0,65%).
- **Sortimento e receita andam juntos:** as 3 lojas com mais itens distintos (54, 25 e 31) são também as 3 de maior receita.

## 11. Limitações e melhorias futuras

**Limitações**
- Escopo restrito a 2013 (blocos 0 a 11); tendências de 2014–2015 não são avaliadas.
- Valores em rublos (RUB), sem correção pela inflação nem conversão de moeda.
- Lojas com nomes muito parecidos na base original (por exemplo, a mesma loja com e sem o sufixo “фран”) têm `shop_id` diferentes e foram mantidas separadas: a unificação só ocorre para nomes idênticos.
- A base não informa o motivo das devoluções, então não é possível separar devolução de ajuste de estoque.

**Melhorias futuras**
- Carga incremental por `date_block_num`, em vez de recarga completa.
- Uso de `COPY` do PostgreSQL para acelerar a carga de grandes volumes.
- Testes automatizados de qualidade (contagens, nulos e integridade) a cada execução.
- Orquestração (Airflow/Prefect) e agendamento.
- Ampliar o escopo para todo o período e incluir previsão de vendas (objetivo original da competição).
