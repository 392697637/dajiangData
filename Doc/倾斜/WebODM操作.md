# WebODM 操作文件：大疆倾斜摄影成果生产

本文件只负责 WebODM 环节。目标是得到可以交给 PostgreSQL/PostGIS 的 DSM、点云和倾斜模型，并把任务状态、成果路径和校验信息传给当前后端。

## 目录

- [1. 当前工程的对接位置](#1-当前工程的对接位置)
- [2. 航片整理](#2-航片整理)
- [3. WebODM 任务操作](#3-webodm-任务操作)
  - [3.1 推荐初始参数](#31-推荐初始参数)
  - [3.2 本项目推荐的倾斜摄影参数](#32-本项目推荐的倾斜摄影参数)
    - [3.2.1 参数分组说明](#321-参数分组说明)
    - [3.2.2 三套预设参数数值](#322-三套预设参数数值)
  - [3.3 不能同时作为生产预设的选项](#33-不能同时作为生产预设的选项)
- [4. WebODM 设置](#4-webodm-设置)
  - [4.1 WebODM 参数（WebODM 4.1.1 项目推荐值）](#41-webodm-参数webodm-411-项目推荐值)
- [5. WebODM 完成后下载/导出的数据](#5-webodm-完成后下载导出的数据)
  - [5.1 目录归档标准](#51-目录归档标准)
  - [5.2 导出后的文件检查](#52-导出后的文件检查)
  - [5.3 导出文件与 PG/前端的关系](#53-导出文件与-pg前端的关系)
- [6. 数据分析所需](#6-数据分析所需)
  - [6.1 倾斜摄影模型](#61-倾斜摄影模型)
    - [WebODM 设置](#webodm-设置)
    - [PG 所需数据](#pg-所需数据)
    - [前后端所需数据](#前后端所需数据)
    - [成果缺失补救](#成果缺失补救)
  - [6.2 正射影像](#62-正射影像)
    - [PG 所需数据](#pg-所需数据-1)
    - [前后端所需数据](#前后端所需数据-1)
    - [WebODM 设置](#webodm-设置-1)
    - [成果缺失补救](#成果缺失补救-1)
  - [6.3 点云](#63-点云)
    - [PG 所需数据](#pg-所需数据-2)
    - [前后端所需数据](#前后端所需数据-2)
    - [WebODM 设置](#webodm-设置-2)
    - [成果缺失补救](#成果缺失补救-2)
  - [6.4 所有资产压缩包内容](#64-所有资产压缩包内容)
  - [6.5 倾斜 3D Tiles 数据处理加载](#65-倾斜-3d-tiles-数据处理加载)
    - [6.5.1 产出位置与下载项](#651-产出位置与下载项)
    - [WebODM 设置](#webodm-设置-3)
    - [6.5.2 数据处理五步](#652-数据处理五步)
    - [6.5.3 Cesium 加载](#653-cesium-加载)
    - [6.5.4 常见故障](#654-常见故障)
- [7. 其他延伸用途](#7-其他延伸用途)
  - [7.1 WebODM 直接产出、未单独展开的成果](#71-webodm-直接产出未单独展开的成果)
  - [7.2 WebODM 之外的延伸分析（QGIS/PDAL/自研脚本）](#72-webodm-之外的延伸分析qgispdal自研脚本)
  - [7.3 落地优先级](#73-落地优先级)
- [8. WebODM 4.1.1 使用教程](#8-webodm-411-使用教程)
  - [8.1 新建任务](#81-新建任务)
  - [8.2 参数设置](#82-参数设置)
  - [8.3 运行与监控](#83-运行与监控)
  - [8.4 重启（rerun）](#84-重启rerun)
  - [8.5 常见故障案例](#85-常见故障案例)
  - [8.6 下载与验收](#86-下载与验收)

## 1. 当前工程的对接位置

当前项目已经有以下 WebODM 接口和前端入口：

| 工程位置 | 作用 |
| --- | --- |
| `backend/api/webodm.py` | 登录 WebODM、创建项目/任务、上传图片、设置参数、启动处理、查询状态 |
| `backend/schemas/webodm.py` | WebODM 请求参数模型 |
| `frontend/src/App.vue` | WebODM 地址、账号、密码、成果选项和提交进度界面 |
| `POST /api/dji/webodm/submit` | 将当前 DJI 任务图片提交到 WebODM |
| `GET /api/dji/webodm/task/{task_id}` | 查询 WebODM 任务详情 |
| `GET /api/dji/webodm/task/{task_id}/progress` | 查询 WebODM 任务进度 |

前端当前默认使用 `http://localhost:8000`，Vite 将 `/api` 代理到 `http://localhost:8072`；WebODM、后端和前端的地址要分别配置，不能把 WebODM 地址误填成后端地址。

## 2. 航片整理

每架次建立独立目录，原始影像不覆盖：

```text
D:\uav-projects\project-001\mission-20261120-001\
  images\       # 大疆 JPG/RAW，保留 EXIF
  gcp\          # 可选像控点文件
  webodm\       # WebODM 下载成果
  report\       # 报告和日志
  manifest.json  # 批次元数据
```

`manifest.json` 建议包含：

```json
{
  "missionId": "mission-20261120-001",
  "projectId": "project-001",
  "captureTime": "2026-11-20T08:30:00+08:00",
  "imageDir": "D:/uav-projects/project-001/mission-20261120-001/images",
  "footprint": null,
  "sourceSrid": 32649,
  "verticalDatum": "UNKNOWN",
  "camera": "DJI oblique camera",
  "notes": "building inspection"
}
```

航飞前检查航向重叠度、旁向重叠度、建筑立面覆盖、RTK/PPK 状态和拍摄时间。建筑密集区不能只有屋顶影像，立面覆盖不足时 WebODM 可能生成空洞或错误拉伸。

## 3. WebODM 任务操作

1. 打开 WebODM，创建项目 `project-001`。
2. 创建任务，上传一个架次的全部下视和倾斜影像。
3. 检查照片数量、GPS/RTK 信息和覆盖范围。
4. 有像控点时上传 GCP；无可靠坐标时先补齐定位资料，不能仅选择 EPSG 代替真实定位。
5. 选择 DSM、DTM、点云和纹理模型输出；正射影像需开启，用作人工核验底图。
6. 设置处理参数并启动任务。
7. 记录 WebODM 项目 ID、任务 ID、参数 JSON、WebODM/NodeODM 版本和处理节点。

### 3.1 推荐初始参数

| 参数 | 初始值 | 说明 |
| --- | --- | --- |
| 航向重叠度 | ≥80% | 建筑立面复杂区域需要复核 |
| 旁向重叠度 | ≥60% | 倾斜摄影按实际覆盖提高 |
| DSM 分辨率 | 1～2 m（精细区）/5 m（大范围） | 不能小于有效 GSD 能表达的细节 |
| 点云质量 | medium（见 4.1） | 受内存和 GPU 影响 |
| 纹理模型 | 开启 | 用于 Cesium 倾斜模型展示 |
| GPU | 有则开启 | 记录节点硬件 |

参数不是固定标准。每次任务必须保存实际值，后续障碍物和网格版本要引用这些参数。

### 3.2 本项目推荐的倾斜摄影参数

本项目参数可以作为“模型 + DSM + 点云 + 3D Tiles”的基线，但有三个选项需要先调整：

1. `skip-3dmodel` 必须保持未勾选。它与 `use-3dmesh` 启用、`3d-tiles` 启用冲突，开启后可能没有可供 Cesium 加载的纹理模型。
2. `skip-orthophoto` 建议关闭。虽然正射不是规划核心，但正射影像用于 QGIS 核验、成果复盘和下载菜单中的正射瓦片。
3. `skip-report` 建议关闭。质量报告是 PG 入库前检查和任务审计的依据。

下面的参数表只保留“参数、默认值、作用/注意”。

#### 3.2.1 参数分组说明

##### 输出成果和三维模型

这组参数决定最终生成哪些成果：3D Tiles、纹理模型、DSM/DTM、正射影像。取值见 4.1 WebODM 参数表，这里只讲分组逻辑和坑点：

- `skip-3dmodel` 必须关闭——它与 `use-3dmesh`、`3d-tiles` 冲突，开启后没有可供 Cesium 加载的模型；
- `dem-resolution` 建筑精细避障取 1～2 m，粗网格取 5 m，不能小于有效 GSD；
- `texturing-skip-global-seam-leveling` 关闭以避免纹理接缝，`texturing-keep-unseen-faces` 开启便于三维复盘。

##### 点云和地面分类

这组参数控制点云质量和地面分类：

- `pc-quality` 取 medium（见 4.1），影响 DSM 边缘和细小障碍；
- `pc-classify` 开启生成地面/非地面分类，是 DTM 生成前提；
- `pc-skip-geometric` 关闭以保精度；
- `smrf-*` 四个参数是地面滤波核心，默认 1.25 / 0.15 / 0.5 / 18。

##### 空三和相机匹配

这组参数控制空三质量和相机处理：

- `feature-quality` 取 high，`feature-type=dspsift`、`matcher-type=auto`（见 4.1 可选值）；
- `min-num-features` 建筑纹理少时提高到 16000；
- `force-gps` 仅可靠 RTK 时开启，普通 GPS 开启会把误差坐标带进空三；
- `rolling-shutter` 没有真实读出时间时关闭，否则无校正意义；
- `use-fixed-camera-params` 无标定文件时关闭。

##### 性能、分块和后处理

这组参数控制运行资源和分块策略：

- `max-concurrency` 取 28（见 4.1），过大需确认内存和 NodeODM 能力；
- `split` 默认 999999（不拆分，见 4.1），超大区域才按需拆 2000～5000；
- `end-with=odm_postprocess` 完成后处理成果。

##### 边界和视频参数

这组参数控制测区边界和视频任务：

- `boundary` 有固定测区时上传 GeoJSON，无文件时由 `auto-boundary` 自动计算；
- `crop=3` 需检查是否误裁建筑；
- `video-limit`、`video-resolution` 静态航片不使用。

### 3.2.2 三套预设参数数值

下表三列为项目场景化预设，"标准生产"列与 4.1 WebODM 参数表（WebODM 4.1.1 推荐值）一致；"快速预览"用于快速出图，"建筑精细"用于建筑密集区。开关类参数统一用"启用/未勾选"表述。

| 参数 | 快速预览 | 标准生产（=4.1） | 建筑精细 |
| --- | --- | --- | --- |
| `3d-tiles` | 启用 | 启用 | 启用 |
| `tiles` | 启用 | 启用 | 启用 |
| `use-3dmesh` | 启用 | 启用 | 启用 |
| `skip-3dmodel` | 未勾选 | 未勾选 | 未勾选 |
| `dsm` / `dtm` | 启用 / 启用（默认） | 启用 / 启用（默认） | 启用 / 启用（默认） |
| `pc-classify` | 未勾选 | 启用 | 启用 |
| `pc-skip-geometric` | 未勾选 | 未勾选 | 未勾选 |
| `dem-resolution` | 5 m | 5 m | 1～2 m |
| `dem-decimation` | 1 | 1 | 1 |
| `dem-gapfill-steps` | 3 | 3 | 3 |
| `skip-orthophoto` | 启用（不出正射） | 未勾选 | 未勾选 |
| `orthophoto-resolution` | 5 m | 5 m | 2～5 m |
| `skip-report` | 启用（不出报告） | 未勾选 | 未勾选 |
| `pc-quality` | medium | medium | medium |
| `pc-filter` | 5 | 5 | 5 |
| `pc-sample` | 0 | 0 | 0 |
| `mesh-size` | 100000 | 200000 | 300000 |
| `mesh-octree-depth` | 9 | 11 | 12 |
| `feature-quality` | high | high | high |
| `feature-type` | dspsift | dspsift | dspsift |
| `matcher-type` | auto | auto | auto |
| `min-num-features` | 8000 | 10000 | 16000 |
| `use-exif` | 启用 | 启用 | 启用 |
| `force-gps` | 按数据 | 按数据 | 按数据 |
| `rolling-shutter` | 未勾选 | 未勾选/按相机 | 未勾选/按相机 |
| `smrf-scalar` | 1.25 | 1.25 | 1.25 |
| `smrf-slope` | 0.15 | 0.15 | 0.15 |
| `smrf-threshold` | 0.5 | 0.5 | 0.5 |
| `smrf-window` | 18 | 18 | 18 |
| `max-concurrency` | 8 | 28 | 按 CPU/内存 |
| `no-gpu` | 启用 | 按机器 | 有 GPU 时未勾选 |
| `optimize-disk-space` | 启用 | 启用 | 按磁盘 |
| `split` | 999999 | 999999 | 2000 |
| `split-overlap` | 150 | 150 | 200～300 |
| `end-with` | odm_postprocess | odm_postprocess | odm_postprocess |

这三套预设是项目配置名称，不是 WebODM 的固定按钮。首次正式生产使用"标准生产"（即 4.1 推荐值）；建筑密集区再使用"建筑精细"。

### 3.3 不能同时作为生产预设的选项

界面中全部勾选的状态不能直接作为生产预设。至少按以下规则处理：

```text
需要 Cesium 纹理模型：3d-tiles 启用、tiles 启用、use-3dmesh 启用、skip-3dmodel 未勾选
需要 DSM/DTM：dsm 启用（默认）、dtm 启用（默认）、pc-classify 启用
需要正射核验：skip-orthophoto 未勾选、fast-orthophoto 启用、orthophoto-cutline 启用
需要质量审计：skip-report 未勾选
没有 GPU：no-gpu 启用；有 GPU：no-gpu 未勾选
没有真实 rolling shutter 读出时间：rolling-shutter 未勾选
```

## 4. WebODM 设置

本章集中列出 WebODM 全局任务参数，按 WebODM 4.1.1 编辑任务界面的参数顺序排列全部选项，一个不省。正式生产以本章推荐值为准。

### 4.1 WebODM 参数（WebODM 4.1.1 项目推荐值）

按 WebODM 4.1.1 编辑任务界面的参数顺序排列全部选项，一个不省。WebODM 参数为全局任务参数，6.2、6.3 节不再重复列出。
1. **`3d-tiles`**：
   - 设置值：未勾选（生产启用）
   - 作用/注意：生成 Cesium 可加载的 3D Tiles
2. **`auto-boundary`**：
   - 设置值：未勾选（生产启用）
   - 作用/注意：无 boundary 文件时自动计算测区边界
3. **`auto-boundary-distance`**：
   - 设置值：0
   - 作用/注意：自动边界外扩距离，按项目设置
4. **`bg-removal`**：
   - 设置值：未勾选（按现场效果决定）
   - 作用/注意：建筑边缘误删时关闭复核
5. **`boundary`**：
   - 设置值：未选择任何文件
   - 作用/注意：有固定测区时上传 GeoJSON，无文件时由 auto-boundary 代替
6. **`camera-lens`**：
   - 设置值：auto
   - 作用/注意：镜头自动识别；可选值 `auto | perspective | brown | fisheye | fisheye_opencv | spherical | equirectangular | dual`，默认 `auto`
7. **`cameras`**：
   - 设置值：未选择任何文件
   - 作用/注意：有标定文件时上传 JSON，无标定文件留空，并关闭 use-fixed-camera-params
8. **`crop`**：
   - 设置值：3
   - 作用/注意：成果边缘裁剪，检查是否误裁建筑
9. **`dem-decimation`**：
   - 设置值：1
   - 作用/注意：不降低 DEM 采样密度
10. **`dem-euclidean-map`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：生成欧氏距离辅助成果
11. **`dem-gapfill-steps`**：
    - 设置值：3
    - 作用/注意：填补小范围 DEM 空洞
12. **`dem-resolution`**：
    - 设置值：5
    - 作用/注意：建筑精细区取 1～2，不小于有效 GSD
13. **`dsm`**：
    - 设置值：启用（默认勾选）
    - 作用/注意：缺失时"所有资产"包内没有 `odm_dem/dsm.tif`，任务详情"选项"一行须出现 `dsm:true`
14. **`dtm`**：
    - 设置值：启用（默认勾选）
    - 作用/注意：生成 `odm_dem/dtm.tif`，计算相对高度；任务详情"选项"一行须出现 `dtm:true`
15. **`end-with`**：
    - 设置值：odm_postprocess
    - 作用/注意：完成后处理成果；可选值 `dataset | split | merge | opensfm | openmvs | odm_filterpoints | odm_meshing | mvs_texturing | odm_georeferencing | odm_dem | odm_orthophoto | odm_report | odm_postprocess`，默认 `odm_postprocess`
16. **`fast-orthophoto`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：加快正射生成
17. **`feature-quality`**：
    - 设置值：high
    - 作用/注意：空三特征质量；可选值 `ultra | high | medium | low | lowest`，默认 `high`
18. **`feature-type`**：
    - 设置值：dspsift
    - 作用/注意：特征提取方式；可选值 `akaze | dspsift | hahog | orb | sift`，默认 `dspsift`
19. **`force-gps`**：
    - 设置值：未勾选（仅可靠 RTK 时启用）
    - 作用/注意：普通 GPS 开启会把误差坐标带进空三，仅可靠 RTK 时保持启用
20. **`gps-accuracy`**：
    - 设置值：3
    - 作用/注意：按实际 RTK 精度填，不能固定套用
21. **`gps-z-offset`**：
    - 设置值：0
    - 作用/注意：现场校准后填写，高程基准偏移
22. **`ignore-gsd`**：
    - 设置值：未勾选
    - 作用/注意：开启会影响匹配和输出分辨率判断
23. **`matcher-neighbors`**：
    - 设置值：0
    - 作用/注意：由系统自动选择邻接影像
24. **`matcher-order`**：
    - 设置值：0
    - 作用/注意：不强制影像顺序
25. **`matcher-type`**：
    - 设置值：auto
    - 作用/注意：特征匹配方式由系统自动选择；可选值 `auto | bow | bruteforce | flann | hamming`，默认 `auto`（FLANN 慢但稳定，BOW 快但可能漏匹配，BRUTEFORCE 极慢但稳健，HAMMING 大数据集快但需 GPU）
26. **`max-concurrency`**：
    - 设置值：28
    - 作用/注意：过大需确认内存和 NodeODM 能力
27. **`merge`**：
    - 设置值：all
    - 作用/注意：多镜头成果合并
28. **`mesh-octree-depth`**：
    - 设置值：11
    - 作用/注意：3D Tiles 空间层级；若网格化阶段 PoissonRecon 崩溃（`Child returned 3221226505`），降为 9 或 10 重试，详见 8.4 故障案例 1
29. **`mesh-size`**：
    - 设置值：200000
    - 作用/注意：纹理模型面数上限，越大越耗内存
30. **`min-num-features`**：
    - 设置值：10000
    - 作用/注意：建筑纹理少时提高到 16000
31. **`no-gpu`**：
    - 设置值：未勾选（有 GPU 时保持未勾选）
    - 作用/注意：有 GPU 时关闭，无 GPU 时启用
32. **`optimize-disk-space`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：清理中间文件，保留最终成果
33. **`orthophoto-cutline`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：按有效区域裁剪正射
34. **`orthophoto-resolution`**：
    - 设置值：5
    - 作用/注意：只用于核验取 5，精细输出取 2
35. **`pc-classify`**：
    - 设置值：未勾选（生产必须启用）
    - 作用/注意：生成地面/非地面分类，是 DTM 生成前提
36. **`pc-filter`**：
    - 设置值：5
    - 作用/注意：点云滤波参数，需抽样核验
37. **`pc-quality`**：
    - 设置值：medium
    - 作用/注意：影响 DSM 边缘和细小障碍
38. **`pc-sample`**：
    - 设置值：0
    - 作用/注意：不额外抽稀，数据量过大时再调整
39. **`pc-skip-geometric`**：
    - 设置值：未勾选（生产保持未勾选）
    - 作用/注意：开启速度快但精度下降
40. **`primary-band`**：
    - 设置值：auto
    - 作用/注意：自动选择主波段；多光谱任务需指定波段名（锐度高、合焦的波段），可选值为任意波段名字符串，默认 `auto`
41. **`radiometric-calibration`**：
    - 设置值：none
    - 作用/注意：普通 RGB 倾斜摄影保持 none；可选值 `none | camera | camera+sun`，默认 `none`（多光谱/热红外须按相机 EXIF 标记启用 camera 或 camera+sun 才能输出反射率/温度）
42. **`report-units`**：
    - 设置值：m
    - 作用/注意：报告单位为米；可选值 `m | ft | US survey foot`，默认 `m`
43. **`rerun-from`**：
    - 设置值：留空
    - 作用/注意：失败重跑时按阶段填写
44. **`rolling-shutter`**：
    - 设置值：未勾选（无真实读出时间时保持未勾选）
    - 作用/注意：无真实读出时间时关闭，否则无校正意义
45. **`rolling-shutter-readout`**：
    - 设置值：0
    - 作用/注意：真实读出时间（未知留 0），与 rolling-shutter 配套
46. **`sfm-algorithm`**：
    - 设置值：incremental
    - 作用/注意：增量式空三；可选值 `incremental | triangulation | planar`，默认 `incremental`（已有 GPS 位置和角度的航测数据集 triangulation 更快，planar 已废弃）
47. **`sfm-no-partial`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：禁止部分空三结果进入生产
48. **`skip-3dmodel`**：
    - 设置值：未勾选（生产保持未勾选）
    - 作用/注意：与 use-3dmesh、3d-tiles 冲突，开启会跳过模型生成，倾斜摄影任务必须保持未勾选
49. **`skip-band-alignment`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：RGB 开启；多光谱需关闭并校准波段
50. **`skip-orthophoto`**：
    - 设置值：未勾选（生产保持未勾选）
    - 作用/注意：开启后 `odm_orthophoto/` 与 `orthophoto_tiles/` 缺失，倾斜摄影任务必须保持未勾选
51. **`skip-report`**：
    - 设置值：未勾选（生产保持未勾选）
    - 作用/注意：开启后 `odm_report/` 缺失，无法质量审计，必须保持未勾选
52. **`sky-removal`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：去除天空区域
53. **`sm-cluster`**：
    - 设置值：None
    - 作用/注意：普通单机任务保持空值
54. **`sm-no-align`**：
    - 设置值：未勾选
    - 作用/注意：多节点任务才验证对齐策略
55. **`smrf-scalar`**：
    - 设置值：1.25
    - 作用/注意：地面滤波参数
56. **`smrf-slope`**：
    - 设置值：0.15
    - 作用/注意：地面坡度参数
57. **`smrf-threshold`**：
    - 设置值：0.5
    - 作用/注意：地面分类阈值
58. **`smrf-window`**：
    - 设置值：18
    - 作用/注意：地面滤波窗口
59. **`split`**：
    - 设置值：999999
    - 作用/注意：超大区域拆 2000～5000，避免内存爆掉
60. **`split-overlap`**：
    - 设置值：150
    - 作用/注意：分块边缘重叠；精细区取 200～300
61. **`texturing-keep-unseen-faces`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：保留遮挡面，便于三维复盘
62. **`texturing-single-material`**：
    - 设置值：未勾选（生产保持未勾选）
    - 作用/注意：需要完整纹理时关闭验证
63. **`texturing-skip-global-seam-leveling`**：
    - 设置值：未勾选（生产保持未勾选）
    - 作用/注意：开启会出现纹理接缝
64. **`tiles`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：生成瓦片化成果（含 `orthophoto_tiles/`）
65. **`use-3dmesh`**：
    - 设置值：未勾选（生产必须启用）
    - 作用/注意：生成纹理三维模型
66. **`use-exif`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：使用大疆 EXIF
67. **`use-fixed-camera-params`**：
    - 设置值：未勾选（生产保持未勾选）
    - 作用/注意：无可靠标定参数时关闭
68. **`use-hybrid-bundle-adjustment`**：
    - 设置值：未勾选（生产启用）
    - 作用/注意：提高复杂影像空三稳定性
69. **`video-limit`**：
    - 设置值：500
    - 作用/注意：静态航片不使用，视频任务才生效
70. **`video-resolution`**：
    - 设置值：4000
    - 作用/注意：静态航片不使用，视频任务才生效

## 5. WebODM 完成后下载/导出的数据

任务状态为“已完成”后，按 WebODM 界面中的“下载”菜单逐项下载。不要只下载预览图；PG 入库和 Cesium 发布需要下载完整成果及其附属文件。

下载菜单项为“正射影像”、“点云（LAS）”、“点云（3D Tiles）”、“纹理模型”、“纹理模型（Tiles）”、“纹理模型（glTF）”、“相机参数”、“相机镜头”、“质量报告”、“所有资产”和“备份”。DSM、DTM 和正射影像瓦片按“菜单项 → 压缩包内路径”标明来源。

DSM 是寻路核心数据。点云和 3D Tiles 不能相互替代：点云用于局部补强，3D Tiles 用于可视化。各成果的下载要求、PG 用途和前后端用途见第 6 节。

### 5.1 目录归档标准

```text
webodm/                          # 单个架次 WebODM 成果归档根目录
  dsm/                           # DSM 高程模型目录
    dsm.tif                      # 物体表面高程栅格（含建筑、植被）
    dsm.gdalinfo.txt             # DSM 的 gdalinfo 元信息输出，用于核对坐标系、分辨率
  dtm/                           # DTM 地面高程目录
    dtm.tif                      # 剔除非地物后的纯地面高程栅格
    dtm.gdalinfo.txt             # DTM 的 gdalinfo 元信息输出，用于核对坐标系、分辨率
  pointcloud/                    # 原始点云目录
    odm_georeferenced_model.laz  # 地理配准后的压缩点云（LAZ）
    pointcloud-info.json         # 点云规模、范围、坐标系等元信息
  mesh-source/                   # 纹理模型原始文件备份目录
    model.obj                    # OBJ 网格
    model.mtl                    # 材质定义
    textures/*                   # 纹理贴图图片
  mesh-3dtiles/                  # 倾斜模型 3D Tiles 发布目录
    tileset.json                 # 3D Tiles 索引文件，Cesium 加载入口
    content/**/*.b3dm            # 倾斜模型瓦片（b3dm）
    content/**/*.glb            # 倾斜模型瓦片引用的 glb 资源
  pointcloud-3dtiles/            # 点云 3D Tiles 发布目录
    tileset.json                 # 点云 3D Tiles 索引文件
    content/**/*                 # 点云瓦片内容
  orthophoto/                    # 正射影像目录
    orthophoto.tif               # 正射影像 GeoTIFF
    tiles/**/*                  # 正射影像瓦片（二维底图用）
  camera/                        # 相机参数目录
    cameras.json                # 相机内参/外参 JSON
    camera-lens.json             # 镜头畸变参数
  report/                        # 质量报告目录
    report.html                  # HTML 版质量报告
    report.pdf                   # PDF 版质量报告
  task-options.json              # 本次任务实际使用的 WebODM 参数（成果追溯用）
  all-assets.zip                 # WebODM「所有资产」原始压缩包备份
  backup.zip                     # 上述全部归档内容的整体备份压缩包
  checksums.sha256               # 上述全部文件的 SHA256 校验和清单
```

### 5.2 导出后的文件检查

```powershell
$root = 'D:\uav-projects\project-001\mission-20261120-001\webodm'
Get-FileHash -Algorithm SHA256 "$root\dsm\dsm.tif"
Get-FileHash -Algorithm SHA256 "$root\dtm\dtm.tif"
Get-FileHash -Algorithm SHA256 "$root\pointcloud\odm_georeferenced_model.laz"
Get-FileHash -Algorithm SHA256 "$root\mesh-3dtiles\tileset.json"
```

3D Tiles 不能只复制 `tileset.json`，必须连同它引用的全部 b3dm/glb 文件一起发布。点云 LAS/LAZ 不能直接作为 Cesium 3D Tiles 地址，需要先转换为点云 Tiles。

### 5.3 导出文件与 PG/前端的关系

```text
dsm.tif（DSM 栅格，物体表面高程）
  → raster2pgsql：栅格瓦片化入库工具，将 GeoTIFF 切成栅格块写入 PostGIS
  → uav.dsm_tile：PostGIS 表，存放瓦片化后的 DSM 栅格
  → uav.grid_cell RED/ORANGE：按 DSM 判定为红线区/橙线区的网格单元格，前端据此渲染红/橙色网格

dtm.tif + dsm.tif（DTM 地面高程 + DSM 地表高程）
  → nDSM/建筑候选高度：dsm−dtm 得到归一化地表模型，剔出地面以上物体高度，作为建筑候选
  → uav.obstacle：建筑障碍物表，存放候选建筑的 footprint 和高度

LAZ/LAS（点云）
  → PDAL/QGIS 抽查或局部补强：点云检查和局部人工/自动补测
  → 对象存储 + uav.product_version：点云文件入对象存储，版本号记入成果版本表

mesh-3dtiles/tileset.json（3D Tiles 倾斜模型索引）
  → HTTP 静态文件服务：把 tileset.json 及其引用的全部 b3dm/glb 放到静态目录对外发布
  → Cesium3DTileset：前端 Cesium 加载倾斜模型图层

uav.flight_plan + uav.grid_cell BLUE（航线计划 + 已建蓝网格）
  → /api/dji/path、/api/dji/grid/cells：后端接口返回航线和网格数据
  → Cesium 蓝色航线和蓝色网格：前端据此渲染蓝色飞行航线和蓝色网格单元
```

## 6. 数据分析所需
WebODM 全局任务参数已统一在第 4 章列出（4.1 为 WebODM 4.1.1 项目推荐值）；本章 6.1～6.3 分别列出倾斜摄影模型、正射影像和点云所需的数据，每节开头标明 WebODM 下载菜单中各成果的下载要求（必须/建议/可选）；6.4 说明“所有资产”压缩包的完整内容。
### 6.1 倾斜摄影模型
下载要求：
1. **纹理模型（Tiles）**：必须。必须保存 `tileset.json` 以及它引用的全部 `.b3dm`、`.glb` 和纹理文件，只保存 `tileset.json` 无法加载模型。
2. **纹理模型**：建议。保存 OBJ、MTL 和纹理图片，作为原始模型备份。
3. **纹理模型（glTF）**：可选。需要 GLB/glTF 文件时使用。
#### WebODM 设置
WebODM 4.1.1 新建任务时，默认只有 `dsm`、`dtm` 两项勾选，其余开关全部未勾选。以下按 4.1 界面顺序列出倾斜摄影生产必须核对的参数，每条标明默认状态和生产设置：
1. **`3d-tiles`**：默认未勾选 → 改为启用。否则没有 `3d_tiles/model/tileset.json`，Cesium 无法加载倾斜模型，PG 无法登记 `MESH` 成果。
2. **`auto-boundary`**：默认未勾选 → 改为启用。无 boundary 文件时自动计算测区边界，避免空三超出有效区域。
3. **`bg-removal`**：默认未勾选 → 按现场效果决定开启。建筑边缘误删时关闭复核。
4. **`fast-orthophoto`**：默认未勾选 → 改为启用。加快正射生成，不影响精度。
5. **`optimize-disk-space`**：默认未勾选 → 改为启用。清理中间文件，保留最终成果。
6. **`orthophoto-cutline`**：默认未勾选 → 改为启用。按有效区域裁剪正射，去除边缘黑边。
7. **`dsm`**：默认勾选 → 保持启用。否则没有 `odm_dem/dsm.tif`，PG 障碍网格（RED/ORANGE）和路径规划无数据源。
8. **`dtm`**：默认勾选 → 保持启用。否则没有 `odm_dem/dtm.tif`，无法计算地面高程和建筑相对高度（nDSM）。
9. **`pc-classify`**：默认未勾选 → 必须改为启用。地面分类是 DTM 生成前提，关闭则 DTM 退化为 DSM，`uav.obstacle` 建筑高度无从算起。
10. **`sfm-no-partial`**：默认未勾选 → 改为启用。禁止部分空三结果进入生产。
11. **`sky-removal`**：默认未勾选 → 改为启用。去除天空区域，减少误匹配。
12. **`texturing-keep-unseen-faces`**：默认未勾选 → 改为启用。保留遮挡面，便于三维复盘。
13. **`tiles`**：默认未勾选 → 改为启用。生成瓦片化成果（含 `orthophoto_tiles/`）。
14. **`use-3dmesh`**：默认未勾选 → 必须改为启用。否则不生成纹理三维模型，OBJ/MTL/textures 备份全部缺失。
15. **`use-exif`**：默认未勾选 → 改为启用。使用大疆 EXIF 中的 GPS 和相机参数。
16. **`use-hybrid-bundle-adjustment`**：默认未勾选 → 改为启用。提高复杂影像空三稳定性。

以下参数界面默认未勾选，且生产保持未勾选，**不要误勾**：`no-gpu`（有 GPU 时）、`force-gps`（非 RTK 时）、`ignore-gsd`、`rolling-shutter`（无真实读出时间时）、`pc-skip-geometric`、`skip-3dmodel`（与 `use-3dmesh`、`3d-tiles` 冲突）、`skip-orthophoto`、`skip-report`（否则 `odm_report/` 缺失，质量检查无法入 PG）、`texturing-single-material`、`texturing-skip-global-seam-leveling`、`use-fixed-camera-params`（无标定文件时）。

数值类参数按 4.1 推荐值设置，界面默认值与推荐值不一致的需手动修改：`mesh-octree-depth=11`、`mesh-size=200000`、`pc-quality=medium`、`max-concurrency=28`、`split=999999`、`feature-type=dspsift`、`matcher-type=auto`，其余数值参数（`orthophoto-resolution=5`、`dem-resolution=5`、`pc-filter=5`、`split-overlap=150`、`smrf-*` 四参数等）界面默认值已与 4.1 推荐值一致，无需修改。

##### 避免报错的设置要点

PoissonRecon 崩溃（`Child returned 3221226505`、`strange values in the reconstruction`）的根因是 `mesh-octree-depth=11` 对 300 张以上航片内存超限。按以下两套方案分阶段设置，不要首次直接用精细方案：

**方案 A：稳定优先**（300 张以上航片、内存 <64GB，首次跑任务用）

| 参数 | 设置值 | 说明 |
| --- | --- | --- |
| `mesh-octree-depth` | 9 | PoissonRecon 内存最小，首选 |
| `mesh-size` | 100000 | 面数减半，内存压力低 |
| `max-concurrency` | 14 | 28 减半，降低并发内存峰值 |
| 其余参数 | 按 4.1 | 不变 |

先保证跑完出成果。方案 A 跑通后，若模型面数不够再升级到方案 B。

**方案 B：精细优先**（复测优化、建筑密集区、内存 >64GB，方案 A 成功后再升）

| 参数 | 设置值 | 说明 |
| --- | --- | --- |
| `mesh-octree-depth` | 11 | 确认 depth=9 能跑完后才升 |
| `mesh-size` | 200000 | 面数翻倍，模型更精细 |
| `max-concurrency` | 28 | 按本机核数 |
| 其余参数 | 按 4.1 | 不变 |

升级方式：用「重启 -> 从 网格化」改这三个参数，不要重头跑。B 崩溃就退回 A 的值。

**A/B 差异**：
- `mesh-octree-depth` 9 vs 11：网格化八叉树层级，9 = 512³、11 = 2048³。层级越深几何细节越精细，但内存需求翻倍。
- `mesh-size` 10 万 vs 20 万面：面数越多建筑小结构（屋顶凸起、栏杆、台阶）越完整，少则大平台边缘平滑化。
- `max-concurrency` 14 vs 28：线程翻倍，空三 + 点云阶段耗时减半，但并发峰值内存也翻倍，32GB 机器跑 28 会爆。
- 效果：A 出整体轮廓、适合航线规划和粗略复盘；B 出立面细节、适合建筑测量和汇报展示。

**本机（i7-14700F / 32GB / GT 730 2GB）实际推荐**：

| 参数 | 设置值 | 原因 |
| --- | --- | --- |
| `mesh-octree-depth` | 9 | 32GB 内存跑 depth=11 必崩 |
| `mesh-size` | 100000 | 配合 depth=9 |
| `max-concurrency` | 14 | 28 线程在 32GB 内存下并发峰值超限 |
| `no-gpu` | 启用 | GT 730 2GB 显存太弱，WebODM GPU 空三跑不动，强行用 GPU 反而报错 |
| 其余参数 | 按方案 A | 不变 |

本机不适用方案 B（内存不够）。若需方案 B 的精细模型，换到 64GB 内存、显存 >=4GB 的机器上跑。

**其余必守规则**：

1. **`skip-3dmodel`、`skip-orthophoto`、`skip-report` 三个开关绝对不要勾**——它们直接跳过本节对应成果，且 4.1.1 新建任务默认未勾选，一旦误勾就白跑。
2. **`dsm`、`dtm` 虽默认勾选，但 `pc-classify` 默认未勾选**——新建任务后必须手动勾上 `pc-classify`，否则 DTM 退化为 DSM，障碍网格无数据源。
#### PG 所需数据
##### DSM
WebODM 界面下载选项：所有资产 → `odm_dem/dsm.tif`
文件：`odm_dem/dsm.tif`
PG 用途：导入 Raster，生成障碍网格和路径规划数据
##### DTM
WebODM 界面下载选项：所有资产 → `odm_dem/dtm.tif`
文件：`odm_dem/dtm.tif`
PG 用途：计算地面高程和建筑相对高度
##### 点云
WebODM 界面下载选项：点云（LAS）
文件：`odm_georeferencing/odm_georeferenced_model.las` 或 `odm_georeferenced_model.laz`
PG 用途：检查 DSM 高程、建筑边缘和细小障碍
##### 纹理模型元数据
WebODM 界面下载选项：纹理模型（Tiles）
文件：`3d_tiles/model/tileset.json` 及其引用的全部内容文件
PG 用途：在 `uav.product_version` 登记 `MESH` 成果
##### 质量报告
WebODM 界面下载选项：质量报告
文件：`odm_report/report.pdf` 或 `odm_report/report.html`
PG 用途：保存质量检查结果
##### 任务参数
WebODM 界面下载选项：备份
数据来源：WebODM 任务详情中的参数记录
PG 用途：保存规划版本和处理参数
DSM 是 PG 障碍网格的核心数据。DTM、点云、质量报告和任务参数用于高程解释、质量检查和成果追溯。
#### 前后端所需数据
##### 倾斜模型
WebODM 界面下载选项：纹理模型（Tiles）
目录：完整 `3d_tiles/model`
前后端用途：Cesium 加载 `tileset.json`
##### 网格数据
数据来源：PG 网格接口
接口：`GET /api/dji/grid/cells`
前后端用途：显示 RED、ORANGE、BLUE 网格
##### 路径数据
数据来源：PG 路径接口
接口：`POST /api/dji/path` 返回的航点和航线
前后端用途：显示蓝色航线和航点
##### 纹理模型备份
WebODM 界面下载选项：纹理模型
需要 GLB/glTF 时，WebODM 界面下载选项：纹理模型（glTF）
文件：OBJ、MTL、textures 或 GLB/glTF
前后端用途：模型复查和重新转换
分析内容包括建筑屋顶、立面、树冠和模型空洞检查。
技术方案：对应 [技术方案.md](./技术方案.md) 的“WebODM 成果分流”和“Cesium 实现方式”。
技术详细方案：对应 [技术详细方案.md](./技术详细方案.md) 的“倾斜模型归档和 Cesium 切片”和“Cesium 加载实现”。
#### 成果缺失补救
下载后按 6.4 清单核对，缺以下任一目录时按对应步骤补救，不能跳过直接入库：
1. **缺 `odm_dem/`（`dsm.tif`、`dtm.tif`）**：
   - 影响：PG 障碍网格（RED/ORANGE）和 `uav.obstacle` 建筑高度无数据源
   - 核对参数：`dsm`、`dtm` 保持启用（默认已勾选）、`pc-classify` 改为启用（DTM 依赖地面分类）
   - 补救：`dsm`/`dtm` 虽默认勾选，但 `pc-classify` 默认未勾选——必须先点「编辑」→ 高级选项勾选 pc-classify（并确认 dsm、dtm 仍勾选）→ 保存参数，再点「重启 → 从 DEM」，跑完重新下载所有资产包。验证：重跑后任务详情「选项」一行应出现 `dsm:true, dtm:true, pc-classify:true`，新包解压后必须出现 `odm_dem/` 目录才算成功
2. **缺 `odm_texturing/` 或 `3d_tiles/`**：
   - 影响：倾斜模型和纹理备份全部缺失
   - 核对参数：`skip-3dmodel` 保持未勾选、`use-3dmesh` 改为启用、`3d-tiles` 改为启用
   - 补救：按问题选重启阶段——纹理错（接缝、糊、错贴）选「从 纹理映射」，几何错（建筑变形、面数不够）选「从 网格化」，完成后重新下载
3. **缺 `odm_report/`**：
   - 影响：质量检查结果无法入 PG，成果无法审计
   - 核对参数：`skip-report` 保持未勾选
   - 补救：用「重启 → 从 报告」或「重启 → 从 后处理」补跑
### 6.2 正射影像
下载要求：
1. **正射影像**：必须。下载 GeoTIFF，用于 QGIS 检查和成果复盘。
2. **所有资产 → `orthophoto_tiles/`**：可选。用于二维瓦片底图。
#### PG 所需数据
##### 正射影像
WebODM 界面下载选项：正射影像
文件：`odm_orthophoto/odm_orthophoto.tif`
PG 用途：在 `uav.product_version` 登记 `ORTHO`、地址、分辨率、范围和 checksum
##### 正射影像瓦片
WebODM 界面下载选项：所有资产 → `orthophoto_tiles/`
目录：`orthophoto_tiles`
PG 用途：保存瓦片地址和版本信息
##### 质量报告
WebODM 界面下载选项：质量报告
文件：`odm_report/report.pdf` 或 `odm_report/report.html`
PG 用途：保存正射影像质量检查结果
#### 前后端所需数据
##### 正射影像 GeoTIFF
WebODM 界面下载选项：正射影像
接口：发布后的影像服务地址
前后端用途：QGIS 或在线地图核验
##### 正射影像瓦片
WebODM 界面下载选项：所有资产 → `orthophoto_tiles/`
接口：`orthophoto_tiles` 服务地址
前后端用途：Cesium 或二维地图加载底图
##### 影像范围和坐标系
数据来源：PG 产品元数据接口
接口：PG 产品元数据接口
前后端用途：设置底图范围和定位
分析内容包括测区覆盖、建筑边界、拼接效果、NoData 和成果边缘检查。
技术方案：对应 [技术方案.md](./技术方案.md) 的“WebODM 成果分流”和版本验收内容。
技术详细方案：对应 [技术详细方案.md](./技术详细方案.md) 的“成果下载和检查”。
#### WebODM 设置
WebODM 参数为全局任务参数，完整清单和推荐值按界面顺序见 4.1 WebODM 参数表。正射影像相关关键项：`skip-orthophoto` 保持未勾选（开启会跳过正射生成）、`fast-orthophoto` 改为启用、`orthophoto-resolution=5`、`orthophoto-cutline` 改为启用、`tiles` 改为启用、`skip-band-alignment` 改为启用（RGB）。
#### 成果缺失补救
下载后按 6.4 清单核对，缺以下任一目录时按对应步骤补救，不能跳过直接入库：
1. **缺 `odm_orthophoto/` 或 `orthophoto_tiles/`**：
   - 影响：正射影像 GeoTIFF 和二维瓦片底图全部缺失
   - 核对参数：`skip-orthophoto` 保持未勾选、`tiles` 改为启用（4.1.1 新建任务时两者均默认未勾选）
   - 补救：先点「编辑」→ 高级选项取消勾选 skip-orthophoto、勾选 tiles → 保存参数，再点「重启 → 从 正射影像」，跑完重新下载
2. **缺 `odm_report/`**：
   - 影响：正射影像质量检查结果无法入 PG
   - 核对参数：`skip-report` 保持未勾选
   - 补救：用「重启 → 从 报告」或「重启 → 从 后处理」补跑
### 6.3 点云
下载要求：
1. **点云（LAS）**：必须。PG/Worker、PDAL 和 QGIS 检查点云。
2. **点云（3D Tiles）**：可选。Cesium 需要显示点云时使用。
#### PG 所需数据
##### 点云（LAS）
WebODM 界面下载选项：点云（LAS）
文件：`odm_georeferencing/odm_georeferenced_model.las` 或 `odm_georeferenced_model.laz`
PG 用途：在 `uav.product_version` 登记 `POINT_CLOUD`、地址和 checksum
##### 点云 Tiles
WebODM 界面下载选项：点云（3D Tiles）
目录：`3d_tiles/pointcloud`
PG 用途：保存点云 Tiles 地址和版本信息
##### 点云检查结果
数据来源：PDAL/QGIS 检查记录
记录：PDAL/QGIS 检查记录
PG 用途：保存覆盖范围、高程范围和异常记录
#### 前后端所需数据
##### 点云 Tiles
WebODM 界面下载选项：点云（3D Tiles）
文件：`tileset.json` 及全部内容文件
前后端用途：Cesium 加载点云
##### 点云范围和坐标系
数据来源：PG 产品元数据接口
接口：PG 产品元数据接口
前后端用途：设置点云显示范围和定位
##### 障碍物和网格结果
数据来源：障碍物和网格接口
接口：障碍物接口、`GET /api/dji/grid/cells`
前后端用途：显示点云分析后的障碍物和网格
分析内容包括点云覆盖、高程异常、建筑边缘、立面、细小障碍和离地高度检查。
技术方案：对应 [技术方案.md](./技术方案.md) 的“WebODM 成果分流”和“从 DSM 构建建筑障碍物”。
技术详细方案：对应 [技术详细方案.md](./技术详细方案.md) 的“成果下载和检查”“DSM 导入”和“从 DSM 构建建筑障碍物”。
#### WebODM 设置
WebODM 参数为全局任务参数，完整清单和推荐值按界面顺序见 4.1 WebODM 参数表。点云相关关键项：`pc-quality=medium`、`pc-classify` 改为启用（地面分类是 DTM 前提）、`pc-filter=5`、`pc-sample=0`、`pc-skip-geometric` 保持未勾选（精度优先）、`sky-removal` 改为启用、`bg-removal` 按现场效果决定、`smrf-*` 四参数（1.25 / 0.15 / 0.5 / 18）。
#### 成果缺失补救
下载后按 6.4 清单核对，缺以下任一目录时按对应步骤补救，不能跳过直接入库：
1. **缺 `odm_georeferencing/`（LAS/LAZ）或 `3d_tiles/pointcloud/`**：
   - 影响：点云和点云 Tiles 全部缺失
   - 核对参数：`pc-quality=medium`、`pc-classify` 改为启用等点云参数
   - 补救：按问题选重启阶段——点云噪声/缺面选「从 点过滤」或「从 多视图立体匹配」，空三失败选「从 运动中还原结构」，完成后重新下载
2. **缺 `entwine_pointcloud/`**：
   - 影响：在线点云浏览索引缺失，不影响 PG 入库
   - 核对参数：无（后处理自动生成）
   - 补救：在所有资产包重新解压后从 `3d_tiles/pointcloud/` 转换生成，或在 WebODM 任务后处理阶段补跑
3. **缺 `odm_report/`**：
   - 影响：点云质量检查结果无法入 PG
   - 核对参数：`skip-report` 保持未勾选
   - 补救：用「重启 → 从 报告」或「重启 → 从 后处理」补跑
### 6.4 所有资产压缩包内容

“所有资产”下载的压缩包（文件名形如 `Task-of-<时间戳>-all.zip`）解压后为任务输出根目录，下面按实际目录和文件逐项说明。

1. **`3d_tiles/`**（目录）：
   - 内容说明：3D Tiles 成果，含 `model/`（倾斜模型）和 `pointcloud/`（点云）两个子目录
   - 对应成果/用途：Cesium 加载倾斜模型和点云
2. **`entwine_pointcloud/`**（目录）：
   - 内容说明：Entwine 格式点云索引，供高效浏览点云
   - 对应成果/用途：点云检查和局部核验
3. **`odm_dem/`**（目录）：
   - 内容说明：数字高程模型，含 `dsm.tif`、`dtm.tif`
   - 对应成果/用途：DSM 障碍网格、DTM 地面高程（见下方检查规则）
4. **`odm_georeferencing/`**（目录）：
   - 内容说明：地理配准成果，含 `odm_georeferenced_model.las` 或 `.laz`
   - 对应成果/用途：点云 LAS/LAZ，PG 入库与 PDAL/QGIS 检查
5. **`odm_orthophoto/`**（目录）：
   - 内容说明：正射影像 GeoTIFF，含 `odm_orthophoto.tif`
   - 对应成果/用途：QGIS 核验、Cesium 底图、成果复盘
6. **`odm_report/`**（目录）：
   - 内容说明：质量报告，含 `report.pdf` 或 `report.html`
   - 对应成果/用途：检查点、覆盖范围、GSD、空洞、错误
7. **`odm_texturing/`**（目录）：
   - 内容说明：纹理模型原始文件，含 OBJ、MTL、textures
   - 对应成果/用途：模型复查、重新转换、离线备份
8. **`orthophoto_tiles/`**（目录）：
   - 内容说明：正射影像瓦片
   - 对应成果/用途：Cesium 或二维地图加载底图
9. **`cameras.json`**（文件，约 1 KB）：
   - 内容说明：相机内参和外参数 JSON
   - 对应成果/用途：复算、质量追溯、相机标定
10. **`images.json`**（文件，约 336.6 KB）：
    - 内容说明：影像清单和每张照片的 EXIF、GPS、匹配状态
    - 对应成果/用途：覆盖范围、影像质量追溯
11. **`log.json`**（文件，约 70.7 KB）：
    - 内容说明：任务运行日志
    - 对应成果/用途：任务审计、失败排查
12. **`task_output.txt`**（文件，约 1.3 MB）：
    - 内容说明：全量处理输出文本
    - 对应成果/用途：完整日志归档、重跑对比
13. **`task-options.json`**（文件，如有）：
    - 内容说明：本次任务实际使用的处理参数
    - 对应成果/用途：保存规划版本和处理参数，成果追溯

其中第 1、2 项（`3d_tiles/`、`entwine_pointcloud/`）和第 9~13 项的任务级文件是每次任务都有的基础内容；第 3 项 `odm_dem/` 是否出现取决于参数是否开启。

解压后按上述清单逐项核对，缺目录的补救步骤统一见各成果小节末尾的「成果缺失补救」：缺 `odm_dem/` 见 6.1 第 1 条；缺 `odm_texturing/` 或 `3d_tiles/` 见 6.1 第 2 条；缺 `odm_orthophoto/` 或 `orthophoto_tiles/` 见 6.2 第 1 条；缺 `odm_georeferencing/` 或 `entwine_pointcloud/` 见 6.3 第 1、2 条；缺 `odm_report/` 见 6.1/6.2/6.3 各自末尾条。

### 6.5 倾斜 3D Tiles 数据处理加载

本小节把 WebODM 产出的 `3d_tiles/` 变成前端 Cesium 能直接加载的图层。3D Tiles 只负责可视化底图和建筑外观，障碍判定和路径规划仍走 DSM + 网格，见 [PG操作.md](./PG操作.md)。

#### 6.5.1 产出位置与下载项

1. **`3d_tiles/model/tileset.json`**（倾斜模型 3D Tiles）：
   - 下载项：纹理模型（Tiles），或所有资产 → `3d_tiles/model`
   - 用途：Cesium 加载倾斜模型外观
2. **`3d_tiles/pointcloud/tileset.json`**（点云 3D Tiles）：
   - 下载项：点云（3D Tiles）→ `3d_tiles/pointcloud`
   - 用途：只有需要点云图层时才下载，体积大、加载慢

前提参数必须是：`3d-tiles` 启用、`tiles` 启用、`use-3dmesh` 启用、`skip-3dmodel` 未勾选（见 3.3 和 4.1）。缺 `3d_tiles/` 的补救见 6.1 第 2 条。

#### WebODM 设置

按 4.1 界面顺序逐项设置，一项不省：

1. **`3d-tiles`**：勾选（默认未勾选，需改）
2. **`auto-boundary`**：勾选（默认未勾选，需改）
3. **`auto-boundary-distance`**：0
4. **`bg-removal`**：未勾选
5. **`boundary`**：留空（有测区文件时上传 GeoJSON）
6. **`camera-lens`**：auto
7. **`cameras`**：留空
8. **`crop`**：3
9. **`dem-decimation`**：1
10. **`dem-euclidean-map`**：勾选（默认未勾选，需改）
11. **`dem-gapfill-steps`**：3
12. **`dem-resolution`**：5
13. **`dsm`**：保持勾选
14. **`dtm`**：保持勾选
15. **`end-with`**：odm_postprocess
16. **`fast-orthophoto`**：未勾选（勾选会强制 `skip-3dmodel`，与 `3d-tiles`、`use-3dmesh` 冲突，稠密点云退化为稀疏点云）
17. **`feature-quality`**：high
18. **`feature-type`**：dspsift
19. **`force-gps`**：未勾选
20. **`gps-accuracy`**：3
21. **`gps-z-offset`**：0
22. **`ignore-gsd`**：未勾选
23. **`matcher-neighbors`**：0
24. **`matcher-order`**：0
25. **`matcher-type`**：auto
26. **`max-concurrency`**：28
27. **`merge`**：all
28. **`mesh-octree-depth`**：11
29. **`mesh-size`**：200000
30. **`min-num-features`**：10000
31. **`no-gpu`**：未勾选（没有 GPU 时勾选）
32. **`optimize-disk-space`**：勾选（默认未勾选，需改）
33. **`orthophoto-cutline`**：勾选（默认未勾选，需改）
34. **`orthophoto-resolution`**：5
35. **`pc-classify`**：勾选（默认未勾选，需改）
36. **`pc-filter`**：5
37. **`pc-quality`**：medium
38. **`pc-sample`**：0
39. **`pc-skip-geometric`**：未勾选
40. **`primary-band`**：auto
41. **`radiometric-calibration`**：none
42. **`report-units`**：m
43. **`rerun-from`**：留空
44. **`rolling-shutter`**：未勾选
45. **`rolling-shutter-readout`**：0
46. **`sfm-algorithm`**：incremental
47. **`sfm-no-partial`**：勾选（默认未勾选，需改）
48. **`skip-3dmodel`**：未勾选
49. **`skip-band-alignment`**：勾选（默认未勾选，需改）
50. **`skip-orthophoto`**：未勾选
51. **`skip-report`**：未勾选
52. **`sky-removal`**：勾选（默认未勾选，需改）
53. **`sm-cluster`**：None
54. **`sm-no-align`**：未勾选
55. **`smrf-scalar`**：1.25
56. **`smrf-slope`**：0.15
57. **`smrf-threshold`**：0.5
58. **`smrf-window`**：18
59. **`split`**：999999
60. **`split-overlap`**：150
61. **`texturing-keep-unseen-faces`**：勾选（默认未勾选，需改）
62. **`texturing-single-material`**：未勾选
63. **`texturing-skip-global-seam-leveling`**：未勾选
64. **`tiles`**：勾选（默认未勾选，需改）
65. **`use-3dmesh`**：勾选（默认未勾选，需改）
66. **`use-exif`**：勾选（默认未勾选，需改）
67. **`use-fixed-camera-params`**：未勾选
68. **`use-hybrid-bundle-adjustment`**：勾选（默认未勾选，需改）
69. **`video-limit`**：500
70. **`video-resolution`**：4000

**按大疆制图对齐**：输出格式 3D Tiles（B3DM）/ OSGB 对应第 1、64、65 项；清晰度 高/中/低 对应第 28、29 项 = 11+200000 / 10+150000 / 9+100000；高程基准椭球高对应第 21 项 `gps-z-offset=0`；输出坐标系 WGS84 在导出后用 gdalwarp 转 EPSG:4326（见 [PG操作.md](./PG操作.md) 第 2 步）。

跑完后任务详情「选项」一行应出现 `3d-tiles:true, tiles:true, use-3dmesh:true, dsm:true, dtm:true, pc-classify:true`，所有资产包解压后必须有 `3d_tiles/model/tileset.json`。

#### 6.5.2 数据处理五步

**第 1 步：解压并归档成固定目录**

每项目一套目录，项目 ID 与 PG 的 `project_id` 一致；只改父目录名，不要动 `tileset.json` 里引用的相对路径。

~~~powershell
$src = "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\3d_tiles\model"
$dst = "D:\DJDATA\tiles\2c95908e958f3b75019593551f520126\mesh-3dtiles"
New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
Copy-Item $src $dst -Recurse -Force
~~~

归档后结构固定为：

~~~text
D:\DJDATA\tiles\2c95908e958f3b75019593551f520126\
  mesh-3dtiles\tileset.json + 全部 b3dm/glb/纹理
  pointcloud-3dtiles\tileset.json + 全部 pnts/b3dm
~~~

**第 2 步：检查 tileset.json 与内容文件**

~~~powershell
Get-Content "$dst\tileset.json" -TotalCount 40
(Get-ChildItem $dst -Recurse -Include *.b3dm,*.glb | Measure-Object).Count
[math]::Round((Get-ChildItem $dst -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1MB, 1)
~~~

核对三点：`asset.version` 为 `1.0`；`root.boundingVolume.region` 是弧度，换算成度应落在本项目范围（113.4676~113.4823 / 34.8107~34.8217，即弧度约 1.9804~1.9807 / 0.6076~0.6078）；`root.content.uri` 指向的 b3dm 文件确实存在。

**第 3 步：登记到成果清单**

~~~powershell
Get-FileHash -Algorithm SHA256 "$dst\tileset.json"
~~~

把项目 ID、期次、瓦片数、总大小和 tileset.json 的 SHA-256 记入 5.1 的入库清单，便于重飞后比对。

**第 4 步：按需轻量化（不卡就不做）**

1. 瓦片过大时用 `3d-tiles-tools` / `gltf-pipeline` 压缩 glb 与纹理，或把 b3dm 内容转成 draco 压缩的 glb
2. 静态服务开 gzip，只对 `.glb`、`.json` 生效，`.b3dm`、`.pnts` 不要二次压缩
3. 不要为了减小体积重跑 WebODM，重跑只会重新生成同样体积的成果

**第 5 步：发布静态服务**

只发布 `tileset.json` 及其引用的内容文件，不发布整个任务目录。nginx 加一段：

~~~nginx
location /tiles/ {
    alias D:/DJDATA/tiles/;
    autoindex off;
    add_header Access-Control-Allow-Origin *;
    add_header Cache-Control "public, max-age=86400";
    types { application/octet-stream b3dm pnts glb; }
}
~~~

自检：

~~~powershell
curl.exe -I "http://192.168.110.6/tiles/2c95908e958f3b75019593551f520126/mesh-3dtiles/tileset.json"
~~~

必须返回 `200` 且 `Content-Type: application/json`；再随机取一个 `root.content.uri` 里的 b3dm 地址，同样要能 200 下载。

#### 6.5.3 Cesium 加载

~~~js
const tileset = viewer.scene.primitives.add(new Cesium.Cesium3DTileset({
  url: 'http://192.168.110.6/tiles/2c95908e958f3b75019593551f520126/mesh-3dtiles/tileset.json',
  maximumScreenSpaceError: 16,   // 越小越清晰越吃性能，卡了调到 32
  skipLevelOfDetail: true
}));
await tileset.readyPromise;
viewer.zoomTo(tileset);
~~~

1. **坐标**：模型自带 `region` 和 `transform`，已经是海拔基准，直接加载，不要再用 `modelMatrix` 做缩放
2. **高程微调**：确实整体悬空或下沉时只做平移，例如 `tileset.modelMatrix = Cesium.Matrix4.fromTranslation(new Cesium.Cartesian3(0, 0, -1.5));`
3. **半透明压底图**：`tileset.style = new Cesium.Cesium3DTileStyle({ color: "color('#ffffff', 0.85)" });`
4. **销毁**：页面切换时 `viewer.scene.primitives.remove(tileset);`
5. **点云图层**（需要时才加）：URL 换成 `pointcloud-3dtiles/tileset.json`，并加 `pointCloudShading: { attenuation: true, geometricErrorScale: 1.0 }`

后端如果要代理而不让前端直连静态服务，`GET /api/v1/tiles/{project_id}/tileset.json` 必须把 tiles 子目录一起代理出去，否则相对路径全部 404，写法见 [前后端操作.md](./前后端操作.md) 第 3 节。

#### 6.5.4 常见故障

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `tileset.json` 404 | 路径或 nginx alias 拼错 | 用第 5 步的 curl 命令逐级确认 |
| tileset 200 但场景空白 | 只发布了 `tileset.json`，b3dm 相对路径 404 | 按第 5 步整体发布目录 |
| 模型整体悬空或下沉 | 高程基准或局部平移偏差 | 用 6.5.3 第 2 条微调，不改 tileset.json |
| 加载卡顿、内存高 | 瓦片量太大或点云同时加载 | `maximumScreenSpaceError` 调 32，先不加载点云 |
| 浏览器报跨域 | 静态服务没开 CORS | nginx 加 `Access-Control-Allow-Origin *` |

## 7. 其他延伸用途

第 6 节只列倾斜摄影模型、正射影像和点云三条主线。本节列出 WebODM 成果在主线之外的延伸用法，作为后续扩展，不影响当前生产流程。

### 7.1 WebODM 直接产出、未单独展开的成果

1. **DSM/DTM 高程模型**：
   - WebODM 来源：所有资产 → `odm_dem/`
   - 额外用途：土方量/堆料体积计算、剖面线提取（道路断面、边坡断面）、坡度/坡向分析（滑坡风险区选航）
2. **质量报告 + `images.json`**：
   - WebODM 来源：`odm_report/`、`images.json`
   - 额外用途：反推每张照片重叠度、匹配成功率，定位空三失败照片，决定重拍哪些架次
3. **`entwine_pointcloud/`**：
   - WebODM 来源：所有资产
   - 额外用途：在线浏览点云索引，无需每次用 PDAL 加载整个 LAZ
4. **相机参数 `cameras.json`**：
   - WebODM 来源：相机参数下载项
   - 额外用途：同一相机标定参数复用到后续架次，是 `use-fixed-camera-params=true` 的输入

### 7.2 WebODM 之外的延伸分析（QGIS/PDAL/自研脚本）

1. **多期对比（变化检测）**：
   - 输入成果：两期 DSM 相减（DoD）、两期正射影像叠图
   - 输出：施工进度、开挖/回填量
   - 项目价值：同区域多次航飞时量化施工变化
2. **等高线提取**：
   - 输入成果：DSM/DTM
   - 输出：等高线矢量
   - 项目价值：航线规划对照地形起伏，决定是否贴地飞行
3. **建筑轮廓矢量化**：
   - 输入成果：正射影像 + nDSM（dsm−dtm）
   - 输出：建筑 footprint、层数估算
   - 项目价值：喂给 `uav.obstacle`，比从 DSM 栅格抠障碍更准
4. **通视/覆盖分析**：
   - 输入成果：DSM
   - 输出：天线覆盖范围、航线可视域
   - 项目价值：判断哪里被楼挡信号
5. **多光谱植被指数**：
   - 输入成果：多光谱航片（需多光谱相机）
   - 输出：NDVI/NDRE 栅格
   - 项目价值：后续上多光谱相机时启用

### 7.3 落地优先级

1. **不换相机、不换硬件、现有成果用 QGIS 脚本即可完成的**：多期 DSM 对比、从 nDSM 抠建筑轮廓、DSM 剖面/坡度分析
2. **需要额外前提的**：多光谱指数（要多光谱相机）、相机标定复用（先攒可靠的 `cameras.json`）

## 8. WebODM 4.1.1 使用教程

本章按实际操作顺序，从新建任务到下载验收逐步说明。所有参数取值以第 4 章 4.1 WebODM 参数表为准。

### 8.1 新建任务

1. 在 WebODM 项目组下点「选择图片和 GCP」-> 上传航片（大疆倾斜摄影原始 JPG，含 EXIF GPS）。
2. 有 GCP 控制点文件时一并上传；无 GCP 则留空，靠 EXIF GPS 空三。
3. 点「导入」-> 任务列表出现新任务，状态为「等待」。
4. **关键**：新建任务时 WebODM 4.1.1 界面默认只有 `dsm`、`dtm` 两项勾选，其余开关全部未勾选。不要直接点「开始」，必须先按 8.2 逐项设置参数。

### 8.2 参数设置

点任务上的「编辑」-> 高级选项，按 4.1 界面顺序逐项设置。只列必须改的，其余保持界面默认：

1. **必须改为启用**（默认未勾选）：`3d-tiles`、`auto-boundary`、`fast-orthophoto`、`optimize-disk-space`、`orthophoto-cutline`、`pc-classify`、`sfm-no-partial`、`sky-removal`、`texturing-keep-unseen-faces`、`tiles`、`use-3dmesh`、`use-exif`、`use-hybrid-bundle-adjustment`。
2. **保持默认勾选**：`dsm`、`dtm`。
3. **保持未勾选**（不要误勾）：`skip-3dmodel`、`skip-orthophoto`、`skip-report`、`pc-skip-geometric`、`texturing-single-material`、`texturing-skip-global-seam-leveling`、`use-fixed-camera-params`（无标定文件时）、`no-gpu`（有 GPU 时）、`force-gps`（非 RTK 时）、`rolling-shutter`（无真实读出时间时）。
4. **数值类手动修改**：`mesh-octree-depth=11`、`mesh-size=200000`、`pc-quality=medium`、`max-concurrency=28`、`split=999999`、`feature-type=dspsift`、`matcher-type=auto`。下拉可选值见 4.1 各参数「作用/注意」。
5. `bg-removal` 按现场效果决定：建筑边缘误删时关闭，否则开启。
6. 保存参数。任务详情「选项」一行应出现 `3d-tiles:true, use-3dmesh:true, dsm:true, dtm:true, pc-classify:true, tiles:true` 等关键项。

### 8.3 运行与监控

1. 点「开始」运行任务。
2. 任务卡片显示进度条和预计耗时（参考值：324 张航片约 42 分钟）。
3. 点「报告」可实时查看处理日志和空三点云预览。
4. 状态变「已完成」（绿色）后，进入 8.5 下载验收。
5. 状态变「已失败」时，点「...」->「任务输出」查看错误日志，按 8.4 选择重启阶段。

### 8.4 重启（rerun）

不要直接点「重启」主按钮（= 从头跑）。按问题选「重启」下拉的对应阶段：

| 现象/目的 | 选哪个 | 说明 |
| --- | --- | --- |
| 纹理错（接缝、糊、错贴），几何对 | 从 纹理映射 | 改 `texturing-*` 参数从这里重跑 |
| 模型几何错（建筑变形、面数不够） | 从 网格化 | 改 `mesh-octree-depth`、`mesh-size` |
| 点云噪声/缺面 | 从 点过滤 / 从 多视图立体匹配 | 改 `pc-*` 参数 |
| 空三失败/相机位姿错 | 从 运动中还原结构 | 改 `feature-type`、`force-gps`、`use-exif` |
| 缺 `odm_dem/`（DSM/DTM 没生成） | 从 DEM | **前提**：先在「编辑」里确认 `dsm`、`dtm`、`pc-classify` 已勾选，否则重启无效 |
| 缺正射影像或二维瓦片 | 从 正射影像 | 确认 `skip-orthophoto` 未勾选、`tiles` 已启用 |
| 缺质量报告 | 从 报告 / 从 后处理 | 确认 `skip-report` 未勾选 |

改了全局参数（相机、GPS、`dsm`/`dtm` 开关）才值得从早期阶段重跑；只改纹理或网格参数时从对应阶段跑最快。

### 8.5 常见故障案例

1. **网格化阶段 PoissonRecon 崩溃**（日志关键字：`Child returned 3221226505`、`PoissonRecon failed with N threads`、`strange values in the reconstruction`）
   - 现象：空三成功（`Reconstruction: 324 images, xxx points`）、点云滤波成功，但到 `odm_meshing` 阶段 PoissonRecon 自动降级线程（26→13→12→6→3→2→1）全部同样崩溃，最后 OpenMVS ReconstructMesh 也失败
   - 根因：`mesh-octree-depth=11` 对该数据集太深，PoissonRecon 八叉树内存溢出；降线程无效说明不是并发问题，是 depth 本身的内存需求超限
   - 解决：编辑任务 → `mesh-octree-depth` 从 11 降到 9（默认）或 10 → 重启「从 网格化」。若仍崩溃，同步把 `mesh-size` 从 200000 降到 100000
2. **任务详情「选项」行缺 `dsm:true`/`dtm:true`**：说明新建任务后没勾选 dsm/dtm 就直接开始了。先「编辑」勾选 → 保存 → 重启「从 DEM」，不能只点重启不改参数
3. **`skip-orthophoto` 误勾**：`odm_orthophoto/` 和 `orthophoto_tiles/` 同时缺失。先「编辑」取消勾选 → 重启「从 正射影像」

### 8.6 下载与验收

1. 任务「已完成」后，点「下载」菜单逐项下载：
   - **纹理模型（Tiles）**：必须，保存 `tileset.json` 及引用的全部 `.b3dm`、`.glb`、纹理文件。
   - **正射影像**：必须，下载 GeoTIFF。
   - **点云（LAS）**：必须，PG/Worker 和 QGIS 检查点云。
   - **所有资产**：必须，下载 `Task-of-<时间戳>-all.zip`（约 3.2 GB）。
2. 解压「所有资产」压缩包，按 6.4 清单核对目录：必须出现 `3d_tiles/`、`odm_dem/`、`odm_texturing/`、`odm_orthophoto/`、`orthophoto_tiles/`、`odm_georeferencing/`、`odm_report/`、`entwine_pointcloud/`。
3. 缺目录时按 6.1/6.2/6.3 各自「成果缺失补救」处理，不能跳过直接入库。
4. 验收通过后，按 5.1 目录归档标准归档，再入 PG。
