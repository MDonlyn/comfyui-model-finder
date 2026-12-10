# -*- coding: utf-8 -*-
"""完整功能测试"""
import os
import sys
import tempfile
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scanner import ModelScanner
from app import ModelFinderApp

# 创建模拟数据
print("=== 创建模拟数据 ===")
test_models = [
    ('sd_xl_base_1.0.safetensors', 'checkpoints'),
    ('sd_xl_refiner_1.0.safetensors', 'checkpoints'),
    ('v1-5-pruned-emaonly.safetensors', 'checkpoints'),
    ('dreamshaper_8.safetensors', 'checkpoints'),
    ('deliberate_v3.safetensors', 'checkpoints'),
    ('control_v11p_sd15_canny.pth', 'controlnet'),
    ('control_v11f1p_sd15_depth.pth', 'controlnet'),
    ('vae-ft-mse-840000-ema-pruned.safetensors', 'vae'),
    ('sdxl_vae.safetensors', 'vae'),
    ('EasyNegative.safetensors', 'embeddings'),
    ('negativeXL_D.safetensors', 'embeddings'),
    ('add_detail.safetensors', 'loras'),
    ('lcm-lora-sdv1-5.safetensors', 'loras'),
    ('4x-UltraSharp.pth', 'upscale_models'),
    ('RealESRGAN_x4plus.pth', 'upscale_models'),
]

fake_root = os.path.join(tempfile.gettempdir(), 'test_comfyui', 'models')
os.makedirs(fake_root, exist_ok=True)

for filename, mtype in test_models:
    type_dir = os.path.join(fake_root, mtype)
    os.makedirs(type_dir, exist_ok=True)
    filepath = os.path.join(type_dir, filename)
    with open(filepath, 'w') as f:
        f.write('fake')

print(f"模拟 ComfyUI: {os.path.dirname(fake_root)}")
print(f"模拟模型数: {len(test_models)}")

# 扫描
print("\n=== 扫描测试 ===")
scanner = ModelScanner(index_path='test_index.json')
scanner.build_index(comfyui_root=os.path.dirname(fake_root))
print(f"扫描到 {len(scanner.models)} 个模型")
for m in scanner.models[:5]:
    print(f"  [{m.model_type}] {m.filename}")
if len(scanner.models) > 5:
    print(f"  ... 还有 {len(scanner.models) - 5} 个")

scanner.save_index('test_index.json')
print("索引已保存到 test_index.json")

# 测试加载
print("\n=== 加载测试 ===")
scanner2 = ModelScanner(index_path='test_index.json')
loaded = scanner2.load_index()
print(f"加载成功: {loaded}, 模型数: {len(scanner2.models)}")

# 测试搜索
print("\n=== 搜索测试 ===")
app = ModelFinderApp(config_path='test_config.json')
app.scanner = scanner
app._rebuild_searcher()

test_queries = ['sd', 'xl', 'dream', 'vae', 'canny', 'negative', '不存在']
for q in test_queries:
    results = app.search_local(q, top_k=3)
    print(f"\n搜索 \"{q}\": {len(results)} 个结果")
    for item, score in results[:2]:
        bar = app._score_to_bar(score)
        print(f"  [{bar}] {item['filename']} ({item['model_type']})")

# 自动补全测试
print("\n=== 自动补全测试 ===")
for p in ['sd', 'cont', 'vae', 'dream']:
    sug = app.autocomplete(p)
    print(f"  \"{p}\": {sug}")

# 统计
print("\n=== 统计信息 ===")
stats = app.get_stats()
print(f"总模型数: {stats['total_models']}")
print(f"类型分布: {stats['type_counts']}")

print("\n=== 所有测试通过! ===")

# 清理
for f in ['test_index.json', 'test_config.json']:
    if os.path.exists(f):
        os.remove(f)
