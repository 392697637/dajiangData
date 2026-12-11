"""天地图 POI 类型获取与入库。"""
import logging
import requests
from ..config import DATABASE_CONFIG, TIANDITU_CONFIG

logger = logging.getLogger('DATATIANDI')

_TIANDITU_POI_TYPES_FALLBACK = [
    {
        "code": "001",
        "name": "学校",
        "subtypes": [
            {"code": "001001", "name": "小学"},
            {"code": "001002", "name": "中学"},
            {"code": "001003", "name": "大学"},
            {"code": "001004", "name": "幼儿园"},
        ],
    },
    {
        "code": "002",
        "name": "医院",
        "subtypes": [
            {"code": "002001", "name": "综合医院"},
            {"code": "002002", "name": "专科医院"},
            {"code": "002003", "name": "诊所"},
            {"code": "002004", "name": "药店"},
        ],
    },
    {
        "code": "003",
        "name": "公园",
        "subtypes": [
            {"code": "003001", "name": "城市公园"},
            {"code": "003002", "name": "湿地公园"},
            {"code": "003003", "name": "森林公园"},
            {"code": "003004", "name": "植物园"},
        ],
    },
    {
        "code": "004",
        "name": "商场",
        "subtypes": [
            {"code": "004001", "name": "购物中心"},
            {"code": "004002", "name": "超市"},
            {"code": "004003", "name": "便利店"},
            {"code": "004004", "name": "专卖店"},
        ],
    },
    {
        "code": "005",
        "name": "酒店",
        "subtypes": [
            {"code": "005001", "name": "星级酒店"},
            {"code": "005002", "name": "经济型酒店"},
            {"code": "005003", "name": "民宿"},
            {"code": "005004", "name": "度假村"},
        ],
    },
    {
        "code": "006",
        "name": "餐厅",
        "subtypes": [
            {"code": "006001", "name": "中餐馆"},
            {"code": "006002", "name": "西餐厅"},
            {"code": "006003", "name": "快餐店"},
            {"code": "006004", "name": "咖啡厅"},
        ],
    },
    {
        "code": "007",
        "name": "银行",
        "subtypes": [
            {"code": "007001", "name": "商业银行"},
            {"code": "007002", "name": "ATM"},
            {"code": "007003", "name": "证券公司"},
            {"code": "007004", "name": "保险公司"},
        ],
    },
    {
        "code": "008",
        "name": "交通设施",
        "subtypes": [
            {"code": "008001", "name": "火车站"},
            {"code": "008002", "name": "地铁站"},
            {"code": "008003", "name": "机场"},
            {"code": "008004", "name": "公交站"},
        ],
    },
]


