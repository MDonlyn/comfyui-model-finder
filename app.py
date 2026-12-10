# -*- coding: utf-8 -*-
"""
ComfyUI 模型查找器 - 主程序入口
整合扫描器、搜索器、在线搜索和 GUI
"""

import os
import sys
import json
from pathlib import Path

from scanner import ModelScanner
from searcher import FuzzySearcher
from github_search import GitHubModelSearcher


def get_app_dir():
    """数据文件保存位置：打包 exe 时是 exe 所在目录，开发时是脚本目录"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


class ModelFinderApp:
    """应用逻辑层"""

    def __init__(self, config_path=None):
        if config_path is None:
            config_path = os.path.join(get_app_dir(), 'config.json')
        self.config_path = Path(config_path)
        self.config = self._load_config()

        index_path = self.config.get('index_path') or os.path.join(
            get_app_dir(), 'model_index.json')
        self.scanner = ModelScanner(index_path=index_path)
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
            'model_dirs': [],
            'extra_dirs': [],
            'github_token': None,
            'huggingface_token': None,
            'top_k': 20,
            'min_score': 0.3,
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
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, ensure_ascii=False, indent=2)

    def _build_index(self):
        """构建/加载索引"""
        # 1) 尝试加载已有索引（剔除已被删除或移动的文件）
        if self.scanner.load_index() and self.scanner.models:
            alive = [m for m in self.scanner.models if os.path.exists(m.path)]
            if len(alive) != len(self.scanner.models):
                self.scanner.models = alive
                self.scanner.save_index()
            if alive:
                self._loaded = True
                self._rebuild_searcher()
                return True
        # 2) 快速探测常见位置
        quick_root = self.config.get('comfyui_root') or \
            self.scanner.find_comfyui_quick()
        if quick_root:
            self.config['comfyui_root'] = quick_root
        self.rescan()
        return self._loaded

    def rescan(self, target_path=None):
        """
        重新扫描
        target_path: 用户选择的任意目录（根目录 / portable / models 均可）
                     为 None 时使用配置中的位置
        """
        if target_path:
            root, mdirs = self.scanner.resolve_target(target_path)
            self.config['comfyui_root'] = root
            self.config['model_dirs'] = mdirs
        else:
            root = self.config.get('comfyui_root')
            mdirs = self.config.get('model_dirs') or []

        self.scanner.build_index(
            comfyui_root=root,
            model_dirs=mdirs,
            extra_dirs=self.config.get('extra_dirs') or [],
        )
        self.scanner.save_index()
        self.save_config()
        self._rebuild_searcher()
        self._loaded = len(self.scanner.models) > 0
        return self._loaded

    def discover_on_disk(self, progress=None, cancel=None):
        """全盘搜索 ComfyUI 并建立索引（耗时操作，请在后台线程调用）"""
        dirs = self.scanner.discover_on_disk(cancel=cancel, progress=progress)
        self.config['comfyui_root'] = self.scanner.comfyui_root
        self.config['model_dirs'] = self.scanner.model_dirs
        self.save_config()
        self._rebuild_searcher()
        self._loaded = len(self.scanner.models) > 0
        return len(self.scanner.models)

    def _rebuild_searcher(self):
        """重建搜索器"""
        items = [m.to_dict() for m in self.scanner.models]
        self.searcher = FuzzySearcher(items)

    def search_local(self, query: str, top_k=None, min_score=None):
        """本地搜索"""
        if not self.searcher or not query:
            return []

        top_k = top_k or self.config.get('top_k', 20)
        min_score = min_score if min_score is not None \
            else self.config.get('min_score', 0.3)

        return self.searcher.search(query, top_k=top_k, min_score=min_score)

    def autocomplete(self, partial: str, max_suggestions=10):
        """自动补全"""
        if not self.searcher:
            return []
        return self.searcher.autocomplete(partial, max_suggestions)

    def search_online(self, query: str, limit=15):
        """在线搜索"""
        return self.github.search_all(query, limit=limit)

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
            'model_dirs': len(self.scanner.model_dirs),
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
