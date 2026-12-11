"""高德 POI 类型获取与入库。"""
import logging
import requests
from ..config import DATABASE_CONFIG, AMAP_CONFIG

logger = logging.getLogger('DATAGAODE')

_AMAP_POI_TYPES_FALLBACK = [
    {
        "code": "110000",
        "name": "交通设施服务",
        "subtypes": [
            {"code": "110100", "name": "铁路与地铁"},
            {"code": "110200", "name": "道路附属设施"},
            {"code": "110300", "name": "机场"},
            {"code": "110400", "name": "港口码头"},
            {"code": "110500", "name": "停车场"},
            {"code": "110600", "name": "加油站"},
        ],
    },
    {
        "code": "120000",
        "name": "金融保险服务",
        "subtypes": [
            {"code": "120100", "name": "银行"},
            {"code": "120200", "name": "ATM"},
            {"code": "120300", "name": "保险公司"},
            {"code": "120400", "name": "证券公司"},
        ],
    },
    {
        "code": "130000",
        "name": "科教文化服务",
        "subtypes": [
            {"code": "130100", "name": "高等院校"},
            {"code": "130200", "name": "中小学校"},
            {"code": "130300", "name": "幼儿园"},
            {"code": "130400", "name": "图书馆"},
            {"code": "130500", "name": "博物馆"},
            {"code": "130600", "name": "科技馆"},
        ],
    },
    {
        "code": "140000",
        "name": "体育休闲服务",
        "subtypes": [
            {"code": "140100", "name": "体育场馆"},
            {"code": "140200", "name": "运动健身"},
            {"code": "140300", "name": "公园广场"},
            {"code": "140400", "name": "旅游景点"},
        ],
    },
    {
        "code": "150000",
        "name": "医疗保健服务",
        "subtypes": [
            {"code": "150100", "name": "综合医院"},
            {"code": "150200", "name": "专科医院"},
            {"code": "150300", "name": "诊所"},
            {"code": "150400", "name": "药店"},
        ],
    },
    {
        "code": "160000",
        "name": "住宿服务",
        "subtypes": [
            {"code": "160100", "name": "星级酒店"},
            {"code": "160200", "name": "经济型酒店"},
            {"code": "160300", "name": "民宿客栈"},
            {"code": "160400", "name": "度假村"},
        ],
    },
    {
        "code": "170000",
        "name": "餐饮服务",
        "subtypes": [
            {"code": "170100", "name": "中餐馆"},
            {"code": "170200", "name": "西餐厅"},
            {"code": "170300", "name": "快餐店"},
            {"code": "170400", "name": "咖啡厅"},
            {"code": "170500", "name": "茶馆"},
        ],
    },
    {
        "code": "180000",
        "name": "购物服务",
        "subtypes": [
            {"code": "180100", "name": "商场"},
            {"code": "180200", "name": "超市"},
            {"code": "180300", "name": "便利店"},
            {"code": "180400", "name": "专卖店"},
            {"code": "180500", "name": "农贸市场"},
        ],
    },
    {
        "code": "200000",
        "name": "商务住宅",
        "subtypes": [
            {"code": "200100", "name": "写字楼"},
            {"code": "200200", "name": "住宅区"},
            {"code": "200300", "name": "公寓"},
        ],
    },
    {
        "code": "210000",
        "name": "地名地址信息",
        "subtypes": [
            {"code": "210100", "name": "行政区域"},
            {"code": "210200", "name": "道路"},
            {"code": "210300", "name": "门牌号"},
            {"code": "210400", "name": "村庄"},
        ],
    },
    {
        "code": "220000",
        "name": "公共设施",
        "subtypes": [
            {"code": "220100", "name": "公共厕所"},
            {"code": "220200", "name": "垃圾站"},
            {"code": "220300", "name": "邮政电信"},
            {"code": "220400", "name": "电力设施"},
        ],
    },
    {
        "code": "230000",
        "name": "行政区域",
        "subtypes": [
            {"code": "230100", "name": "省级行政区"},
            {"code": "230200", "name": "地级行政区"},
            {"code": "230300", "name": "县级行政区"},
            {"code": "230400", "name": "乡级行政区"},
        ],
    },
    {
        "code": "970000",
        "name": "风景名胜",
        "subtypes": [
            {"code": "970100", "name": "自然景观"},
            {"code": "970200", "name": "人文古迹"},
            {"code": "970300", "name": "城市公园"},
            {"code": "970400", "name": "旅游度假区"},
        ],
    },
    {
        "code": "980000",
        "name": "商务大厦",
        "subtypes": [
            {"code": "980100", "name": "商务办公楼"},
            {"code": "980200", "name": "商业中心"},
            {"code": "980300", "name": "产业园区"},
        ],
    },
]


# 请求在线分类清单，失败时使用本地备用分类。
def _fetch_amap_poi_types_from_api(api_key):
    """
    从高德API获取POI类型列表（备用方法），失败时返回本地备用数据

    Args:
        api_key (str): 高德API Key

    Returns:
        dict: 返回POI类型数据结构
    """
    url = "https://restapi.amap.com/v3/assistantimetypes"
    params = {"key": api_key, "output": "json"}

    try:
        resp = requests.get(url, params=params, verify=False, timeout=10)
        data = resp.json()

        if data.get("status") == "1" and data.get("types"):
            logger.info("获取POI类型: 从高德API获取成功")
            return data
        else:
            logger.warning("获取POI类型: 高德API返回数据异常，使用本地备用数据")
            return {
                "status": "1",
                "info": "使用本地备用数据",
                "types": _AMAP_POI_TYPES_FALLBACK,
            }
    except Exception as e:
        logger.error(f"获取POI类型: 调用高德API失败: {str(e)}")
        logger.info("获取POI类型: 使用本地备用数据")
        return {
            "status": "1",
            "info": "使用本地备用数据",
            "types": _AMAP_POI_TYPES_FALLBACK,
        }


# 写入指定平台的分级 POI 分类清单。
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
        provider_name = '高德'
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


# 输出分类清单及来源。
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


# 读取数据库中的分类编码，并按层级组织结果。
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



# 根据可用配置从高德接口、数据库或本地备用数据读取分类。
def get_poi_types(db_config=None, api_key=None):
    if api_key:
        return _fetch_amap_poi_types_from_api(api_key)
    try:
        types = _read_types_from_db(
            DATABASE_CONFIG if db_config is None else db_config,
            AMAP_CONFIG['type_table'],
        )
        if types:
            return {'status': '1', 'info': '从数据库读取', 'types': types}
    except Exception as exc:
        logger.warning('高德类型表读取失败，使用本地备用数据: %s', exc)
    return {'status': '1', 'info': '使用本地备用数据', 'types': _AMAP_POI_TYPES_FALLBACK}
