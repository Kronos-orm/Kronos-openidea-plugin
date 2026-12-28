# Kronos ORM for OpenIDEA 0.5.0

[中文安装说明](#中文安装说明)

Use OpenIDEA 0.1.63 or later (plugin API 1.26), JDK 21, Python 3.10+ and curl. This release analyzes one trusted Kotlin/JVM module with Kronos ORM 0.5.0 and Kotlin 2.5.0.

In **Settings → Plugins** install and enable [Kotlin Toolchain 0.1.13](https://github.com/springeye/kotlin-toolchain/releases/tag/v0.1.13) (`springeye.kotlin-toolchain`). OpenIDEA blocks Kronos if this plugin is missing, disabled or at a different version. The Kotlin language server is configured separately.

Extract the ZIP to a permanent directory outside your project. Open a terminal in the extracted directory. Set `JAVA_HOME` to JDK 21 and replace the sample path with your module.

### Windows x64 (PowerShell)

```powershell
python -I setup.py "C:\Projects\my-module"
```

### macOS

```bash
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
python3 -I setup.py "/path/to/my-module"
```

### Linux

```bash
python3 -I setup.py "/path/to/my-module"
```

Setup verifies Maven Central downloads against SHA-256 and saves the module, Python and JDK paths next to the launcher. Keep this directory private. Run setup again if those paths change. For extra module dependencies, append absolute JAR paths to `KRONOS_PROJECT_CP` in `launcher.json`, separated by `;` on Windows or `:` on macOS and Linux.

### Install in the editor

1. Install **Kronos ORM for Kotlin** in **Settings → Plugins**. For offline installation, choose **Install Plugin from Package File…** and select the enclosed `kronos-orm.kotlin-0.5.0.oiplugin`.
2. In **Settings → Plugins → Kronos ORM for Kotlin → Permissions**, select the executable for `process:kronos-openidea`. Approve only the supplied `bin/kronos-openidea.exe` on Windows or `bin/kronos-openidea` on macOS and Linux for the trusted project.
3. Start OpenIDEA normally and open a Kotlin file in that module. OpenIDEA launches the service automatically. Check **Settings → Languages & Frameworks → Language Servers** for `kronos-openidea`. Keep the regular Kotlin service enabled. For the example below, invoke completion after `row.` to see `uid` and `name`.

An independent Kotlin server can report unresolved generated properties. See [language service modes](https://github.com/Kronos-orm/Kronos-openidea-plugin/blob/0.5.0/README.md#kotlin-language-service) for optional delegation. To remove, uninstall the plugin in OpenIDEA, quit the application and delete the extracted directory.

## 中文安装说明

适用于 Windows x64、macOS 和 Linux。需要 OpenIDEA 0.1.63 或更高版本、JDK 21、Python 3.10 以上版本和 curl。项目使用 Kotlin 2.5.0 和 Kronos ORM 0.5.0，一次配置一个受信任的 Kotlin/JVM 模块。

1. 在 **设置 → 插件** 中安装并启用 [Kotlin Toolchain 0.1.13](https://github.com/springeye/kotlin-toolchain/releases/tag/v0.1.13)（`springeye.kotlin-toolchain`）。缺少该插件、版本不匹配或禁用它时，OpenIDEA 会阻止 Kronos 启动。Kotlin 语言服务器单独配置。
2. 将 ZIP 解压到项目外的个人目录。设置 `JAVA_HOME` 指向 JDK 21，在解压目录中按上方对应系统的命令运行一次 `setup.py`，将示例路径替换为模块路径。脚本会下载并校验依赖，保存模块、Python 和 JDK 路径。
3. 在 **设置 → 插件** 中安装 Kronos ORM for Kotlin。离线安装可选择 **从包文件安装**，打开解压出的 `kronos-orm.kotlin-0.5.0.oiplugin`。
4. 在插件权限中为当前项目选择并授权 `process:kronos-openidea`。Windows 选择 `bin/kronos-openidea.exe`，macOS 和 Linux 选择 `bin/kronos-openidea`。
5. 正常打开 OpenIDEA，进入该模块的 Kotlin 文件，服务会自动启动。保留原有 Kotlin 服务。模块或运行环境路径变化后重新执行第 2 步。额外依赖可追加到 `launcher.json` 的 `KRONOS_PROJECT_CP`，Windows 路径以分号分隔，其他系统用冒号。

独立运行的 Kotlin 服务可能对投影字段重复报错。[查看配置与使用示例](https://kotlinorm.com/documentation/zh-CN/resources/openidea/)。卸载时先在 OpenIDEA 移除插件，再退出应用并删除解压目录。

## Projection example

Enable `-Xcollection-literals` in the project. With a mapped Person entity, completion after `row.` should include `uid` and `name`.

```kotlin
val row = Person().select { [it.id.alias("uid"), it.name] }.first()
val uid: Int? = row.uid
```
