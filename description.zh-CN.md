## 在 Kotlin 编辑器里查看 Kronos ORM 投影

用 `select` 定义字段别名后，可以补全属性、查看推断类型并跳转到生成的声明。例如，写下 `it.id.alias("uid")` 后，在 `row.uid` 上打开快速文档，即可查看属性的类型和可空性。

Kronos FIR 在编辑器中标出聚合嵌套、窗口函数和标量子查询的用法错误。普通 Kotlin 代码仍由 Kotlin LSP 提供支持。

### 配置

安装 **0.5.0** 启动器，为受信任的 Kotlin 2.5.0 模块配置同版本 Kronos 编译器插件。在 **设置 → 插件** 中允许 **process:kronos-openidea**，选择启动器文件。打开 Kotlin 文件后，在状态栏的语言服务器菜单中确认 **kronos-openidea** 正在运行。
