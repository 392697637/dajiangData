# 数据库同步说明

**整理日期** 2026-12-29

## 1. 项目简介

本工具用于在两个 PostgreSQL 数据库之间同步表、函数和视图，可按 Schema 或对象名称选择同步范围。

可按配置在源库与目标库之间同步表结构和数据、函数定义和视图定义。支持按 Schema 或对象名称缩小范围，并在同步前列出对象清单。

## 2. 环境要求

- Python 3.10 或更高版本，以及可用的 pip。
- 可连接 PostgreSQL 源库和目标库。目标库需要提前创建。
- 同步表需要 PostgreSQL 客户端工具 `pg_dump` 和 `psql`。同步 PostGIS 表时，目标库需启用 PostGIS。

系统会从 `PATH` 查找客户端工具。也可用系统环境变量 `PG_DUMP_BIN` 和 `PSQL_BIN` 指定路径，或在 `config.py` 中配置。

```python
PG_DUMP_BIN = r"C:\Program Files\PostgreSQL\17\bin\pg_dump.exe"
PSQL_BIN = r"C:\Program Files\PostgreSQL\17\bin\psql.exe"
```

## 3. 安装

以下 PowerShell 命令从仓库根目录执行。

```powershell
# 进入数据库同步项目目录
cd DATA/31数据库同步

# 在项目目录下创建独立的 Python 虚拟环境
python -m venv .venv

# 在当前 PowerShell 会话中启用虚拟环境
.\.venv\Scripts\Activate.ps1

# 以可编辑模式安装项目及其依赖，并注册 dbsync 命令
python -m pip install -e .
```

## 4. 目录说明与项目架构

源码包位于 `src/dbsync/`，安装后的 `dbsync` 命令由 `pyproject.toml` 指向 `dbsync.main:main`。

```text
31数据库同步/                              # PostgreSQL 数据库同步项目根目录
├── .gitignore                      # 忽略本机配置、虚拟环境、日志和构建产物
├── pyproject.toml                  # 定义项目元数据、打包规则和启动入口
├── requirements.txt                # 列出可通过 pip 安装的运行依赖
├── README.md                       # 记录项目架构、安装和使用方法
├── .env                            # 源库和目标库的本机连接
├── src/                            # 存放项目源码包
│   └── dbsync/                     # Python 导入的 dbsync 包
│       ├── __init__.py             # 标记可导入的项目包
│       ├── main.py                 # 解析参数，列出对象或执行同步
│       ├── config.py               # 加载两端数据库连接和默认同步清单
│       └── core/                   # 数据库对象查询、导出和同步逻辑
│           ├── __init__.py         # 标记可导入的业务子包
│           └── dbsync.py           # 同步表结构与数据、函数定义和视图定义
├── tests/                          # 存放自动化测试
│   └── test_dbsync_cli.py          # 验证帮助输出和对象类型筛选参数
├── data/                           # 存放静态样例数据，按需使用
└── logs/                           # 保存对象清单、同步进度和错误记录
```

| 文件 | 说明 |
|------|------|
| [config.py](src/dbsync/config.py) | 配置数据库连接和同步对象 |
| [main.py](src/dbsync/main.py) | 数据库同步的命令行入口 |
| [core/dbsync.py](src/dbsync/core/dbsync.py) | 表、函数和视图的同步逻辑 |
| [requirements.txt](requirements.txt) | 运行依赖安装清单，可用 `python -m pip install -r requirements.txt` 单独安装 |
| [pyproject.toml](pyproject.toml) | 项目定义、打包规范和启动入口 |

### 同步原理

本同步工具不是简单地把数据 `SELECT` 出来再 `INSERT` 到目标库，而是按 PostgreSQL 对象类型分开处理。这样可以保证表结构、约束、索引、空间字段、函数定义和视图定义尽量保持和源库一致。

同步入口位于 `src/dbsync/main.py`。

核心配置文件是：

```text
DATA/31数据库同步/src/dbsync/config.py
```

核心同步逻辑文件是：

