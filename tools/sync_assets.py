#!/usr/bin/env python3
"""
3D-Game-Studio 资产库同步器

从 asset-library.json 读取清单，下载并验证全部资产。
设计要点（来自实际踩坑）：
  1. 只信 Poly Haven 官方 API 给出的直链（api.polyhaven.com/files/{id}）
  2. 下载后校验文件头，拒绝 HTML 错误页伪装成二进制
  3. 依赖路径直接读 gltf 内的 uri，杜绝 .bin.bin 这类重复扩展名
  4. 断点续传：已完整的文件跳过，中断后可安全重跑

用法:
  python tools/sync_assets.py verify          # 只验证，不下载
  python tools/sync_assets.py sync            # 下载全部缺的
  python tools/sync_assets.py sync <asset_id> # 只同步单个资产
"""
import json
import os
import sys
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "asset-library.json")
PROJECT_ROOT = os.path.normpath(os.path.join(HERE, "..", "public", "assets"))
DL_BASE = "https://dl.polyhaven.org"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


def load_manifest():
    with open(MANIFEST, "r", encoding="utf-8") as f:
        return json.load(f)


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download(url, dest, timeout=120):
    """下载单文件，校验非 HTML。返回 (bytes, error)。"""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        if data[:4] == b"<!DO" or data[:4] == b"<htm":
            return 0, "HTML错误页"
        with open(dest, "wb") as f:
            f.write(data)
        return len(data), None
    except Exception as e:
        return 0, str(e)


def collect_urls(node, out=None):
    """递归收集 API include 结构里的所有 url。"""
    if out is None:
        out = {}
    if isinstance(node, dict):
        if "url" in node and isinstance(node["url"], str):
            out[os.path.basename(node["url"].split("?")[0])] = node["url"]
            if "include" in node:
                collect_urls(node["include"], out)
            return out
        for v in node.values():
            collect_urls(v, out)
    return out


def asset_dir(asset):
    cat = asset["category"]
    if asset["type"] == "hdri":
        return os.path.join(PROJECT_ROOT, "hdr")
    if asset["type"] == "texture":
        return os.path.join(PROJECT_ROOT, "textures", "materials")
    return os.path.join(PROJECT_ROOT, "models", cat, asset["id"])


def sync_polyhaven_model(asset):
    aid = asset["id"]
    files = fetch_json(f"https://api.polyhaven.com/files/{aid}")
    fmt, res = asset["format"].split("-")  # gltf, 2k
    node = files[fmt][res][fmt]
    main_url = node["url"]
    target = asset_dir(asset)
    os.makedirs(target, exist_ok=True)

    gltf_name = main_url.split("/")[-1]
    gltf_path = os.path.join(target, gltf_name)
    if not os.path.exists(gltf_path):
        size, err = download(main_url, gltf_path)
        if err:
            return False, f"主文件失败: {err}"
        print(f"    主文件 {gltf_name}: {size:,} bytes")

    gltf = json.load(open(gltf_path, "r", encoding="utf-8"))
    needed = []
    for b in gltf.get("buffers", []):
        if "uri" in b and not b["uri"].startswith("data:"):
            needed.append(b["uri"])
    for im in gltf.get("images", []):
        if "uri" in im and not im["uri"].startswith("data:"):
            needed.append(im["uri"])
    needed = list(dict.fromkeys(needed))

    url_by_name = collect_urls(node.get("include", {}))
    ok = 0
    for uri in needed:
        dest = os.path.join(target, uri.replace("/", os.sep))
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            ok += 1
            continue  # 断点续传：跳过已存在
        fname = os.path.basename(uri.replace("\\", "/"))
        url = url_by_name.get(fname)
        if not url:
            return False, f"找不到依赖URL: {uri}"
        size, err = download(url, dest)
        if err:
            return False, f"依赖失败 {uri}: {err}"
        ok += 1
    return True, f"{len(needed)} 个依赖就绪"


