# 3D Asset Manifest - 资产清单

> 单一事实源: tools/asset-library.json (机器可读)
> 验证命令: python tools/sync_assets.py verify
> 最后更新: 2026-12-12

## 当前状态总览

| 指标 | 数量 |
|------|------|
| 已验证就绪 ready | 8 |
| 损坏 broken | 0 |
| 需账号认证 blocked | 2 |

验证器逐个检查 gltf 的 buffers/images uri 引用是否全部落地，并校验文件头魔数。文件存在 != 文件可用，这是实际踩坑后确立的标准。

## 如何重建资产库

```bash
python tools/sync_assets.py verify          # 验证当前状态
python tools/sync_assets.py sync            # 下载所有缺失资产(断点续传)
python tools/sync_assets.py sync jacaranda_tree  # 只同步单个
```

设计说明: 大型二进制(208MB网格/50MB .blend)不纳入 Git(单文件100MB限制)。仓库保存清单+脚本，clone 后一条命令重建完整资产库。

## 已就绪资产(8个)

| 资产 | 类别 | 来源 | 格式 | 授权 | 验证 |
|------|------|------|------|------|------|
| ArmChair_01 扶手椅 | furniture | Poly Haven | GLTF-2K+4贴图 | CC0 | OK 5文件 |
| metal_office_desk 办公桌 | furniture | Poly Haven | GLTF-2K | CC0 | OK 5文件 |
| flood_lights 泛光灯 | props | Poly Haven | GLTF-2K | CC0 | OK 9文件 |
| grass_medium_01 草地 | environments | Poly Haven | GLTF-2K | CC0 | OK 5文件 |
| jacaranda_tree 蓝花楹树 | environments | Poly Haven | GLTF-2K | CC0 | OK 11文件 |
| concrete_floor_01 | materials | Poly Haven | JPG-2K | CC0 | OK 2.8MB |
| aarfontein_dawn HDRI | hdr | Poly Haven | HDR-2K | CC0 | OK 6.0MB |
| human-base-meshes-v1.4.1 | characters | Blender | zstd .blend | CC0/CC BY | OK 47.1MB |

Poly Haven 模型来源: https://polyhaven.com/a/{asset_id}，授权 CC0 1.0(可自由商用/无需署名)，结构为 .gltf + .bin + textures/，依赖链完整。

human-base-meshes: Blender 官方人体基础网格包，26个网格+缩略图。.blend 采用 zstd 压缩(28 B5 2F FD 魔数，解压后为 BLENDER)，Blender 3.0+ 默认格式，可直接打开。来源: https://www.blender.org/download/demo/asset-bundles/human-base-meshes/

## 需账号认证的资产(2个)

用户原始指令要求: 遇到需密码/验证码的步骤，暂停由本人完成。因此未自动下载。

| 资产 | 来源 | 授权 | 阻碍 | 需要操作 |
|------|------|------|------|---------|
| Free Layered Cliffs | Sketchfab | CC BY(署名 SimplePolygon) | 下载API返回401 | 本人登录 Sketchfab |
| 角色与动画库 | Mixamo | Adobe FAQ | 需 Adobe ID | 本人登录 Adobe ID |

技术记录: sketchfab download API -> HTTP 401 Authentication credentials were not provided；浏览器模型页无登录态。

## 格式验证结果

| 格式 | 文件头 | 状态 |
|------|--------|------|
| GLTF | 7B 0A 20 20 (JSON) | OK Three.js可加载 |
| HDR | #?RADIANCE | OK |
| JPG | FF D8 FF E0 | OK |
| .blend | 28 B5 2F FD (zstd) | OK 解压后BLENDER |
| 伪装HTML | 3C 21 44 4F | 已拒绝并清除 |

## 性能注意

jacaranda_tree: 208MB 高精度扫描网格，2K/1K 网格数据相同。Web 部署前需减面/转 Draco/换低模。

## Poly Haven API 方法

1. 资产列表: https://api.polyhaven.com/assets?t=models
2. 文件清单: https://api.polyhaven.com/files/{asset_id} (返回完整依赖URL)
3. CDN: https://dl.polyhaven.org/file/ph-assets/...

关键: 不要手工拼接下载URL(曾返回HTML 404伪装成.blend)，始终从 /files/{id} API 读取真实URL。