```text
DATA/31数据库同步/src/dbsync/core/dbsync.py
```

执行顺序如下：

```text
读取 DATA/31数据库同步/src/dbsync/config.py 配置
    ↓
连接已配置的源库
    ↓
连接已配置的目标库
    ↓
解析需要同步的表、函数、视图
    ↓
按顺序同步：表 -> 函数 -> 视图
    ↓
写入 DATA/31数据库同步/logs/dbsync_YYYYMMDD.log 传输日志
```

#### 1. 配置解析原理

`DATA/31数据库同步/src/dbsync/config.py` 中有三类同步配置：

```python
SYNC_TABLES = []
SYNC_FUNCTIONS = []
SYNC_VIEWS = []
```

每个配置项有两种工作方式。

第一种：手动指定对象。

```python
SYNC_TABLES = [
    "public.bo_electric_fence",
    "public.bo_ground_ele",
]
```

这种情况下只同步配置里的对象。

第二种：配置为空。

```python
SYNC_TABLES = []
```

这种情况下程序会扫描 `SYNC_SCHEMAS` 下的全部普通表：

```python
SYNC_SCHEMAS = [
    "public",
]
```

函数和视图也是同样逻辑：

- `SYNC_FUNCTIONS = []` 表示扫描 schema 下全部普通函数。
- `SYNC_VIEWS = []` 表示扫描 schema 下全部普通视图。

#### 2. 表同步原理

表同步使用 PostgreSQL 官方工具：

```text
pg_dump
psql
```

程序内部相当于执行：

```text
pg_dump 源库 --table public.xxx
    |
psql 目标库
```

也就是把源库指定表的结构和数据导出，然后直接导入到目标库。

这种方式的好处是：不用手写建表 SQL，PostgreSQL 会把表相关对象一起导出来。

表同步会保留：

- 表结构
- 字段类型
- `geometry` / `geography` 空间字段
- 主键
- 唯一约束
- 外键
- 默认值
- 普通索引
- PostGIS 空间索引，例如 `GIST`
- 触发器
- 表注释
- 字段注释
- 表数据

所以如果源库表里有主键和空间索引，目标库同步后也应该有对应主键和空间索引。

#### 3. 表删除和重建原理

默认情况下，同步表之前会先判断目标库是否已经存在同名表。

判断 SQL 逻辑是查询：

```sql
information_schema.tables
```

如果目标表存在，程序执行：

```sql
DROP TABLE "schema"."table" CASCADE;
```

然后再用 `pg_dump` 导出的内容重建表并导入数据。

如果目标表不存在，则跳过删除，直接创建并导入。

日志里会看到类似：

```text
Target table does not exist, skip drop: public.bo_electric_fence
[TABLE] Start sync: public.bo_electric_fence
[TABLE] Success: public.bo_electric_fence, elapsed=1.23s
```

注意：`--no-clean` 不删除目标表。如果目标表已经存在且结构冲突，导入可能失败。

#### 4. 函数同步原理

函数同步不走 `pg_dump --table`，而是直接从 PostgreSQL 系统表读取函数定义。

程序查询：

```sql
pg_proc
pg_namespace
pg_get_function_identity_arguments(...)
pg_get_functiondef(...)
```

其中：

- `pg_proc` 保存函数元信息。
- `pg_namespace` 保存 schema 信息。
- `pg_get_function_identity_arguments` 获取函数参数签名。
- `pg_get_functiondef` 获取完整的 `CREATE OR REPLACE FUNCTION` 定义。

函数支持重载，所以同步函数时要注意参数签名。

例如：

```python
SYNC_FUNCTIONS = [
    "public.fn_check_fence(integer, text)",
]
```

只同步这个参数签名的函数。

如果写成：

```python
SYNC_FUNCTIONS = [
    "public.fn_check_fence",
]
```

则同步这个名字下的全部重载函数。

同步前会先判断目标库是否存在同签名函数。存在时执行：

```sql
DROP FUNCTION "schema"."function"(args) CASCADE;
```

然后执行源库里的函数定义：

```sql
CREATE OR REPLACE FUNCTION ...
```