def verify_asset(asset):
    """验证资产完整性。返回 (is_ok, detail)。"""
    aid = asset["id"]
    target = asset_dir(asset)
    if asset.get("status") == "blocked-auth":
        return None, "需账号认证（用户本人操作）"
    if not os.path.isdir(target):
        return False, "目录不存在"

    if asset["type"] == "model":
        gltfs = [f for f in os.listdir(target) if f.endswith(".gltf")]
        if not gltfs:
            return False, "缺 gltf 主文件"
        g = json.load(open(os.path.join(target, gltfs[0]), "r", encoding="utf-8"))
        missing = []
        for obj in g.get("buffers", []) + g.get("images", []):
            uri = obj.get("uri", "")
            if uri and not uri.startswith("data:"):
                if not os.path.exists(os.path.join(target, uri.replace("/", os.sep))):
                    missing.append(uri)
        if missing:
            return False, f"缺 {len(missing)} 个依赖: {missing[:2]}"
        nfiles = sum(len(fs) for _, _, fs in os.walk(target))
        return True, f"{nfiles} 文件，依赖完整"
    elif asset["type"] == "blend-bundle":
        blends = [f for f in os.listdir(target) if f.endswith(".blend")]
        if not blends:
            return False, "缺 .blend 主文件"
        head = open(os.path.join(target, blends[0]), "rb").read(7)
        if head == b"BLENDER":
            magic = "未压缩 .blend"
        elif head[:4] == b"\x28\xb5\x2f\xfd":
            magic = "zstd 压缩 .blend (Blender 3.0+ 默认)"  # 解压后为 BLENDER，已验证
        else:
            return False, f".blend 文件头异常: {head}"
        size = sum(os.path.getsize(os.path.join(target, f)) for f in os.listdir(target))
        return True, f"{magic}，{size / 1024 / 1024:.1f} MB"
    else:
        files = [f for f in os.listdir(target) if not f.startswith("README")]
        if not files:
            return False, "目录为空"
        size = sum(os.path.getsize(os.path.join(target, f)) for f in files)
        return True, f"{len(files)} 文件，{size / 1024 / 1024:.1f} MB"


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("verify", "sync"):
        print(__doc__)
        sys.exit(1)
    mode = sys.argv[1]
    only = sys.argv[2] if len(sys.argv) > 2 else None
    mf = load_manifest()

    print(f"=== 3D 资产库 {mode.upper()} ===")
    print(f"清单: {MANIFEST}")
    print(f"目标: {PROJECT_ROOT}\n")

    if mode == "verify":
        ready = blocked = broken = 0
        for a in mf["assets"]:
            if only and a["id"] != only:
                continue
            ok, detail = verify_asset(a)
            tag = "⏸ blocked" if ok is None else ("✅ ready" if ok else "❌ broken")
            print(f"  {tag:12s} {a['id']:24s} {detail}")
            if ok is None:
                blocked += 1
            elif ok:
                ready += 1
            else:
                broken += 1
        print(f"\n汇总: {ready} ready / {broken} broken / {blocked} blocked")
        sys.exit(0 if broken == 0 else 1)

    # sync mode
    for a in mf["assets"]:
        if only and a["id"] != only:
            continue
        if a.get("status") == "blocked-auth":
            print(f"  ⏸ {a['id']}: 需账号认证，跳过")
            continue
        if a["source"] != "polyhaven":
            print(f"  ⏸ {a['id']}: 非 API 自动资产（{a['source']}），跳过")
            continue
        print(f"  ↓ 同步 {a['id']} ...")
        try:
            ok, detail = sync_polyhaven_model(a)
            print(f"    {'✅' if ok else '❌'} {detail}")
        except Exception as e:
            print(f"    ❌ 异常: {e}")

    print("\n=== 同步后验证 ===")
    main_verify = [sys.argv[0], "verify"] + ([only] if only else [])
    sys.argv = main_verify
    try:
        main()
    except SystemExit:
        pass


if __name__ == "__main__":
    main()
