# -*- coding: utf-8 -*-
"""
ComfyUI 模型查找器 - Tkinter GUI
简洁好用的桌面界面
"""

import os
import sys
import threading
import subprocess
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# 确保可以导入同级模块
sys.path.insert(0, str(Path(__file__).parent))

from app import ModelFinderApp


class ModelFinderGUI:
    """GUI 主窗口"""
    
    APP_TITLE = "ComfyUI 模型查找器 v1.0"
    WINDOW_SIZE = (900, 650)
    
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(self.APP_TITLE)
        self.root.geometry(f"{self.WINDOW_SIZE[0]}x{self.WINDOW_SIZE[1]}")
        self.root.minsize(750, 500)
        
        # 初始化应用逻辑
        self.app = None
        self._init_app()
        
        # UI 状态
        self._search_after_id = None
        self._online_thread = None
        self._results = []  # 本地搜索结果 [(item, score), ...]
        self._online_results = {}
        
        self._build_ui()
        self._refresh_status()
    
    def _init_app(self):
        """在后台初始化应用"""
        self.root.config(cursor='watch')
        self.root.update()
        
        def init():
            try:
                self.app = ModelFinderApp()
            except Exception as e:
                print(f"初始化错误: {e}")
                self.app = None
        
        t = threading.Thread(target=init, daemon=True)
        t.start()
        self.root.after(100, self._check_init)
    
    def _check_init(self):
        """检查初始化是否完成"""
        if self.app is None:
            self.root.after(100, self._check_init)
        else:
            self.root.config(cursor='')
            self._refresh_status()
            stats = self.app.get_stats()
            self.status_var.set(
                f"就绪 | {stats['total_models']} 个模型 | "
                f"ComfyUI: {stats['comfyui_root']}"
            )
    
    def _build_ui(self):
        """构建界面"""
        # 顶部搜索区
        top_frame = ttk.Frame(self.root, padding=10)
        top_frame.pack(fill=tk.X)
        
        ttk.Label(top_frame, text="🔍 模型搜索:").pack(side=tk.LEFT)
        
        # 搜索框（支持自动补全）
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(top_frame, textvariable=self.search_var, width=40, font=('', 11))
        self.search_entry.pack(side=tk.LEFT, padx=(5, 5), fill=tk.X, expand=True)
        self.search_entry.bind('<KeyRelease>', self._on_search_key)
        self.search_entry.bind('<FocusOut>', lambda e: self._hide_suggestions())
        self.search_entry.bind('<Tab>', self._autocomplete_tab)
        self.search_entry.bind('<Return>', self._do_search)
        
        # 自动补全弹出框
        self.suggestion_box = None
        
        # 搜索按钮
        ttk.Button(top_frame, text="搜索", command=self._do_search).pack(side=tk.LEFT, padx=2)
        
        # 在线搜索按钮
        ttk.Button(top_frame, text="🌐 在线", command=self._do_online_search).pack(side=tk.LEFT, padx=2)
        
        # 重新扫描按钮
        ttk.Button(top_frame, text="🔄 重扫", command=self._rescan).pack(side=tk.LEFT, padx=2)
        
        # 设置按钮
        ttk.Button(top_frame, text="⚙️", width=3, command=self._show_settings).pack(side=tk.LEFT, padx=2)
        
        # 结果区域 - Notebook (选项卡)
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # 本地结果 Tab
        local_frame = ttk.Frame(notebook)
        notebook.add(local_frame, text="📂 本地结果")
        
        self._build_local_results(local_frame)
        
        # 在线结果 Tab
        online_frame = ttk.Frame(notebook)
        notebook.add(online_frame, text="🌐 在线来源")
        
        self._build_online_results(online_frame)
        
        # 状态栏
        self.status_var = tk.StringVar(value="正在加载...")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)
    
    def _build_local_results(self, parent):
        """构建本地结果显示区域"""
        # 工具栏
        toolbar = ttk.Frame(parent)
        toolbar.pack(fill=tk.X, pady=(5, 5))
        
        ttk.Label(toolbar, text="点击下方结果可打开文件或文件夹").pack(side=tk.LEFT)
        ttk.Button(toolbar, text="打开文件夹", command=self._open_folder).pack(side=tk.RIGHT, padx=2)
        ttk.Button(toolbar, text="在资源管理器中显示", command=self._reveal_file).pack(side=tk.RIGHT, padx=2)
        
        # Treeview 结果表
        columns = ('filename', 'model_type', 'size', 'match', 'path')
        self.tree = ttk.Treeview(parent, columns=columns, show='headings', height=15)
        
        # 设置列
        self.tree.heading('filename', text='文件名')
        self.tree.heading('model_type', text='类型')
        self.tree.heading('size', text='大小')
        self.tree.heading('match', text='匹配度')
        self.tree.heading('path', text='路径')
        
        self.tree.column('filename', width=280, anchor=tk.W)
        self.tree.column('model_type', width=110, anchor=tk.CENTER)
        self.tree.column('size', width=90, anchor=tk.E)
        self.tree.column('match', width=100, anchor=tk.W)
        self.tree.column('path', width=300, anchor=tk.W)
        
        # 滚动条
        yscroll = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        
        # 双击事件
        self.tree.bind('<Double-1>', lambda e: self._reveal_file())
        self.tree.bind('<Return>', lambda e: self._reveal_file())
    
    def _build_online_results(self, parent):
        """构建在线结果显示区域"""
        # 提示标签
        tip = ttk.Label(parent, text="提示：在线搜索需要联网，会查询 HuggingFace 和 GitHub", foreground='gray')
        tip.pack(pady=(10, 5))
        
        # 框架容器
        container = ttk.Frame(parent)
        container.pack(fill=tk.BOTH, expand=True)
        
        # HuggingFace 部分
        hf_frame = ttk.LabelFrame(container, text="HuggingFace", padding=5)
        hf_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        hf_columns = ('name', 'downloads', 'url')
        self.hf_tree = ttk.Treeview(hf_frame, columns=hf_columns, show='headings', height=6)
        self.hf_tree.heading('name', text='模型名')
        self.hf_tree.heading('downloads', text='下载量')
        self.hf_tree.heading('url', text='链接')
        self.hf_tree.column('name', width=300, anchor=tk.W)
        self.hf_tree.column('downloads', width=100, anchor=tk.E)
        self.hf_tree.column('url', width=300, anchor=tk.W)
        
        hf_yscroll = ttk.Scrollbar(hf_frame, orient=tk.VERTICAL, command=self.hf_tree.yview)
        self.hf_tree.configure(yscrollcommand=hf_yscroll.set)
        self.hf_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        hf_yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.hf_tree.bind('<Double-1>', lambda e: self._open_online_url(self.hf_tree))
        
        # GitHub 部分
        gh_frame = ttk.LabelFrame(container, text="GitHub / 其他来源", padding=5)
        gh_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        gh_columns = ('name', 'source', 'url')
        self.gh_tree = ttk.Treeview(gh_frame, columns=gh_columns, show='headings', height=6)
        self.gh_tree.heading('name', text='名称')
        self.gh_tree.heading('source', text='来源')
        self.gh_tree.heading('url', text='链接')
        self.gh_tree.column('name', width=300, anchor=tk.W)
        self.gh_tree.column('source', width=100, anchor=tk.CENTER)
        self.gh_tree.column('url', width=300, anchor=tk.W)
        
        gh_yscroll = ttk.Scrollbar(gh_frame, orient=tk.VERTICAL, command=self.gh_tree.yview)
        self.gh_tree.configure(yscrollcommand=gh_yscroll.set)
        self.gh_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        gh_yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.gh_tree.bind('<Double-1>', lambda e: self._open_online_url(self.gh_tree))
        
        # 操作按钮
        btn_frame = ttk.Frame(parent)
        btn_frame.pack(fill=tk.X, pady=5)
        ttk.Button(btn_frame, text="打开选中链接", command=self._open_selected_online).pack(side=tk.RIGHT, padx=2)
        ttk.Label(btn_frame, text="双击链接行或选中后点击打开").pack(side=tk.RIGHT, padx=5)
    
    # ===== 事件处理 =====
    
    def _on_search_key(self, event):
        """搜索框按键事件（带防抖）"""
        if self._search_after_id:
            self.root.after_cancel(self._search_after_id)
        
        query = self.search_var.get().strip()
        
        if len(query) >= 2:
            # 先显示自动补全建议
            self._show_suggestions(query)
        
        # 防抖 300ms 后搜索
        self._search_after_id = self.root.after(300, self._do_search)
    
    def _show_suggestions(self, query):
        """显示自动补全建议"""
        if not self.app or not self.app.searcher:
            return
        
        suggestions = self.app.autocomplete(query, max_suggestions=8)
        if not suggestions:
            self._hide_suggestions()
            return
        
        # 创建弹出列表
        if self.suggestion_box:
            self.suggestion_box.destroy()
        
        x = self.search_entry.winfo_rootx()
        y = self.search_entry.winfo_rooty() + self.search_entry.winfo_height()
        
        self.suggestion_box = tk.Listbox(
            self.root, height=len(suggestions), width=40,
            relief=tk.SOLID, borderwidth=1,
            font=('', 10), activestyle='dotbox'
        )
        self.suggestion_box.place(x=x, y=y)
        
        for s in suggestions:
            self.suggestion_box.insert(tk.END, s)
        
        self.suggestion_box.bind('<ButtonRelease-1>', self._select_suggestion)
        self.suggestion_box.bind('<Escape>', lambda e: self._hide_suggestions())
        self.suggestion_box.bind('<FocusOut>', lambda e: self._hide_suggestions())
        
        # 让搜索框保持焦点
        self.search_entry.focus_set()
    
    def _hide_suggestions(self):
        """隐藏建议列表"""
        if self.suggestion_box:
            self.suggestion_box.destroy()
            self.suggestion_box = None
    
    def _select_suggestion(self, event):
        """选择一个补全建议"""
        if not self.suggestion_box:
            return
        selection = self.suggestion_box.curselection()
        if selection:
            value = self.suggestion_box.get(selection[0])
            self.search_var.set(value)
            self._hide_suggestions()
            self._do_search()
    
    def _autocomplete_tab(self, event):
        """Tab 键自动补全"""
        if not self.suggestion_box:
            self._show_suggestions(self.search_var.get())
            return 'break'
        
        selection = self.suggestion_box.curselection()
        if selection:
            idx = selection[0]
            next_idx = (idx + 1) % self.suggestion_box.size()
        else:
            next_idx = 0
        
        self.suggestion_box.selection_clear(0, tk.END)
        self.suggestion_box.selection_set(next_idx)
        self.suggestion_box.see(next_idx)
        return 'break'
    
    def _do_search(self, event=None):
        """执行本地搜索"""
        self._hide_suggestions()
        
        if not self.app:
            messagebox.showinfo("提示", "应用正在初始化，请稍候...")
            return
        
        query = self.search_var.get().strip()
        if not query:
            self._clear_results()
            self.status_var.set("请输入搜索关键词")
            return
        
        self.status_var.set(f"搜索中: '{query}'")
        self.root.config(cursor='watch')
        self.root.update()
        
        try:
            self._results = self.app.search_local(query)
            self._update_local_results()
        finally:
            self.root.config(cursor='')
        
        stats = self.app.get_stats()
        if self._results:
            top_match = self._results[0][0].get('filename', '') if self._results else ''
            self.status_var.set(
                f"找到 {len(self._results)} 个本地匹配 | "
                f"最佳: {top_match}"
            )
        else:
            self.status_var.set(
                f"本地未找到 '{query}'，试试 '🌐 在线搜索' 或 '🔄 重扫'"
            )
    
    def _do_online_search(self):
        """执行在线搜索（异步）"""
        if not self.app:
            return
        
        query = self.search_var.get().strip()
        if not query:
            messagebox.showinfo("提示", "请先输入搜索关键词")
            return
        
        self.status_var.set(f"在线搜索中: '{query}' ...")
        self.root.config(cursor='watch')
        self._clear_online_results()
        
        def search_thread():
            try:
                results = self.app.search_online(query)
                self.root.after(0, self._update_online_results, results, query)
            except Exception as e:
                self.root.after(0, self._online_search_error, str(e))
        
        self._online_thread = threading.Thread(target=search_thread, daemon=True)
        self._online_thread.start()
    
    def _update_local_results(self):
        """更新本地搜索结果显示"""
        # 清空
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        if not self._results:
            # 添加一行提示
            self.tree.insert('', tk.END, values=(
                '(未找到)', '', '', '', ''
            ))
            return
        
        for item, score in self._results:
            score_bar = self.app._score_to_bar(score)
            try:
                size = self.app.scanner.format_size(item.get('size_bytes'))
            except Exception:
                size = '-'
            
            self.tree.insert('', tk.END, values=(
                item.get('filename', ''),
                item.get('model_type', ''),
                size,
                score_bar,
                item.get('path', ''),
            ))
    
    def _clear_results(self):
        """清空结果"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._results = []
    
    def _update_online_results(self, results, query):
        """更新在线搜索结果"""
        self.root.config(cursor='')
        
        self._online_results = results
        
        # HuggingFace
        for item in self.hf_tree.get_children():
            self.hf_tree.delete(item)
        
        for r in results.get('huggingface', []):
            self.hf_tree.insert('', tk.END, values=(
                r.get('name', ''),
                f"{r.get('downloads', 0):,}",
                r.get('url', ''),
            ))
        
        # GitHub 和其他
        for item in self.gh_tree.get_children():
            self.gh_tree.delete(item)
        
        for r in results.get('github', []):
            self.gh_tree.insert('', tk.END, values=(
                r.get('name', ''),
                'GitHub',
                r.get('url', ''),
            ))
        
        for r in results.get('known_repos', []):
            self.gh_tree.insert('', tk.END, values=(
                r.get('name', ''),
                r.get('note', 'Known'),
                r.get('url', ''),
            ))
        
        # Civitai 快捷链接
        civitai_url = results.get('civitai_url', '')
        if civitai_url:
            self.gh_tree.insert('', tk.END, values=(
                f"Civitai 搜索 '{query}'",
                'Civitai',
                civitai_url,
            ))
        
        total = len(results.get('huggingface', [])) + len(results.get('github', []))
        self.status_var.set(
            f"在线搜索完成: {total} 个结果 | "
            f"Civitai / 已知仓库也有链接"
        )
    
    def _clear_online_results(self):
        """清空在线结果"""
        for item in self.hf_tree.get_children():
            self.hf_tree.delete(item)
        for item in self.gh_tree.get_children():
            self.gh_tree.delete(item)
    
    def _online_search_error(self, error_msg):
        """在线搜索出错"""
        self.root.config(cursor='')
        self.status_var.set(f"在线搜索出错: {error_msg}")
    
    # ===== 操作按钮 =====
    
    def _open_folder(self):
        """打开选中文件所在文件夹"""
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("提示", "请先选中一行")
            return
        
        item = self.tree.item(selection[0])
        path = item['values'][4]  # path 列
        
        if not path or path == '(未找到)':
            messagebox.showwarning("警告", "该结果没有路径")
            return
        
        if not self.app.open_folder(path):
            messagebox.showerror("错误", f"无法打开: {path}")
    
    def _reveal_file(self):
        """在资源管理器中显示文件"""
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("提示", "请先选中一行")
            return
        
        item = self.tree.item(selection[0])
        path = item['values'][4]  # path 列
        
        if not path or path == '(未找到)':
            messagebox.showwarning("警告", "该结果没有路径")
            return
        
        if not os.path.exists(path):
            # 可能路径部分匹配，尝试找包含文件的目录
            if not self.app.open_folder(path):
                messagebox.showerror("错误", f"文件不存在: {path}")
            return
        
        self.app.reveal_file(path)
    
    def _open_selected_online(self):
        """打开选中的在线链接"""
        # 优先从 hf_tree 选
        for tree in [self.hf_tree, self.gh_tree]:
            selection = tree.selection()
            if selection:
                self._open_online_url(tree)
                return
        
        messagebox.showinfo("提示", "请先选中一行")
    
    def _open_online_url(self, tree):
        """打开在线链接"""
        selection = tree.selection()
        if not selection:
            return
        
        item = tree.item(selection[0])
        url = item['values'][-1]  # 最后一列是 URL
        
        if url and url.startswith('http'):
            webbrowser.open(url)
        else:
            messagebox.showwarning("警告", "无效的链接")
    
    def _rescan(self):
        """重新扫描 ComfyUI"""
        if not self.app:
            return
        
        comfyui_root = filedialog.askdirectory(
            title="选择 ComfyUI 根目录 (包含 main.py 的那个文件夹)",
            initialdir=self.app.scanner.comfyui_root or os.path.expanduser('~')
        )
        
        if not comfyui_root:
            return
        
        self.status_var.set(f"正在扫描: {comfyui_root} ...")
        self.root.config(cursor='watch')
        self.root.update()
        
        try:
            found = self.app.rescan(comfyui_root=comfyui_root)
            stats = self.app.get_stats()
            
            if found:
                messagebox.showinfo(
                    "完成",
                    f"扫描完成！\n\n"
                    f"找到 {stats['total_models']} 个模型文件\n"
                    f"总大小: {stats['total_size']}\n\n"
                    f"类型分布:\n" + 
                    "\n".join(f"  - {k}: {v} 个" for k, v in stats['type_counts'].items())
                )
            else:
                messagebox.showwarning(
                    "警告",
                    f"在 {comfyui_root} 下没有找到模型文件。\n\n"
                    f"请确认目录结构是否正确（应有 models/ 子目录）。"
                )
        finally:
            self.root.config(cursor='')
            self._refresh_status()
    
    def _refresh_status(self):
        """刷新状态栏"""
        if not self.app:
            return
        
        stats = self.app.get_stats()
        self.status_var.set(
            f"就绪 | {stats['total_models']} 个模型 | "
            f"ComfyUI: {stats['comfyui_root']}"
        )
    
    def _show_settings(self):
        """显示设置对话框"""
        SettingsDialog(self.root, self.app, self._on_settings_save)
    
    def _on_settings_save(self):
        """设置保存回调"""
        self._refresh_status()
    
    # ===== 主循环 =====
    
    def run(self):
        self.root.mainloop()


class SettingsDialog:
    """设置对话框"""
    
    def __init__(self, parent, app, on_save=None):
        self.app = app
        self.on_save = on_save
        
        self.dialog = tk.Toplevel(parent)
        self.dialog.title("⚙️ 设置")
        self.dialog.geometry("500x450")
        self.dialog.transient(parent)
        self.dialog.grab_set()
        
        self._build()
    
    def _build(self):
        """构建设置界面"""
        config = self.app.config
        
        # ComfyUI 路径
        path_frame = ttk.LabelFrame(self.dialog, text="ComfyUI 位置", padding=10)
        path_frame.pack(fill=tk.X, padx=10, pady=5)
        
        self.comfyui_path_var = tk.StringVar(value=config.get('comfyui_root') or '')
        path_entry = ttk.Entry(path_frame, textvariable=self.comfyui_path_var, width=50)
        path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        ttk.Button(path_frame, text="浏览...", command=self._browse_comfyui).pack(side=tk.LEFT)
        
        # 额外搜索目录
        extra_frame = ttk.LabelFrame(self.dialog, text="额外搜索目录", padding=10)
        extra_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        list_frame = ttk.Frame(extra_frame)
        list_frame.pack(fill=tk.BOTH, expand=True)
        
        self.extra_listbox = tk.Listbox(list_frame, height=8)
        self.extra_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        extra_yscroll = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.extra_listbox.yview)
        self.extra_listbox.configure(yscrollcommand=extra_yscroll.set)
        extra_yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        
        # 填充已有目录
        for d in config.get('extra_dirs', []):
            self.extra_listbox.insert(tk.END, d)
        
        extra_btn_frame = ttk.Frame(extra_frame)
        extra_btn_frame.pack(fill=tk.X, pady=5)
        
        ttk.Button(extra_btn_frame, text="添加目录", command=self._add_extra_dir).pack(side=tk.LEFT)
        ttk.Button(extra_btn_frame, text="移除选中", command=self._remove_extra_dir).pack(side=tk.LEFT, padx=5)
        
        # API Tokens（可选）
        token_frame = ttk.LabelFrame(self.dialog, text="API Tokens (可选，提高在线搜索限流)", padding=10)
        token_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Label(token_frame, text="GitHub Token:").grid(row=0, column=0, sticky=tk.W)
        self.github_token_var = tk.StringVar(value=config.get('github_token') or '')
        ttk.Entry(token_frame, textvariable=self.github_token_var, show='*', width=40).grid(row=0, column=1, padx=5)
        
        ttk.Label(token_frame, text="HF Token:").grid(row=1, column=0, sticky=tk.W, pady=(5, 0))
        self.hf_token_var = tk.StringVar(value=config.get('huggingface_token') or '')
        ttk.Entry(token_frame, textvariable=self.hf_token_var, show='*', width=40).grid(row=1, column=1, padx=5, pady=(5, 0))
        
        # 按钮
        btn_frame = ttk.Frame(self.dialog)
        btn_frame.pack(fill=tk.X, padx=10, pady=10)
        
        ttk.Button(btn_frame, text="保存", command=self._save).pack(side=tk.RIGHT, padx=5)
        ttk.Button(btn_frame, text="取消", command=self.dialog.destroy).pack(side=tk.RIGHT)
    
    def _browse_comfyui(self):
        path = filedialog.askdirectory(
            title="选择 ComfyUI 根目录",
            initialdir=self.comfyui_path_var.get() or os.path.expanduser('~')
        )
        if path:
            self.comfyui_path_var.set(path)
    
    def _add_extra_dir(self):
        path = filedialog.askdirectory(title="添加额外搜索目录")
        if path:
            self.extra_listbox.insert(tk.END, path)
    
    def _remove_extra_dir(self):
        selection = self.extra_listbox.curselection()
        if selection:
            self.extra_listbox.delete(selection[0])
    
    def _save(self):
        """保存配置并重新扫描"""
        self.app.config['comfyui_root'] = self.comfyui_path_var.get() or None
        self.app.config['extra_dirs'] = list(self.extra_listbox.get(0, tk.END))
        self.app.config['github_token'] = self.github_token_var.get() or None
        self.app.config['huggingface_token'] = self.hf_token_var.get() or None
        
        # 更新搜索器的 token
        self.app.github.github_token = self.app.config['github_token']
        self.app.github.huggingface_token = self.app.config['huggingface_token']
        
        self.app.save_config()
        
        # 重新扫描
        self.dialog.config(cursor='watch')
        self.app.rescan(
            comfyui_root=self.app.config.get('comfyui_root'),
            extra_dirs=self.app.config.get('extra_dirs'),
        )
        self.dialog.config(cursor='')
        
        if self.on_save:
            self.on_save()
        
        self.dialog.destroy()
        messagebox.showinfo("完成", "设置已保存，索引已更新。")


def main():
    """程序入口"""
    app = ModelFinderGUI()
    app.run()


if __name__ == '__main__':
    main()
