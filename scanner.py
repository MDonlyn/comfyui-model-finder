# -*- coding: utf-8 -*-
"""
本地 ComfyUI 模型扫描器
- 快速探测 + 全盘智能搜索 ComfyUI 安装位置
- 扫描模型目录，建立索引
"""

import os
import json
import string
from pathlib import Path
from datetime import datetime

# 模型文件扩展名（只索引真正的权重文件，避免噪音）
MODEL_EXTENSIONS = {
    '.safetensors', '.ckpt', '.pt', '.pth', '.bin',
    '.gguf', '.ggml', '.onnx', '.engine',
}

# ComfyUI models 下常见的子目录名（用于识别 models 目录）
KNOWN_MODEL_SUBDIRS = {
    'checkpoints', 'loras', 'lycoris', 'vae', 'controlnet', 'embeddings',
    'upscale_models', 'hypernetworks', 'clip_vision', 'clip', 'text_encoders',
    'style_models', 'unet', 'diffusion_models', 'diffusers', 'ipadapter',
    'instantid', 'sams', 'ultralytics', 'facerestore_models', 'gligen', 'llm',
    'insightface', 'animatediff', 'animatediff_models', 'photomaker',
    'layer_style', 'reactor', 'mochi', 'ltx_video', 'cascade', 'onnxruntime',
    'audio_encoders', 'clip_seg', 'facexlib', 'grounding-dino', 'vae_approx',
    'model_patches', 'latent_upscale_models', 'detection', 'geometry_estimation',
    'optical_flow', 'frame_interpolation', 'background_removal', 'blip',
    'joy_caption', 'liveportrait', 'xlabs', 'checkpoints_alt',
}

# 快速探测时优先检查的安装目录名
COMMON_INSTALL_NAMES = [
    'ComfyUI', 'comfyui', 'ComfyUI_windows_portable', 'ComfyUI_portable',
    'ComfyUI-AIO', 'ComfyUI_AI', 'ComfyUI-aki', 'ComfyUI_EZ', 'ComfyUI_ultra',
    'AI', 'AI-tools', 'AItools', 'tools', 'StableDiffusion', 'SD',
]

# 全盘搜索时跳过的目录名（提速，不影响用户数据）
PRUNE_DIRS = {
    'windows', 'program files', 'program files (x86)', 'programdata',
    'appdata', 'node_modules', '.git', '__pycache__', 'venv', '.venv',
    'env', 'site-packages', '$recycle.bin', 'system volume information',
    'recovery', 'perflogs', 'msocache', 'onedrivetemp', 'wpsclouds',
    'intel', 'amd', 'nvidia', 'drivers', 'temp', 'tmp',
}


def _is_pruned(name):
    n = name.lower()
    return n.startswith('.') or n.startswith('$') or n in PRUNE_DIRS


def get_fixed_drives(include_removable=True):
    """获取本机本地磁盘盘符（排除网络盘/光驱，避免卡顿）"""
    drives = []
    try:
        import ctypes
        DRIVE_REMOVABLE, DRIVE_FIXED, DRIVE_CDROM = 2, 3, 5
        allowed = {DRIVE_FIXED}
        if include_removable:
            allowed.add(DRIVE_REMOVABLE)
        for letter in string.ascii_uppercase:
            root = f'{letter}:\\'
            try:
                if not os.path.exists(root):
                    continue
                if ctypes.windll.kernel32.GetDriveTypeW(root) not in allowed:
                    continue
            except Exception:
                pass
            drives.append(root)
        if drives:
            return drives
    except Exception:
        pass
    # 兜底（非 Windows 或 ctypes 不可用）
    for letter in string.ascii_uppercase:
        d = f'{letter}:\\'
        if os.path.exists(d):
            drives.append(d)
    return drives


def looks_like_models_dir(path):
    """判断一个目录是否是 ComfyUI 的 models 目录（含已知子目录）"""
    try:
        entries = os.listdir(path)
    except OSError:
        return False
    for e in entries:
        if e.lower() in KNOWN_MODEL_SUBDIRS and \
                os.path.isdir(os.path.join(path, e)):
            return True
    return False


