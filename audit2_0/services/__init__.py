"""下载、存储、批次编排、失败落盘。

注意：这里刻意不做子模块的 eager import。
原先在此导入 services.batch，而 batch 又导入 pipeline.audit，
pipeline.audit 再导入 services.fingerprint，就会形成
services → batch → pipeline → services 的循环导入。

业务代码本来都写成 `from services.store import init_db` 这种直连子模块的形式，
没有任何地方依赖本包的快捷导出，因此惰性化是安全且必要的。
"""
