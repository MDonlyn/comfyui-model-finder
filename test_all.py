# -*- coding: utf-8 -*-
"""完整功能测试：目录发现 / 目录解析 / 扫描 / 搜索 / 补全"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scanner import (ModelScanner, discover_model_dirs, looks_like_models_dir,
                     get_fixed_drives)

PROJECT = os.path.dirname(os.path.abspath(__file__))

# ============ 1. 构造模拟 ComfyUI（portable 布局） ============
print("=== 构造模拟 ComfyUI（portable 布局） ===")
fake_models = os.path.join(PROJECT, 'testfake', 'ComfyUI_windows_portable',
                           'ComfyUI', 'models')
test_models = [
    ('checkpoints', 'sd_xl_base_1.0.safetensors'),
    ('checkpoints', 'dreamshaper_8.safetensors'),
    ('loras', 'add_detail.safetensors'),
    ('vae', 'sdxl_vae.safetensors'),
    ('controlnet', 'control_v11p_sd15_canny.pth'),
    ('embeddings', 'EasyNegative.safetensors'),
]
for sub, fname in test_models:
    d = os.path.join(fake_models, sub)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, fname), 'w') as f:
        f.write('fake')

print(f"模拟 portable: {os.path.dirname(os.path.dirname(fake_models))}")

# ============ 2. models 目录识别 ============
print("\n=== 测试 looks_like_models_dir ===")
assert looks_like_models_dir(fake_models) is True, "models 目录识别失败"
assert looks_like_models_dir(os.path.join(PROJECT, 'testfake')) is False
print("PASS")

# ============ 3. 全盘发现（限定 testfake 根） ============
print("\n=== 测试 discover_model_dirs ===")
fake_root = os.path.join(PROJECT, 'testfake')
found = discover_model_dirs(drives=[fake_root])
print(f"发现: {found}")
assert len(found) == 1 and os.path.normpath(found[0]) == os.path.normpath(fake_models), \
    "全盘发现失败"
print("PASS")

# ============ 4. 快速探测 ============
print("\n=== 测试 find_comfyui_quick ===")
scanner = ModelScanner()
root = scanner.find_comfyui_quick(start_dirs=[fake_root])
print(f"快速探测: {root}")
assert root and os.path.normpath(root).endswith('ComfyUI'), "快速探测失败"
print("PASS")

# ============ 5. 任意目录解析 ============
print("\n=== 测试 resolve_target（各种选法都应能扫到） ===")
portable_root = os.path.join(fake_root, 'ComfyUI_windows_portable')
comfyui_root = os.path.join(portable_root, 'ComfyUI')
cases = {
    '选 portable 根': portable_root,
    '选 ComfyUI 根': comfyui_root,
    '选 models 目录': fake_models,
    '选任意上级': fake_root,
}
for label, p in cases.items():
    r, dirs = scanner.resolve_target(p)
    scanner.build_index(comfyui_root=r, model_dirs=dirs)
    n = len(scanner.models)
    print(f"  {label}: root={r}, 模型数={n}")
    assert n == len(test_models), f"{label} 解析失败: {n}"
print("PASS")

# ============ 6. 搜索与补全 ============
print("\n=== 测试搜索与补全 ===")
from app import ModelFinderApp

app = ModelFinderApp(config_path=os.path.join(PROJECT, 'test_config.json'))
# 测试专用索引，避免污染真实 model_index.json
app.scanner.index_path = os.path.join(PROJECT, 'test_index.json')
app.config['comfyui_root'] = None
app.config['model_dirs'] = []
app.rescan(target_path=portable_root)  # 用最外层 portable 目录测试容错
stats = app.get_stats()
print(f"模型总数: {stats['total_models']} | 索引目录: {stats['model_dirs']}")
assert stats['total_models'] == len(test_models)

for q, expect in [('sd', None), ('dream', 'dreamshaper_8'),
                  ('canny', 'control_v11p_sd15_canny'), ('negative', 'EasyNegative')]:
    results = app.search_local(q, top_k=3)
    top = results[0][0]['filename'] if results else '(无)'
    print(f"  '{q}' -> {top}")
    if expect:
        assert expect.lower() in top.lower(), f"搜索 '{q}' 未命中 {expect}"
    else:
        assert q.lower() in top.lower(), f"搜索 '{q}' 命中了无关文件: {top}"

sug = app.autocomplete('sd')
print(f"  补全 'sd' -> {sug}")
assert sug, "自动补全失败"
print("PASS")

# ============ 7. 索引持久化 ============
print("\n=== 测试索引持久化 ===")
scanner2 = ModelScanner(index_path=os.path.join(PROJECT, 'test_index.json'))
app.scanner.save_index(os.path.join(PROJECT, 'test_index.json'))
assert scanner2.load_index() and len(scanner2.models) == len(test_models)
assert scanner2.model_dirs, "model_dirs 未保存"
print("PASS")

print("\n===== 所有测试通过! =====")

# 清理
import shutil
for f in ['test_config.json', 'test_index.json']:
    p = os.path.join(PROJECT, f)
    if os.path.exists(p):
        os.remove(p)
shutil.rmtree(os.path.join(PROJECT, 'testfake'), ignore_errors=True)