def iter_directories(root, max_depth=6, cancel=None):
    """深度优先遍历目录（只走目录、带剪枝），yield (dirpath, depth)"""
    root = os.path.abspath(root)
    stack = [(root, 0)]
    while stack:
        path, depth = stack.pop()
        yield path, depth
        if depth >= max_depth:
            continue
        try:
            with os.scandir(path) as it:
                for entry in it:
                    if cancel is not None and cancel.is_set():
                        return
                    if entry.is_dir(follow_symlinks=False) \
                            and not _is_pruned(entry.name):
                        stack.append((entry.path, depth + 1))
        except OSError:
            continue


def discover_model_dirs(drives=None, max_depth=6, cancel=None, progress=None):
    """
    在磁盘上查找所有形如 ComfyUI models 的目录
    返回: [models 目录绝对路径, ...]
    """
    if drives is None:
        drives = get_fixed_drives()
    found = []
    seen = set()
    scanned = 0
    for drive in drives:
        for dirpath, depth in iter_directories(drive, max_depth, cancel):
            if cancel is not None and cancel.is_set():
                return found
            scanned += 1
            if progress and scanned % 2000 == 0:
                try:
                    progress(dirpath)
                except Exception:
                    pass
            name = os.path.basename(dirpath).lower()
            if name == 'models' and looks_like_models_dir(dirpath) \
                    and has_model_files(dirpath):
                real = os.path.normpath(dirpath)
                if real not in seen:
                    seen.add(real)
                    found.append(real)
    return found


def has_model_files(directory, limit=1):
    """目录（递归）中是否有模型权重文件"""
    count = 0
    try:
        for root, dirs, files in os.walk(directory):
            for f in files:
                if os.path.splitext(f)[1].lower() in MODEL_EXTENSIONS:
                    count += 1
                    if count >= limit:
                        return True
    except OSError:
        return False
    return count > 0