# 将天地图分类清单保存到指定的数据库表。
def _save_poi_types_to_db(types_data, provider, db_config, type_table):
    """
    将POI类型数据保存到数据库（覆盖写入，先删除旧表再重建）

    Args:
        types_data (dict): POI类型数据，需包含status和types字段
        provider (str): 数据源标识，如 'amap' 或 'tianditu'
        db_config (dict): 数据库配置字典
        type_table (str): 目标表名

    Returns:
        int: 成功入库的记录数，失败返回0
    """
    try:
        import psycopg2
        from psycopg2.extras import execute_values
    except ImportError:
        logger.error(
            "POI类型入库: 缺少psycopg2-binary依赖，请先安装: pip install psycopg2-binary"
        )
        return 0

    # 验证数据有效性
    if types_data.get("status") != "1":
        logger.error("POI类型入库: POI类型数据无效，无法入库")
        return 0

    types = types_data.get("types", [])
    if not types:
        logger.warning("POI类型入库: 没有POI类型数据需要入库")
        return 0

    try:
        # 建立数据库连接
        conn = psycopg2.connect(
            host=db_config.get("host"),
            port=db_config.get("port"),
            dbname=db_config.get("database"),
            user=db_config.get("user"),
            password=db_config.get("password"),
        )

        # 创建表（如果存在则删除重建）
        table_name = type_table
        drop_sql = f'DROP TABLE IF EXISTS "{table_name}" CASCADE;'
        create_table_sql = f'''
        CREATE TABLE "{table_name}" (
            id BIGSERIAL PRIMARY KEY,
            provider VARCHAR(32) NOT NULL,
            type_code VARCHAR(32) NOT NULL,
            type_name VARCHAR(128) NOT NULL,
            parent_code VARCHAR(32),
            level INT NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ DEFAULT now(),
            UNIQUE (provider, type_code)
        );
        CREATE INDEX "idx_{table_name}_provider" ON "{table_name}" (provider);
        CREATE INDEX "idx_{table_name}_type_code" ON "{table_name}" (type_code);
        '''

        with conn.cursor() as cur:
            cur.execute(drop_sql)
            cur.execute(create_table_sql)
        conn.commit()

        # 添加表注释和字段注释
        provider_name = '天地图'
        comment_sql = f'''
        COMMENT ON TABLE "{table_name}" IS 'POI类型表（{provider_name}）';
        COMMENT ON COLUMN "{table_name}".id IS '主键ID';
        COMMENT ON COLUMN "{table_name}".provider IS '数据源标识（amap/tianditu）';
        COMMENT ON COLUMN "{table_name}".type_code IS '类型编码';
        COMMENT ON COLUMN "{table_name}".type_name IS '类型名称';
        COMMENT ON COLUMN "{table_name}".parent_code IS '父类型编码（二级分类）';
        COMMENT ON COLUMN "{table_name}".level IS '层级（1=一级分类，2=二级分类）';
        COMMENT ON COLUMN "{table_name}".created_at IS '创建时间';
        '''
        with conn.cursor() as cur:
            cur.execute(comment_sql)
        conn.commit()

        logger.info(f"POI类型入库: 表 {table_name} 已创建（带注释）")

        # 准备插入数据
        rows = []
        for item in types:
            code = item.get("code", "")
            name = item.get("name", "")
            # 一级分类
            rows.append((provider, code, name, None, 1))

            # 二级分类
            subtypes = item.get("subtypes", [])
            for sub in subtypes:
                sub_code = sub.get("code", "")
                sub_name = sub.get("name", "")
                rows.append((provider, sub_code, sub_name, code, 2))

        # 批量插入数据
        insert_sql = f'''
            INSERT INTO "{table_name}" (provider, type_code, type_name, parent_code, level)
            VALUES %s
        '''

        with conn.cursor() as cur:
            execute_values(cur, insert_sql, rows)
        conn.commit()

        count = len(rows)
        logger.info(f"POI类型入库: 成功入库 {count} 条")
        logger.info(f"POI类型入库: 入库表: {table_name}")

        conn.close()
        return count
    except Exception as e:
        logger.error(f"POI类型入库: 入库失败: {str(e)}")
        return 0


# 打印分类清单摘要，并记录一级和二级分类。
def _print_poi_types(types_data, provider):
    """
    将POI类型列表输出到日志文件

    Args:
        types_data (dict): POI类型数据字典
        provider (str): 数据源名称，如 '高德' 或 '天地图'
    """
    logger.info(f"=== {provider} POI类型列表 ===")

    # 检查数据状态
    if types_data.get("status") != "1":
        logger.error(f"获取类型列表失败: {types_data.get('info', 'Unknown error')}")
        return

    # 获取类型列表
    types = types_data.get("types", [])
    if not types:
        logger.info("暂无POI类型数据")
        return

    # 将类型树写入日志
    for item in types:
        code = item.get("code", "")
        name = item.get("name", "")
        logger.info(f"[{code}] {name}")

        # 写入子类型
        subtypes = item.get("subtypes", [])
        if subtypes:
            for sub in subtypes:
                sub_code = sub.get("code", "")
                sub_name = sub.get("name", "")
                logger.info(f"  └── [{sub_code}] {sub_name}")
    logger.info(f"共 {len(types)} 个一级分类")


# 从数据库读取一级分类及其子分类。
def _read_types_from_db(db_config, table_name):
    import psycopg2
    from psycopg2 import sql

    conn = psycopg2.connect(**db_config)
    try:
        with conn.cursor() as cur:
            cur.execute(sql.SQL(
                'SELECT type_code, type_name FROM {} WHERE level = 1 ORDER BY type_code'
            ).format(sql.Identifier(table_name)))
            primary_types = cur.fetchall()
            types = []
            for code, name in primary_types:
                cur.execute(sql.SQL(
                    'SELECT type_code, type_name FROM {} WHERE parent_code = %s ORDER BY type_code'
                ).format(sql.Identifier(table_name)), (code,))
                types.append({
                    'code': code, 'name': name,
                    'subtypes': [{'code': c, 'name': n} for c, n in cur.fetchall()],
                })
            return types
    finally:
        conn.close()



# 优先读取数据库分类，查不到时返回本地备用清单。
def get_poi_types(db_config=None):
    try:
        types = _read_types_from_db(
            DATABASE_CONFIG if db_config is None else db_config,
            TIANDITU_CONFIG['type_table'],
        )
        if types:
            return {'status': '1', 'info': '从数据库读取', 'types': types}
    except Exception as exc:
        logger.warning('天地图类型表读取失败，使用本地备用数据: %s', exc)
    return {'status': '1', 'info': '使用本地备用数据', 'types': _TIANDITU_POI_TYPES_FALLBACK}
