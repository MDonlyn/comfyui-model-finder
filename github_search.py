# -*- coding: utf-8 -*-
"""
GitHub 模型搜索集成
当本地找不到时，从 GitHub/HuggingFace/Civitai 等来源查找
"""

import re
import json
import urllib.request
import urllib.parse
import urllib.error
from typing import List, Dict, Optional


# 常用模型仓库索引（ComfyUI 常用）
KNOWN_MODEL_REPOS = {
    'checkpoints': [
        {'owner': 'runwayml', 'repo': 'stable-diffusion-v1-5', 'note': 'SD 1.5 官方'},
        {'owner': 'stabilityai', 'repo': 'stable-diffusion-xl-base-1.0', 'note': 'SDXL 1.0 官方'},
        {'owner': 'stabilityai', 'repo': 'stable-diffusion-2-1', 'note': 'SD 2.1 官方'},
    ],
    'vae': [
        {'owner': 'stabilityai', 'repo': 'sd-vae-ft-mse', 'note': '官方 VAE'},
    ],
    'controlnet': [
        {'owner': 'lllyasviel', 'repo': 'ControlNet', 'note': 'ControlNet 官方'},
    ],
    'loras': [
        {'owner': 'kohya-ss', 'repo': 'sd-scripts', 'note': 'LoRA 训练'},
    ],
}

# HuggingFace URL 模板
HF_SEARCH_URL = "https://huggingface.co/api/models?search={query}&limit={limit}"
HF_MODEL_URL = "https://huggingface.co/{repo_id}"

# Civitai URL（需要 API key 才好搜索，这里用网页搜索）
CIVITAI_SEARCH_URL = "https://civitai.com/search/models?query={query}"

# GitHub Search API
GITHUB_SEARCH_URL = "https://api.github.com/search/code?q={query}+extension:safetensors+extension:ckpt&per_page={limit}"
GITHUB_FILE_URL = "https://github.com/{owner}/{repo}/blob/main/{path}"


class GitHubModelSearcher:
    """GitHub 及其他来源的模型搜索"""
    
    def __init__(self, github_token: Optional[str] = None, 
                 huggingface_token: Optional[str] = None):
        """
        初始化
        github_token: GitHub Personal Access Token (可选，提高限流)
        huggingface_token: HuggingFace Token (可选)
        """
        self.github_token = github_token
        self.huggingface_token = huggingface_token
    
    def _make_request(self, url: str, headers: Dict = None, timeout: int = 10) -> Optional[dict]:
        """发起 HTTP 请求"""
        try:
            hdrs = {
                'User-Agent': 'ComfyUIModelFinder/1.0',
                'Accept': 'application/json',
            }
            if headers:
                hdrs.update(headers)
            
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            # 403 可能是限流
            if e.code == 403:
                print(f"  [WARN] 请求被限流: {url}")
            return None
        except urllib.error.URLError as e:
            print(f"  [ERR] 网络错误: {e}")
            return None
        except Exception as e:
            print(f"  [ERR] 未知错误: {e}")
            return None
    
    def search_huggingface(self, query: str, limit: int = 10) -> List[Dict]:
        """在 HuggingFace 搜索模型"""
        encoded_query = urllib.parse.quote(query)
        url = HF_SEARCH_URL.format(query=encoded_query, limit=limit)
        
        headers = {}
        if self.huggingface_token:
            headers['Authorization'] = f'Bearer {self.huggingface_token}'
        
        data = self._make_request(url, headers)
        if not data:
            return []
        
        results = []
        for model in data:
            results.append({
                'name': model.get('modelId', ''),
                'repo_id': model.get('modelId', ''),
                'url': HF_MODEL_URL.format(repo_id=model.get('modelId', '')),
                'downloads': model.get('downloads', 0),
                'likes': model.get('likes', 0),
                'tags': model.get('tags', []),
                'source': 'huggingface',
            })
        
        # 按下载量排序
        results.sort(key=lambda x: x.get('downloads', 0), reverse=True)
        return results[:limit]
    
    def search_github(self, query: str, limit: int = 10) -> List[Dict]:
        """在 GitHub 搜索代码文件"""
        encoded_query = urllib.parse.quote(query)
        url = GITHUB_SEARCH_URL.format(query=encoded_query, limit=limit)
        
        headers = {}
        if self.github_token:
            headers['Authorization'] = f'token {self.github_token}'
        
        data = self._make_request(url, headers)
        if not data or 'items' not in data:
            return []
        
        results = []
        for item in data['items'][:limit]:
            repo = item.get('repository', {})
            results.append({
                'name': item.get('name', ''),
                'path': item.get('path', ''),
                'repo_name': repo.get('full_name', ''),
                'url': item.get('html_url', ''),
                'source': 'github',
            })
        
        return results
    
    def get_known_repo_links(self, model_name: str) -> List[Dict]:
        """检查是否匹配已知仓库"""
        links = []
        model_lower = model_name.lower()
        
        for model_type, repos in KNOWN_MODEL_REPOS.items():
            for repo in repos:
                # 检查模型名是否暗示这个仓库
                hint = repo['repo'].lower().replace('stable-diffusion-', 'sd')
                if hint in model_lower or model_lower in hint:
                    links.append({
                        'name': f"可能匹配: {repo['repo']}",
                        'repo_name': f"{repo['owner']}/{repo['repo']}",
                        'url': f"https://github.com/{repo['owner']}/{repo['repo']}",
                        'note': repo['note'],
                        'source': 'known_repo',
                        'model_type': model_type,
                    })
        
        return links
    
    def search_all(self, query: str, limit: int = 15) -> Dict[str, List[Dict]]:
        """所有来源一起搜索"""
        results = {
            'huggingface': [],
            'github': [],
            'known_repos': self.get_known_repo_links(query),
            'civitai_url': CIVITAI_SEARCH_URL.format(query=urllib.parse.quote(query)),
        }
        
        # HuggingFace（更可靠）
        print(f"  搜索 HuggingFace: {query}")
        results['huggingface'] = self.search_huggingface(query, limit=limit)
        
        # GitHub（可能限流）
        print(f"  搜索 GitHub: {query}")
        results['github'] = self.search_github(query, limit=limit // 2)
        
        return results
    
    def format_download_url(self, repo_id: str, filename: str = None) -> str:
        """生成直接下载链接"""
        if filename:
            # HuggingFace 直接下载
            return f"https://huggingface.co/{repo_id}/resolve/main/{filename}?download=true"
        else:
            return f"https://huggingface.co/{repo_id}"


if __name__ == '__main__':
    # 测试
    searcher = GitHubModelSearcher()
    
    print("=== 测试 HuggingFace 搜索 'dreamshaper' ===")
    results = searcher.search_huggingface('dreamshaper', limit=5)
    for r in results:
        print(f"  {r['name']} - {r['downloads']} downloads")
    
    print("\n=== 已知仓库匹配 'sdxl' ===")
    for r in searcher.get_known_repo_links('sdxl'):
        print(f"  {r['name']} -> {r['url']}")
