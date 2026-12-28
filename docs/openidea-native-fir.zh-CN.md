# OpenIDEA 与 Kronos FIR

OpenIDEA 导入 Gradle 项目时，原生 Kotlin LSP 从项目编译器插件路径加载 Kronos FIR。投影类型、字段补全、悬浮和诊断由同一份 Kotlin 会话提供。开发环境与[版本要求](../README.md)保持一致。

在 `row.uid` 的 `uid` 上执行 **Kronos: Inspect Projected Field** 查看类型和投影表达式，或用 **Kronos: Go to Projection Source** 选中对应表达式。投影类型定义由编译器插件生成只读 Kotlin 文件。宿主插件只使用当前工程内的来源位置。

[安装与 Gradle 配置](../INSTALL.md) · [语言服务验证](../tests/native/README.md) · [桌面验证](../tests/host/README.md)