#### 5. 视图同步原理

视图同步通过 PostgreSQL 视图元数据读取定义。

程序查询：

```sql
information_schema.views
```

读取字段：

```sql
view_definition
```

同步前会先判断目标库是否存在同名视图。存在时执行：

```sql
DROP VIEW "schema"."view" CASCADE;
```

然后按源库定义重新创建：

```sql
CREATE VIEW "schema"."view" AS
...
```

视图依赖表和函数，所以建议先同步表和函数，再同步视图。

默认 `--only all` 的执行顺序就是：

```text
表 -> 函数 -> 视图
```

#### 6. list 模式原理

只要命令中带了 `--list-tables`、`--list-functions` 或 `--list-views`，程序就会在打印清单后退出。

日志里会出现：

```text
List mode only: no objects will be synced to target database.
Database sync list command finished without transfer
```

这是清单模式的结束日志。

#### 7. 传输日志原理

每次执行 `DATA/31数据库同步/src/dbsync/main.py` 都会创建或追加当天日志：

```text
DATA/31数据库同步/logs/dbsync_YYYYMMDD.log
```

日志记录内容包括：

- 同步开始时间
- 源库地址
- 目标库地址
- 同步模式
- 表数量
- 函数数量
- 视图数量
- 每个对象是否开始同步
- 目标对象是否存在
- 是否执行删除
- 每个对象是否成功
- 每个对象耗时
- 总耗时
- 失败异常

真正发生同步时，日志中应该能看到：

```text
[TABLE] Start sync: public.xxx
[TABLE] Success: public.xxx, elapsed=...
```

如果只看到：

```text
Table list item: public.xxx
Database sync list command finished without transfer
```

说明没有同步，只是列出了表。

#### 8. 常见情况说明

目标库缺少预期的表或数据时，先检查同步日志。

如果日志中出现：

```text
Database sync list command finished
```

或：

```text
List mode only: no objects will be synced to target database.
```

说明执行的是查看清单命令，不是同步命令。

