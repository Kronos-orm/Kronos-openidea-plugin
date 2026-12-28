## 在 Kotlin 编辑器里查看 Kronos ORM 投影

用 `select` 定义字段别名后，可以补全属性、查看推断类型并跳转到生成的声明。例如，写下 `it.id.alias("uid")` 后，在 `row.uid` 上打开快速文档，即可查看属性的类型和可空性。

Kronos FIR 在编辑器中标出聚合嵌套、窗口函数和标量子查询的用法错误。普通 Kotlin 代码仍由 Kotlin LSP 提供支持。

### 配置

需要 OpenIDEA 0.1.63 或更高版本。请先在 **设置 → 插件** 安装并启用 **Kotlin Toolchain 0.1.13**（`springeye.kotlin-toolchain`），版本须完全匹配。

下载 [0.5.0 安装包](https://github.com/Kronos-orm/Kronos-openidea-plugin/releases/download/0.5.0/kronos-openidea-0.5.0.zip)，为受信任的 Kotlin 2.5.0 模块运行一次 `setup.py`，在 **设置 → 插件 → 权限** 中选择并授权随包提供的启动器。打开 Kotlin 文件时，OpenIDEA 会自动启动服务。
