# Kronos ORM for Kotlin 0.5.0

[中文安装说明](#中文安装说明)

This preview adds a project-scoped Kotlin FIR language server to OpenIDEA. It targets a single trusted Kotlin/JVM module with Kotlin 2.5.0 and Kronos ORM 0.5.0. Use macOS, OpenIDEA 0.1.62 (plugin API 1.24), JDK 21, Python 3.10+ and curl.

1. Extract the release ZIP to a permanent location outside your project. Fully quit OpenIDEA. From the extracted directory run these commands, replacing the module path.

   ```bash
   export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
   python3 -I setup.py "/absolute/path/to/module"
   source ./env.sh
   /Applications/OpenIDEA.app/Contents/MacOS/openidea
   ```

2. In **Settings → Plugins → Install Plugin from Package File…**, select the enclosed `kronos-orm.kotlin-0.5.0.oiplugin` or `plugin/plugin.toml`. This is an unsigned local package. Review the permission for `process:kronos-openidea` and approve only this directory's `bin/kronos-openidea` for the trusted module.
3. Open the configured module. Check **Settings → Languages & Frameworks → Language Servers** for `kronos-openidea`. Keep the default Kotlin service enabled. Check completion after `row.` in the example below.

Setup downloads pinned JVM dependencies from Maven Central, verifies SHA-256 and writes `lib/` and `env.sh` here. It leaves shell profiles, project files and IDE settings untouched. Keep this directory. For subsequent launches repeat the JAVA_HOME, source and OpenIDEA lines. For additional dependencies append absolute JAR paths to `KRONOS_PROJECT_CP` after sourcing the environment. Only analyze code and dependencies you trust.

The independent Kotlin server can report unresolved generated properties. See [language service modes](https://github.com/Kronos-orm/Kronos-openidea-plugin/blob/v0.5.0/README.md#kotlin-language-service) for optional delegation. To remove, uninstall the plugin in OpenIDEA, quit the application and delete the extracted directory.

## 中文安装说明

此预览版适用于 macOS 上的 OpenIDEA 0.1.62、JDK 21 和 Python 3.10 以上版本。项目需使用 Kotlin 2.5.0 和 Kronos ORM 0.5.0，当前一次配置一个受信任的 Kotlin/JVM 模块。

1. 将 ZIP 解压到项目目录之外的固定位置，完全退出 OpenIDEA。在解压目录运行上面的四行命令，将模块路径改为实际路径。首次配置会通过 curl 从 Maven Central 下载依赖并校验 SHA-256。
2. 打开 **设置 → 插件 → 从包文件安装**，选择解压出的 `kronos-orm.kotlin-0.5.0.oiplugin` 或 `plugin/plugin.toml`。本地包未签名。核对 `process:kronos-openidea` 指向解压目录的 `bin/kronos-openidea`，只为受信任的模块授权。
3. 保留原有 Kotlin 服务，在语言服务器设置中确认 `kronos-openidea` 已启动。下次启动重复第 1、3、4 行命令即可。额外依赖可在加载环境后追加到 `KRONOS_PROJECT_CP`，多个 JAR 的绝对路径用冒号隔开。

独立运行的 Kotlin 服务可能对投影字段重复报错。[查看配置与使用示例](https://kotlinorm.com/#/documentation/zh-CN/resources/openidea)。卸载时先在 OpenIDEA 移除插件，再退出应用并删除解压目录。

## Projection example

Enable `-Xcollection-literals` in the project. With a mapped Person entity, completion after `row.` should include `uid` and `name`.

```kotlin
val row = Person().select { [it.id.alias("uid"), it.name] }.first()
val uid: Int? = row.uid
```
