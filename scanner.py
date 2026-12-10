# -*- coding: utf-8 -*-
"""
本地 ComfyUI 模型扫描器
扫描 ComfyUI/models 目录下的所有模型文件，建立索引
"""

import os
import json
import re
from pathlib import Path
from datetime import datetime

# ComfyUI 常见模型扩展名
MODEL_EXTENSIONS = {
    '.safetensors', '.ckpt', '.pt', '.pth', '.bin',
    '.gguf', '.ggml', '.onnx', '.engine', '.pkl', '.joblib',
    '.yaml', '.yml', '.json',  # 配置文件
}

# ComfyUI models 下的常见子目录
COMFYUI_MODEL_SUBDIRS = [
    'checkpoints',
    'loras',
    'vae',
    'controlnet',
    'embeddings',
    'upscale_models',
    'hypernetworks',
    'gligen',
    'clip_vision',
    'style_models',
    'unet',
    'diffusers',
    'llm',
    'facerestore_models',
    'sams',
    'ultralytics',
    'onnxruntime',
    'instantid',
    'ipadapter',
    'custom_nodes',  # 有些自定义节点也会下载模型
]


class ModelEntry:
    """单个模型文件条目"""
    
    def __init__(self, path, model_type=None, size_bytes=None):
        self.path = str(path)
        self.filename = os.path.basename(path)
        self.name = os.path.splitext(self.filename)[0]
        self.extension = os.path.splitext(self.filename)[1].lower()
        self.model_type = model_type or self._infer_type(path)
        self.size_bytes = size_bytes
        self.last_modified = None
        
        try:
            stat = os.stat(path)
            self.size_bytes = stat.st_size
            self.last_modified = datetime.fromtimestamp(stat.st_mtime).isoformat()
        except (OSError, PermissionError):
            pass
    
    def _infer_type(self, path):
        """根据路径推断模型类型"""
        path_lower = str(path).lower()
        for subdir in COMFYUI_MODEL_SUBDIRS:
            if f'/{subdir}/' in path_lower or f'\\{subdir}\\' in path_lower:
                return subdir
        return 'unknown'
    
    def to_dict(self):
        return {
            'path': self.path,
            'filename': self.filename,
            'name': self.name,
            'extension': self.extension,
            'model_type': self.model_type,
            'size_bytes': self.size_bytes,
            'last_modified': self.last_modified,
        }
    
    @classmethod
    def from_dict(cls, d):
        entry = cls(d['path'], d.get('model_type'), d.get('size_bytes'))
        entry.last_modified = d.get('last_modified')
        return entry


class ModelScanner:
    """扫描器：负责扫描和索引管理"""
    
    def __init__(self, index_path='model_index.json'):
        self.index_path = Path(index_path)
        self.models = []  # List[ModelEntry]
        self.comfyui_root = None
    
    def find_comfyui_root(self, start_dirs=None):
        """尝试自动查找 ComfyUI 根目录"""
        if start_dirs is None:
            # 常见位置
            start_dirs = [
                os.path.expanduser('~'),
                r'C:\ComfyUI',
                r'C:\Users\Dell\ComfyUI',
                r'D:\ComfyUI',
                r'E:\ComfyUI',
            ]
            # 也从当前目录向上搜索
            current = Path.cwd()
            parent_list = list(current.parents)[:5]
            for parent in [current] + parent_list:
                start_dirs.append(str(parent))
        
        for start in start_dirs:
            start = Path(start)
            if not start.exists():
                continue
            # 检查是否有 models 子目录
            models_dir = start / 'models'
            if models_dir.exists() and models_dir.is_dir():
                # 再确认一下是否有 main.py 或 .bat 文件
                if (start / 'main.py').exists() or (start / 'run_nvidia_gpu.bat').exists() or (start / 'ComfyUI').exists():
                    self.comfyui_root = str(start)
                    return str(start)
        
        return None
    
    def scan_directory(self, directory, recursive=True):
        """扫描指定目录"""
        directory = Path(directory)
        if not directory.exists():
            return []
        
        found = []
        
        if recursive:
            iterator = directory.rglob('*')
        else:
            iterator = directory.iterdir()
        
        for item in iterator:
            if item.is_file() and item.suffix.lower() in MODEL_EXTENSIONS:
                try:
                    entry = ModelEntry(item)
                    found.append(entry)
                except (OSError, PermissionError):
                    continue
        
        return found
    
    def scan_comfyui(self, comfyui_root=None):
        """扫描完整的 ComfyUI 目录"""
        if comfyui_root:
            self.comfyui_root = comfyui_root
        elif not self.comfyui_root:
            self.find_comfyui_root()
        
        if not self.comfyui_root:
            return []
        
        models_dir = Path(self.comfyui_root) / 'models'
        self.models = self.scan_directory(models_dir)
        
        return self.models
    
    def scan_custom_dirs(self, dirs):
        """扫描自定义目录列表"""
        found = []
        for d in dirs:
            found.extend(self.scan_directory(d))
        return found
    
    def build_index(self, comfyui_root=None, extra_dirs=None):
        """构建完整索引"""
        self.models = []
        
        if comfyui_root:
            self.comfyui_root = comfyui_root
        elif not self.comfyui_root:
            self.find_comfyui_root()
        
        if self.comfyui_root:
            self.models.extend(self.scan_comfyui(self.comfyui_root))
        
        if extra_dirs:
            self.models.extend(self.scan_custom_dirs(extra_dirs))
        
        # 按文件名去重（保留最新的）
        seen = {}
        for m in self.models:
            key = m.filename.lower()
            if key not in seen:
                seen[key] = m
            else:
                # 保留路径更深的那个（更可能是正确位置）
                if len(m.path) > len(seen[key].path):
                    seen[key] = m
        
        self.models = list(seen.values())
        return self.models
    
    def save_index(self, path=None):
        """保存索引到 JSON"""
        save_path = Path(path) if path else self.index_path
        data = {
            'comfyui_root': self.comfyui_root,
            'scan_time': datetime.now().isoformat(),
            'models': [m.to_dict() for m in self.models],
        }
        with open(save_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return str(save_path)
    
    def load_index(self, path=None):
        """从 JSON 加载索引"""
        load_path = Path(path) if path else self.index_path
        if not load_path.exists():
            return False
        
        with open(load_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        self.comfyui_root = data.get('comfyui_root')
        self.models = [ModelEntry.from_dict(d) for d in data.get('models', [])]
        return True
    
    def get_model_names(self):
        """获取所有模型名称列表（用于自动补全）"""
        return [m.name for m in self.models]
    
    def get_filenames(self):
        """获取所有文件名列表"""
        return [m.filename for m in self.models]
    
    def format_size(self, size_bytes):
        """格式化文件大小"""
        if size_bytes is None:
            return '未知'
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size_bytes < 1024:
                return f"{size_bytes:.1f} {unit}"
            size_bytes /= 1024
        return f"{size_bytes:.1f} PB"


if __name__ == '__main__':
    # 测试代码
    scanner = ModelScanner()
    root = scanner.find_comfyui_root()
    print(f"找到 ComfyUI 根目录: {root}")
    models = scanner.build_index()
    print(f"扫描到 {len(models)} 个模型文件")
    for m in models[:10]:
        print(f"  [{m.model_type}] {m.filename}")
