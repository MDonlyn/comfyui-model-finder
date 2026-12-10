# -*- coding: utf-8 -*-
"""
模糊搜索引擎
支持子串匹配、拼写容错、自动补全
"""

import re
from difflib import SequenceMatcher
from typing import List, Tuple


class FuzzySearcher:
    """模糊搜索引擎"""
    
    def __init__(self, items: List[dict] = None):
        """
        初始化搜索器
        items: 字典列表，每个字典需要有 'name' 或 'filename' 字段
        """
        self.items = items or []
        self._build_index()
    
    def _build_index(self):
        """构建搜索索引（预处理）"""
        self._normalized = []
        for item in self.items:
            name = item.get('name', '')
            filename = item.get('filename', '')
            # 归一化：小写 + 去除下划线和空格
            normalized_name = self._normalize(name)
            normalized_filename = self._normalize(filename)
            # 提取关键字 tokens
            tokens = self._extract_tokens(name)
            self._normalized.append({
                'item': item,
                'norm_name': normalized_name,
                'norm_filename': normalized_filename,
                'tokens': tokens,
            })
    
    def _normalize(self, text: str) -> str:
        """归一化文本"""
        if not text:
            return ''
        # 转小写
        text = text.lower()
        # 替换常见分隔符为空格
        text = re.sub(r'[_\-\.\s]+', ' ', text)
        # 去掉扩展名
        text = re.sub(r'\.(safetensors|ckpt|pt|pth|bin|gguf|onnx)$', '', text, flags=re.IGNORECASE)
        return text.strip()
    
    def _extract_tokens(self, text: str) -> List[str]:
        """提取关键字 token"""
        if not text:
            return []
        text = self._normalize(text)
        # 拆分 camelCase
        text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)
        tokens = text.split()
        return [t for t in tokens if len(t) > 1]
    
    def search(self, query: str, top_k: int = 20, 
               min_score: float = 0.0, 
               require_local: bool = True) -> List[Tuple[dict, float]]:
        """
        搜索模型
        query: 查询字符串
        top_k: 返回前 K 个结果
        min_score: 最低匹配分数 (0-1)
        require_local: 是否只返回本地模型
        返回: [(item, score), ...]
        """
        if not query or not self.items:
            return []
        
        norm_query = self._normalize(query)
        query_tokens = self._extract_tokens(query)
        
        results = []
        
        for idx, entry in enumerate(self._normalized):
            if require_local and not entry['item'].get('path'):
                continue
            
            score = self._compute_score(norm_query, query_tokens, entry)
            if score >= min_score:
                results.append((entry['item'], score))
        
        # 按分数排序
        results.sort(key=lambda x: x[1], reverse=True)
        
        return results[:top_k]
    
    def _compute_score(self, norm_query, query_tokens, entry) -> float:
        """计算匹配分数"""
        scores = []
        
        # 1. 完全匹配
        if norm_query == entry['norm_name'] or norm_query == entry['norm_filename']:
            return 1.0
        
        # 2. 子串匹配（名称）
        if norm_query in entry['norm_name']:
            # 根据位置打分：开头命中更高
            pos = entry['norm_name'].find(norm_query)
            name_len = len(entry['norm_name'])
            position_bonus = 1.0 - (pos / max(name_len, 1)) * 0.3
            length_ratio = min(len(norm_query) / max(name_len, 1), 1.0)
            scores.append(0.85 * position_bonus + 0.15 * length_ratio)
        elif norm_query in entry['norm_filename']:
            pos = entry['norm_filename'].find(norm_query)
            name_len = len(entry['norm_filename'])
            position_bonus = 1.0 - (pos / max(name_len, 1)) * 0.3
            length_ratio = min(len(norm_query) / max(name_len, 1), 1.0)
            scores.append(0.75 * position_bonus + 0.15 * length_ratio)
        
        # 3. Token 匹配
        if query_tokens:
            matched_tokens = 0
            for qt in query_tokens:
                for token in entry['tokens']:
                    if qt == token:
                        matched_tokens += 1
                        break
                    if token.startswith(qt) or qt.startswith(token):
                        matched_tokens += 0.7
                        break
            
            token_score = matched_tokens / len(query_tokens) if query_tokens else 0
            scores.append(token_score * 0.7)
        
        # 4. 模糊相似度（拼写容错）
        similarity = SequenceMatcher(None, norm_query, entry['norm_name']).ratio()
        scores.append(similarity * 0.6)
        
        # 取最高分
        return max(scores) if scores else 0.0
    
    def autocomplete(self, partial: str, max_suggestions: int = 10) -> List[str]:
        """
        自动补全建议
        partial: 部分输入
        max_suggestions: 最大建议数
        返回: 补全建议列表
        """
        if not partial:
            return []
        
        norm_partial = self._normalize(partial)
        suggestions = []
        seen = set()
        
        for entry in self._normalized:
            # 检查名称开头
            if entry['norm_name'].startswith(norm_partial):
                name = entry['item'].get('name', '')
                if name not in seen:
                    suggestions.append(name)
                    seen.add(name)
            # 检查 token 开头
            for token in entry['tokens']:
                if token.startswith(norm_partial) and len(norm_partial) >= 2:
                    if token not in seen:
                        suggestions.append(token)
                        seen.add(token)
        
        return suggestions[:max_suggestions]


if __name__ == '__main__':
    # 测试
    test_items = [
        {'name': 'sd_xl_base_1.0', 'filename': 'sd_xl_base_1.0.safetensors', 'path': '/models/checkpoints/'},
        {'name': 'v1-5-pruned-emaonly', 'filename': 'v1-5-pruned-emaonly.safetensors', 'path': '/models/checkpoints/'},
        {'name': 'dreamshaper_8', 'filename': 'dreamshaper_8.safetensors', 'path': '/models/checkpoints/'},
        {'name': 'ControlNet-v1-1', 'filename': 'control_v11p_sd15_canny.pth', 'path': '/models/controlnet/'},
        {'name': 'EasyNegative', 'filename': 'EasyNegative.safetensors', 'path': '/models/embeddings/'},
    ]
    
    searcher = FuzzySearcher(test_items)
    
    print("=== 搜索 'sd' ===")
    for item, score in searcher.search('sd', top_k=5):
        print(f"  [{score:.2f}] {item['filename']}")
    
    print("\n=== 搜索 'xl' ===")
    for item, score in searcher.search('xl', top_k=5):
        print(f"  [{score:.2f}] {item['filename']}")
    
    print("\n=== 自动补全 'cont' ===")
    for s in searcher.autocomplete('cont'):
        print(f"  {s}")
