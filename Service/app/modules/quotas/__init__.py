"""最小配额原语：在现有周期桶上做 reserve → commit/release。

额度值不硬编码：桶缺失时用配置项创建；配置缺失则保持 QUOTA_NOT_CONFIGURED 业务错误。
"""
