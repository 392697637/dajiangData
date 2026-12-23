# PG 建筑提取：倾斜 DSM 反推建筑高度

本文件负责从项目建筑矢量和当前生效 DSM 反推建筑真实高度，落成成果表 `public.gis_tilt_building`，供前端渲染和建筑高度清单使用。SQL 全部在现有 `public` schema 和 `gis_buildings_<project_id>` 项目表上执行。

**核心原则**：不新建建筑主表，建筑面沿用 `gis_buildings_<project_id>`；高度只用当前 active DSM 减地面高程得到，不改 `gis_mark_buildings`，也不参与 `block_mask` 避障打标。

## 1. 前期准备

### 1.1 前置数据

1. **`gis_buildings_<project_id>`**
   - 要求：必须
   - 用途：提供建筑面 `geom` 和矢量标称高度 `height_nominal`
2. **`gis_dsm_<project_id>_active`**
   - 要求：必须
   - 用途：取屋顶海拔 `roof_z`，按项目当前生效 DSM 计算
3. **地面高程**
   - 要求：推荐
   - 用途：优先项目 `gis_dtm_<project_id>_active`，缺失时由 `public.gis_dem_henan` 兜底，统一走 `gis_ground_z()` 取地面海拔 `ground_z`

### 1.2 相关对象

| 对象 | 类型 | 位置 |
| --- | --- | --- |
| `gis_tilt_building` | 成果表 | [倾斜建表.sql#L47](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/函数/倾斜建表.sql#L47) |
| `gis_building_height_report` | 函数：建筑高度报表 | [倾斜函数.sql#L428](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/函数/倾斜函数.sql#L428) |
| `gis_tilt_building_refresh` | 函数：建筑面 + 高度写成果表 | [倾斜函数.sql#L503](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/函数/倾斜函数.sql#L503) |
| `gis_ground_z` | 函数：统一地面高程入口 | [倾斜函数.sql#L375](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/函数/倾斜函数.sql#L375) |
| 文字说明 | 现状与调用示例 | [PG操作.md#L870-L914](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/PG操作.md#L870-L914) |

## 2. 文件分工

- 建表 DDL 写入 [PG建筑提取.sql](./PG建筑提取.sql)，本文件只写说明和调用方式。
- 高度反推、成果刷新类函数也写入 [PG建筑提取.sql](./PG建筑提取.sql)，按依赖顺序排列，函数定义前先用 `gis_drop_function` 清理。
- 与 DSM/DTM 入库切换相关的操作仍留在 [PG操作.md](../PG操作.md)，本文件不重复。

## 3. 编写约定

- 所有表名带 schema 前缀 `public.`，项目表统一用 `<project_id>`（32 位十六进制）拼接。
- 高度统一为海拔（椭球高），字段语义：`ground_z` 地面海拔、`roof_z` 屋顶海拔、`height_real = roof_z - ground_z`。
- 建筑提取结果只做展示和报表，不写 `block_mask`；避障由 DSM 障碍位负责，见 [PG三维网格规划.md](../三维网格规划/PG三维网格规划.md)。

## 4. 提取路线与能力边界

| 路线 | 输入 | 产出 | 能力边界 |
| --- | --- | --- | --- |
| DSM 默认路线 | `gis_dsm_/gis_dtm_<project_id>_active` | 全域建筑、树冠、地表构筑物轮廓 + 真实高度 | 生产主路线，覆盖整片障碍场 |
| DOM 核验路线 | 正射 GeoTIFF | 二维轮廓、类别、核验状态 | 不能从像元颜色得到高度，`height`、`bottom_h`、`top_h` 保持空 |
| 点云补强路线 | LAS/LAZ | 杆塔、电线、稀疏树冠的局部精细障碍 | 默认不落库，派生 DSM 后回到默认路线，或按来源标记为补强层 |
| 倾斜模型路线 | OBJ/3D Tiles | 白膜、近似体、立面核验 | 只做三维展示与人工确认，不能替代 DSM 障碍场 |

- 路线汇合后仍以 DSM 为高度唯一来源；DOM 轮廓与 DSM 候选不一致时两套几何并存进入人工核验，不用 DOM 轮廓覆盖 DSM 结果。
- 未检出不能当作不存在：稀疏点区、遮挡地面、DSM 平滑后的细电线要输出为未知，不能判为无障碍。

## 5. 参数与阈值规则

1. **差分前置条件**：`gis_dsm_<project_id>_active` 与 `gis_dtm_<project_id>_active` 必须同 CRS、同像元大小、同栅格原点、同范围和同 NoData 规则，否则差分结果整片为无效值。
2. **高度阈值**：`nDSM > 1.5 m` 只作为试验起点，按测区、相机 GSD、点云密度和目标类型配置，参数随任务记录，不跨项目复用。
3. **最小面积**：`10 m²` 同为试验起点；杆塔、路灯、电线等小目标单独配置最小面积或点数规则，不能统一按建筑面积过滤。
4. **高度回采**：二值掩膜值 `1` 不是高度，必须回到 DSM/DTM/nDSM 或点云统计 `top_h`、`bottom_h`，再算 `height = roof_z - ground_z`。
5. **地面缺失**：地面高程无有效支撑的区域保留 NoData，标记为未知，不按 0 或插值结果直接填充。
6. **类别初判**：`height > 15` 且面积 `> 100 m²` 判建筑、`height > 15` 判杆塔、`height > 3` 判高障碍，仅作候选标签，须 DOM、点云或人工抽样复核后才作为成果。
7. **高度缺失**：无可靠来源的高度保持 `NULL`，不填 0，也不进入三维净空结论。

## 6. 成果核验与验收

1. 空几何、负高度、`top_z < ground_z` 和异常高程先剔除，再写成果表。
2. 抽样核验重点：建筑密集区、树冠遮挡地面、NoData 洞、稀疏点区、细小障碍。
3. 统计对象数量、类别占比、投影面积、高度分布和高度缺失率，面积计算使用米制投影。
4. 复飞更新按项目与架次重算，保留采集时间以便新旧成果对比；历史成果不原地覆盖。