根据需要选择同步表或全部对象。[调用示例](#调用示例)

如果同步 PostGIS 空间表，目标库需要先安装 PostGIS 扩展：

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
```

否则空间字段或空间索引恢复时可能失败。

## 5. .env 配置项说明

在项目根目录的 `.env` 中按 `变量名=值` 格式填写两端数据库连接。系统环境变量优先于 `.env`，其后使用代码默认值。Git 忽略 `.env`。

| 源库变量 | 目标库变量 | 用途 |
|---|---|---|
| `SYNC_SOURCE_HOST` | `SYNC_TARGET_HOST` | 数据库主机 |
| `SYNC_SOURCE_PORT` | `SYNC_TARGET_PORT` | 数据库端口 |
| `SYNC_SOURCE_DB` | `SYNC_TARGET_DB` | 数据库名称 |
| `SYNC_SOURCE_USER` | `SYNC_TARGET_USER` | 数据库用户名 |
| `SYNC_SOURCE_PASSWORD` | `SYNC_TARGET_PASSWORD` | 数据库密码 |

```dotenv
SYNC_SOURCE_HOST=source-db
SYNC_SOURCE_PORT=5432
SYNC_SOURCE_DB=source_database
SYNC_SOURCE_USER=postgres
SYNC_SOURCE_PASSWORD="源库密码"

SYNC_TARGET_HOST=target-db
SYNC_TARGET_PORT=5432
SYNC_TARGET_DB=target_database
SYNC_TARGET_USER=postgres
SYNC_TARGET_PASSWORD="目标库密码"
```

### Schema 配置

当表、函数或视图配置为空时，会扫描 `SYNC_SCHEMAS` 下的全部对应对象：

```python
SYNC_SCHEMAS = [
    "public",
]
```

### 表同步

表配置项：

```python
SYNC_TABLES = [
    "public.jc_sheng",
    "public.jc_shi",
]
```

如果 `SYNC_TABLES = []`，则同步 `SYNC_SCHEMAS` 下全部普通表。

表同步使用 `pg_dump --table`，不是手写建表 SQL，因此会保留：

- 主键
- 唯一约束
- 外键
- 普通索引
- PostGIS 空间索引，例如 `GIST`
- 字段类型，包括 `geometry`
- 默认值
- 触发器
- 表注释
- 字段注释

默认同步表时会先判断目标库同名表是否存在。存在时删除，再重建并导入数据；不存在时跳过删除：

```text
SELECT EXISTS (...)
DROP TABLE ... CASCADE
```

如果不想删除目标表，可加 `--no-clean`。

### 函数同步

函数配置项：

```python
SYNC_FUNCTIONS = [
    "public.fn_name",
    "public.fn_name(integer, text)",
]
```

说明：

- `public.fn_name` 会同步该函数名下的全部重载函数。
- `public.fn_name(integer, text)` 只同步指定参数签名的函数。
- 如果 `SYNC_FUNCTIONS = []`，则同步 `SYNC_SCHEMAS` 下全部普通函数。

函数同步会先判断目标库对应签名函数是否存在。存在时删除，再写入源库函数定义；不存在时直接创建：

```text
SELECT EXISTS (...)
DROP FUNCTION ... CASCADE
CREATE OR REPLACE FUNCTION ...
```

### 视图同步

视图配置项：

```python
SYNC_VIEWS = [
    "public.vw_name",
]
```

如果 `SYNC_VIEWS = []`，则同步 `SYNC_SCHEMAS` 下全部普通视图。

视图同步会先判断目标库对应视图是否存在。存在时删除，再按源库定义重建；不存在时直接创建：

```text
SELECT EXISTS (...)
DROP VIEW ... CASCADE
CREATE VIEW ...
```

注意：视图依赖的表或函数需要先存在。通常建议执行顺序为：

```text
表 -> 函数 -> 视图
```

## 6. 运行示例

### 传输日志

每次执行 `DATA/31数据库同步/src/dbsync/main.py` 都会写入传输日志：

```text
DATA/31数据库同步/logs/dbsync_YYYYMMDD.log
```

日志会记录：

- 源库和目标库
- 同步模式
- 表、函数、视图数量
- 每个对象的开始同步时间
- 目标对象是否存在、是否删除
- 每个对象同步成功或失败
- 每个对象耗时
- 总耗时
- 失败异常信息

控制台会同步输出关键进度，日志文件会保留完整传输记录。

### 注意事项

- 目标库必须已经存在。
- 表同步默认会删除目标库同名表，请确认目标库数据可以被覆盖。
- 视图依赖的表和函数应先同步。
- 函数同步使用 `CASCADE` 删除旧函数，依赖该函数的视图可能会被删除，因此建议最后再同步视图。
- 如果同步 PostGIS 表，目标库需要已经安装 PostGIS 扩展。

### 调用示例

进入本项目目录，安装项目后使用以下命令。

#### 查看参数

```powershell
dbsync --help
```

#### 查看同步对象

```powershell
dbsync --list-tables
dbsync --list-functions
dbsync --list-views
```

#### 同步全部对象

以下两种写法均会同步全部对象，任选一种执行。

```powershell
dbsync --only all
```

```powershell
dbsync
```

#### 只同步表

```powershell
dbsync --only tables
```

#### 同步表时跳过目标表删除

```powershell
dbsync --only tables --no-clean
```

#### 只同步函数

```powershell
dbsync --only functions
```

#### 只同步视图

```powershell
dbsync --only views
```

#### 临时指定表

```powershell
dbsync --only tables --tables public.jc_sheng public.jc_shi
```

#### 临时指定函数

```powershell
dbsync --only functions --functions public.fn_name
```

#### 临时指定视图

```powershell
dbsync --only views --views public.vw_name
```

## 7. 测试命令

在项目根目录安装测试依赖并运行 pytest。

```powershell
# 以可编辑模式安装项目，并安装 test 依赖组中的 pytest
python -m pip install -e ".[test]"

# 使用当前 Python 环境运行 tests/ 目录中的测试
python -m pytest
```
