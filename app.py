# -*- coding: utf-8 -*-
"""
ComfyUI 模型查找器 - 主程序入口
整合扫描器、搜索器、GitHub 搜索和 GUI
"""

import os
import sys
import json
import threading
from pathlib import Path

from scanner import ModelScanner
from searcher import FuzzySearcher
from github_search import GitHubModelSearcher


class ModelFinderApp:
    """应用逻辑层"""
    
    def __init__(self, config_path='config.json'):
        self.config_path = Path(config_path)
        self.config = self._load_config()
        
        self.scanner = ModelScanner(
            index_path=self.config.get('index_path', 'model_index.json')
        )
        self.searcher = None
        self.github = GitHubModelSearcher(
            github_token=self.config.get('github_token'),
            huggingface_token=self.config.get('huggingface_token'),
        )
        
        self._loaded = False
        self._build_index()
    
    def _load_config(self):
        """加载配置"""
        defaults = {
            'comfyui_root': None,
            'extra_dirs': [],
            'github_token': None,
            'huggingface_token': None,
            'index_path': 'model_index.json',
            'top_k': 20,
            'min_score': 0.15,
        }
        
        if self.config_path.exists():
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    saved = json.load(f)
                defaults.update(saved)
            except Exception:
                pass
        
        return defaults
    
    def save_config(self):
        """保存配置"""
        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, ensure_ascii=False, indent=2)
    
    def _build_index(self):
        """构建/加载索引"""
        # 尝试加载已有索引
        if self.config.get('comfyui_root'):
            self.scanner.comfyui_root = self.config['comfyui_root']
        
        if self.scanner.load_index():
            self._loaded = True
            self._rebuild_searcher()
            return True
        
        # 没有索引，尝试扫描
        self.rescan()
        return self._loaded
    
    def rescan(self, comfyui_root=None, extra_dirs=None):
        """重新扫描"""
        if comfyui_root:
            self.config['comfyui_root'] = comfyui_root
        if extra_dirs:
            self.config['extra_dirs'] = extra_dirs
        
        self.scanner.build_index(
            comfyui_root=self.config.get('comfyui_root'),
            extra_dirs=self.config.get('extra_dirs'),
        )
        
        if self.scanner.comfyui_root:
            self.config['comfyui_root'] = self.scanner.comfyui_root
        
        self.scanner.save_index()
        self.save_config()
        self._rebuild_searcher()
        self._loaded = len(self.scanner.models) > 0
        return self._loaded
    
    def _rebuild_searcher(self):
        """重建搜索器"""
        items = [m.to_dict() for m in self.scanner.models]
        self.searcher = FuzzySearcher(items)
    
    def search_local(self, query: str, top_k=None, min_score=None):
        """本地搜索"""
        if not self.searcher or not query:
            return []
        
        top_k = top_k or self.config.get('top_k', 20)
        min_score = min_score if min_score is not None else self.config.get('min_score', 0.15)
        
        return self.searcher.search(query, top_k=top_k, min_score=min_score)
    
    def autocomplete(self, partial: str, max_suggestions=10):
        """自动补全"""
        if not self.searcher:
            return []
        return self.searcher.autocomplete(partial, max_suggestions)
    
    def search_online(self, query: str, limit=15):
        """在线搜索（异步）"""
        return self.github.search_all(query, limit=limit)
    
    def format_results(self, results):
        """格式化搜索结果"""
        formatted = []
        for item, score in results:
            formatted.append({
                'filename': item.get('filename', ''),
                'name': item.get('name', ''),
                'path': item.get('path', ''),
                'model_type': item.get('model_type', 'unknown'),
                'size': self.scanner.format_size(item.get('size_bytes')),
                'score': score,
                'score_bar': self._score_to_bar(score),
                'exists_local': bool(item.get('path') and os.path.exists(item.get('path'))),
            })
        return formatted
    
    def _score_to_bar(self, score, width=10):
        """分数转为可视化条形"""
        filled = int(score * width)
        return '█' * filled + '░' * (width - filled)
    
    def open_folder(self, path):
        """在资源管理器中打开文件夹"""
        if not path or not os.path.exists(path):
            return False
        
        folder = os.path.dirname(path) if os.path.isfile(path) else path
        os.startfile(folder)
        return True
    
    def reveal_file(self, path):
        """在资源管理器中显示文件"""
        if not path or not os.path.exists(path):
            return False
        
        try:
            import subprocess
            subprocess.Popen(f'explorer /select,"{path}"')
            return True
        except Exception:
            return False
    
    def get_stats(self):
        """获取统计信息"""
        type_counts = {}
        total_size = 0
        for m in self.scanner.models:
            t = m.model_type or 'unknown'
            type_counts[t] = type_counts.get(t, 0) + 1
            if m.size_bytes:
                total_size += m.size_bytes
        
        return {
            'total_models': len(self.scanner.models),
            'total_size': self.scanner.format_size(total_size),
            'type_counts': type_counts,
            'comfyui_root': self.scanner.comfyui_root or '未设置',
        }


if __name__ == '__main__':
    # 命令行测试
    app = ModelFinderApp()
    
    print("\n=== ComfyUI 模型查找器 CLI ===")
    stats = app.get_stats()
    print(f"ComfyUI 路径: {stats['comfyui_root']}")
    print(f"模型总数: {stats['total_models']} ({stats['total_size']})")
    print(f"类型分布: {stats['type_counts']}")
    
    if len(sys.argv) > 1:
        query = ' '.join(sys.argv[1:])
        print(f"\n=== 搜索本地: '{query}' ===")
        results = app.search_local(query, top_k=10)
        for item, score in results:
            bar = app._score_to_bar(score)
            print(f"  [{bar}] {item['filename']}")
            print(f"    路径: {item['path']}")
            print()
        
        if not results:
            print("本地未找到，尝试在线搜索...")
            online = app.search_online(query)
            print(f"  HuggingFace 结果: {len(online['huggingface'])} 个")
            for r in online['huggingface'][:5]:
                print(f"    {r['url']}")
            print(f"  GitHub 结果: {len(online['github'])} 个")
            for r in online['github'][:3]:
                print(f"    {r['url']}")