def read_configured_roots():
    """
    读取 ComfyUI Desktop / portable 的配置文件，得到安装根目录列表
    覆盖:
      %APPDATA%\\ComfyUI\\config.json          (basePath)
      %APPDATA%\\ComfyUI\\extra_models_config.yaml  (base_path)
      ~\\Documents\\ComfyUI\\extra_model_paths.yaml   (base_path)
      ~\\ComfyUI\\extra_model_paths.yaml
    """
    candidates = []
    appdata = os.environ.get('APPDATA') or ''
    home = os.path.expanduser('~')
    if appdata:
        candidates.append(os.path.join(appdata, 'ComfyUI', 'config.json'))
        candidates.append(os.path.join(appdata, 'ComfyUI', 'extra_models_config.yaml'))
    candidates.append(os.path.join(home, 'Documents', 'ComfyUI', 'config.json'))
    candidates.append(os.path.join(home, 'Documents', 'ComfyUI', 'extra_model_paths.yaml'))
    candidates.append(os.path.join(home, 'Documents', 'ComfyUI', 'extra_models_config.yaml'))
    candidates.append(os.path.join(home, 'ComfyUI', 'extra_model_paths.yaml'))

    roots = []
    seen = set()

    def add(p):
        if not p:
            return
        p = os.path.normpath(os.path.expandvars(p))
        base = os.path.basename(p).lower()
        # 配置里可能写的是 custom_nodes / models 子路径，回溯到安装根
        if base in ('custom_nodes', 'models'):
            p = os.path.dirname(p)
        if p not in seen and os.path.isdir(p):
            seen.add(p)
            roots.append(p)

    for cfg in candidates:
        if not os.path.isfile(cfg):
            continue
        try:
            with open(cfg, 'r', encoding='utf-8', errors='ignore') as f:
                text = f.read()
        except OSError:
            continue

        if cfg.lower().endswith('.json'):
            try:
                data = json.loads(text)
            except Exception:
                continue
            add(data.get('basePath') or data.get('base_path'))
        else:
            # 轻量解析 YAML：抓取 base_path 值
            for line in text.splitlines():
                line = line.split('#', 1)[0].strip()
                low = line.lower()
                if low.startswith('base_path:'):
                    val = line.split(':', 1)[1].strip().strip('"\'')
                    if val:
                        add(val)

    return roots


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
        normalized = path_lower.replace('\\', '/')
        for subdir in KNOWN_MODEL_SUBDIRS:
            if f'/{subdir}/' in normalized:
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
    """扫描器：位置发现、扫描和索引管理"""

    def __init__(self, index_path='model_index.json'):
        self.index_path = Path(index_path)
        self.models = []      # List[ModelEntry]
        self.model_dirs = []  # 已扫描的 models 目录列表
        self.comfyui_root = None

    # ---------- 位置发现 ----------

    def find_comfyui_quick(self, start_dirs=None):
        """
        快速探测 ComfyUI 安装位置（有界探测，绝不遍历整个盘根，秒级返回）
        做法: 在候选目录下只检查白名单名字的文件夹，命中即返回
        """
        import sys
        bases = []

        if start_dirs is None:
            bases.append(os.getcwd())
            if getattr(sys, 'frozen', False):
                bases.append(os.path.dirname(os.path.abspath(sys.executable)))
            bases.append(os.path.expanduser('~'))
            # 当前目录的上级目录（最多 4 层）
            for parent in list(Path.cwd().parents)[:4]:
                bases.append(str(parent))
            # 每个固定磁盘的根
            for drive in get_fixed_drives():
                bases.append(drive)
        else:
            bases = list(start_dirs)

        checked = set()

        def is_root(d, require_files=True):
            """d 是 ComfyUI 根：有 models 子目录且实际存在模型文件"""
            if d in checked or not os.path.isdir(d):
                return False
            checked.add(d)
            models = os.path.join(d, 'models')
            if not os.path.isdir(models):
                return False
            if not (looks_like_models_dir(models) or
                    os.path.exists(os.path.join(d, 'main.py')) or
                    os.path.exists(os.path.join(d, 'run_nvidia_gpu.bat'))):
                return False
            if require_files and not has_model_files(models):
                return False
            return True

        # 0) 环境变量指定的位置优先
        env_root = os.environ.get('COMFYUI_PATH')
        if env_root and is_root(os.path.normpath(env_root)):
            self.comfyui_root = os.path.normpath(env_root)
            return self.comfyui_root

        # 1) 读取 ComfyUI Desktop / portable 配置（最准确）
        for cfg_root in read_configured_roots():
            if is_root(cfg_root):
                self.comfyui_root = cfg_root
                return cfg_root

        for base in bases:
            base = os.path.normpath(os.path.abspath(base))
            # 2) base 本身就是 ComfyUI 根
            if is_root(base):
                self.comfyui_root = base
                return base
            # 3) 白名单子目录（含 portable 两层结构）
            for name in COMMON_INSTALL_NAMES:
                sub = os.path.join(base, name)
                if is_root(sub):
                    self.comfyui_root = sub
                    return sub
                for name2 in COMMON_INSTALL_NAMES:
                    sub2 = os.path.join(sub, name2)
                    if is_root(sub2):
                        self.comfyui_root = sub2
                        return sub2

        return None

    def _root_from(self, models_dir):
        """models 目录 → ComfyUI 根目录"""
        return os.path.dirname(os.path.normpath(models_dir))

    def resolve_target(self, path):
        """
        把用户选择的任意目录解析为可扫描目标
        返回: (comfyui_root 或 None, [models 目录列表])
        兼容: 根目录 / portable 目录 / models 目录 / 任意含模型的目录
        """
        p = os.path.normpath(os.path.abspath(path))
        if not os.path.isdir(p):
            return None, []

        name = os.path.basename(p).lower()

        # 1) 选的就是 models 目录
        if name == 'models' or looks_like_models_dir(p):
            return self._root_from(p), [p]

        # 2) 标准 ComfyUI 根（直接有 models 子目录）
        models_dir = os.path.join(p, 'models')
        if os.path.isdir(models_dir):
            return p, [models_dir]

        # 3) portable 根：里面有 ComfyUI / ComfyUI_windows_portable 等子目录
        try:
            entries = os.listdir(p)
        except OSError:
            entries = []
        for e in entries:
            if _is_pruned(e):
                continue
            sub = os.path.join(p, e)
            if os.path.isdir(sub) and os.path.isdir(os.path.join(sub, 'models')):
                return sub, [os.path.join(sub, 'models')]

        # 4) 兜底：当作普通目录，递归扫描其中的模型文件
        return None, [p]

    # ---------- 扫描 ----------

    def scan_directory(self, directory, recursive=True):
        """扫描指定目录下的模型文件"""
        directory = Path(directory)
        if not directory.exists():
            return []

        found = []
        iterator = directory.rglob('*') if recursive else directory.iterdir()

        for item in iterator:
            try:
                if item.is_file() and item.suffix.lower() in MODEL_EXTENSIONS \
                        and not item.name.startswith('.'):
                    found.append(ModelEntry(item))
            except (OSError, PermissionError):
                continue

        return found

    def scan_comfyui(self, comfyui_root):
        """扫描 ComfyUI 根目录下的 models"""
        models_dir = Path(comfyui_root) / 'models'
        return self.scan_directory(models_dir)

    # ---------- 索引 ----------

    def build_index(self, comfyui_root=None, model_dirs=None, extra_dirs=None):
        """构建完整索引"""
        self.models = []

        if comfyui_root and os.path.isdir(comfyui_root):
            self.comfyui_root = os.path.normpath(comfyui_root)
            self.models.extend(self.scan_comfyui(self.comfyui_root))
            mdir = os.path.normpath(os.path.join(self.comfyui_root, 'models'))
            self.model_dirs = [mdir]
        elif model_dirs:
            self.comfyui_root = self._root_from(model_dirs[0])
            self.model_dirs = []

        if model_dirs:
            seen_dirs = set(self.model_dirs)
            for d in model_dirs:
                d = os.path.normpath(d)
                if d in seen_dirs:
                    continue
                seen_dirs.add(d)
                self.model_dirs.append(d)
                self.models.extend(self.scan_directory(d))

        if extra_dirs:
            for d in extra_dirs:
                self.models.extend(self.scan_directory(d))

        # 按完整路径去重
        seen = {}
        for m in self.models:
            seen.setdefault(m.path.lower(), m)
        self.models = list(seen.values())

        return self.models

    def discover_on_disk(self, drives=None, max_depth=6, cancel=None,
                         progress=None):
        """全盘搜索 ComfyUI models 目录并建立索引"""
        dirs = discover_model_dirs(drives, max_depth, cancel, progress)
        if dirs:
            self.build_index(model_dirs=dirs)
            if self.models:
                self.save_index()
        return dirs

    def save_index(self, path=None):
        """保存索引到 JSON"""
        save_path = Path(path) if path else Path(self.index_path)
        data = {
            'comfyui_root': self.comfyui_root,
            'model_dirs': self.model_dirs,
            'scan_time': datetime.now().isoformat(),
            'models': [m.to_dict() for m in self.models],
        }
        save_path.parent.mkdir(parents=True, exist_ok=True)
        with open(save_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return str(save_path)

    def load_index(self, path=None):
        """从 JSON 加载索引"""
        load_path = Path(path) if path else self.index_path
        if not load_path.exists():
            return False

        try:
            with open(load_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            return False

        self.comfyui_root = data.get('comfyui_root')
        self.model_dirs = data.get('model_dirs', [])
        self.models = [ModelEntry.from_dict(d) for d in data.get('models', [])]
        return True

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
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    scanner = ModelScanner()
    root = scanner.find_comfyui_quick()
    print(f"快速探测 ComfyUI 根目录: {root}")
    if root:
        models = scanner.build_index(comfyui_root=root)
    else:
        print("快速探测失败，执行全盘搜索（可能需要 1-2 分钟）...")
        dirs = scanner.discover_on_disk()
        print(f"发现 {len(dirs)} 个 models 目录, {len(scanner.models)} 个模型")
        models = scanner.models
    print(f"共索引 {len(models)} 个模型文件")
    for m in models[:10]:
        print(f"  [{m.model_type}] {m.filename}")
