# Kronos ORM for OpenIDEA 0.5.0

[中文安装说明](#中文安装说明)

The ZIP includes the plugin, the launcher and the compiled FIR observer. Use OpenIDEA 0.1.62 (plugin API 1.24), JDK 21, Python 3.10+ and curl. This version analyzes one trusted Kotlin/JVM module with Kronos ORM 0.5.0 and Kotlin 2.5.0.

Extract the ZIP to a permanent directory outside your project. Quit OpenIDEA completely. Open a terminal in the extracted directory. Set `JAVA_HOME` to JDK 21 and replace the sample path with your module.

### Windows x64 (PowerShell)

```powershell
python -I setup.py "C:\Projects\my-module"
. .\env.ps1
openidea.exe
```

### macOS

```bash
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
python3 -I setup.py "/path/to/my-module"
source ./env.sh
/Applications/OpenIDEA.app/Contents/MacOS/openidea
```

### Linux

```bash
python3 -I setup.py "/path/to/my-module"
source ./env.sh
openidea
```

Use the full path to the IDE executable if it is outside PATH. In PowerShell, use `& "C:\path\to\openidea.exe"`. Setup retrieves the exact JVM dependencies from Maven Central, checks SHA-256 and writes a private environment file. For later launches, load that file and start OpenIDEA from the same terminal. Add extra module dependencies to `KRONOS_PROJECT_CP` after loading the environment. Separate absolute JAR paths with a semicolon on Windows or a colon on macOS and Linux.

### Install in the editor

1. Under **Settings → Plugins → Install Plugin from Package File…** select the enclosed `kronos-orm.kotlin-0.5.0.oiplugin` or `plugin/plugin.toml`.
2. This local package is unsigned. Review the permission for `process:kronos-openidea`. Approve only the supplied `bin/kronos-openidea.exe` on Windows or `bin/kronos-openidea` on macOS and Linux for the trusted project.
3. Open the module and check **Settings → Languages & Frameworks → Language Servers** for `kronos-openidea`. Keep the regular Kotlin service enabled. For the example below, invoke completion after `row.` to see `uid` and `name`.

An independent Kotlin server can report unresolved generated properties. See [language service modes](https://github.com/Kronos-orm/Kronos-openidea-plugin/blob/0.5.0/README.md#kotlin-language-service) for optional delegation. To remove, uninstall the plugin in OpenIDEA, quit the application and delete the extracted directory.

## 中文安装说明

适用于 Windows x64、macOS 和 Linux。准备好 OpenIDEA 0.1.62、JDK 21、Python 3.10 以上版本和 curl。项目使用 Kotlin 2.5.0 和 Kronos ORM 0.5.0，一次配置一个受信任的 Kotlin/JVM 模块。

1. 将 ZIP 解压到项目外的固定目录，完全退出 OpenIDEA。在解压目录打开终端，设置 `JAVA_HOME` 指向 JDK 21，按上面对应系统的命令启动，替换模块路径。首次配置会从 Maven Central 下载依赖并校验 SHA-256。
2. 在 **设置 → 插件 → 从包文件安装** 中选择解压出的 `kronos-orm.kotlin-0.5.0.oiplugin` 或 `plugin/plugin.toml`。本地包未签名，只为可信项目授权 `process:kronos-openidea`。Windows 选择 `bin/kronos-openidea.exe`，macOS 和 Linux 选择 `bin/kronos-openidea`。
3. 保留原有 Kotlin 服务，在语言服务器设置中确认 `kronos-openidea` 已启动。下次启动只需在终端加载 `env.ps1` 或 `env.sh` 并启动 IDE。额外依赖可追加到 `KRONOS_PROJECT_CP`，Windows 路径以分号分隔，其他系统用冒号。

独立运行的 Kotlin 服务可能对投影字段重复报错。[查看配置与使用示例](https://kotlinorm.com/documentation/zh-CN/resources/openidea/)。卸载时先在 OpenIDEA 移除插件，再退出应用并删除解压目录。

## Projection example

Enable `-Xcollection-literals` in the project. With a mapped Person entity, completion after `row.` should include `uid` and `name`.

```kotlin
val row = Person().select { [it.id.alias("uid"), it.name] }.first()
val uid: Int? = row.uid
```
