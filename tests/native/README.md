# Kotlin LSP 原生验证

本目录的 Python 程序仅作离线夹具生成器和 LSP 测试客户端。运行时由 OpenIDEA 自带的 Kotlin LSP 读取 Gradle 工程。不要将测试客户端注册成语言服务器。

## 构建隔离候选

使用 JDK 21、Kotlin 2.5.0、Gradle 8.14.3、OpenIDEA 0.1.62 自带的 Kotlin LSP 271.6135.0。先用对应主仓源码生成常规编译器插件、Gradle 插件、Core 与 Syntax JVM JAR。CLI 插件必须包含与候选源码相同的 FIR 工具类，使用未签名的本地构建。

以下命令从本插件仓库根目录执行。ORM 指向主仓对应工作树，LAB 是仓外实验目录，SDK 指向已安装的 kotlin-server-271.6135.0，COMPILER_CP 是 Kotlin 2.5.0 embeddable 的完整启动类路径。WRAPPER 指向现成的 Gradle wrapper 目录。输出文件和工程目录须为新路径。

```sh
python3 "$ORM/kronos-compiler-plugin/scripts/package_ils271.py" \
  --cli "$CLI" --stdlib "$STDLIB" --compiler-cp "$COMPILER_CP" \
  --sdk "$SDK" --output "$LAB/candidate.jar"

python3 tests/native/project.py --output "$LAB/consumer" --wrapper "$WRAPPER" \
  --compiler "$LAB/candidate.jar" --gradle "$GRADLE_PLUGIN" \
  --core "$CORE" --syntax "$SYNTAX"

(cd "$LAB/consumer" && ./gradlew --offline :OI-002:compileKotlin)
python3 tests/native/probe.py "$SDK/../bin/kotlin-lsp" "$LAB/consumer" > "$LAB/result.jsonl"
python3 tests/native/check.py "$LAB/result.jsonl"
```

本地 Maven 仓库只存在于测试工程下，包含按 0.5.0 源码版本构造的实验制品和 Gradle 插件标记。不要上传、签名或复制到本机 Maven 仓库。首次使用需具备 Kotlin JVM 插件和 kotlinx-datetime 的 Gradle 缓存。直接检查冷启动时另建未编译的 consumer。对照工程增加 `--control`，关闭 Kronos 插件的应用，验证时给 check.py 也传入 `--control`。

## 结果判定

- 等待一个临时未解析引用产生真实错误后再恢复源文件，避免把索引期间返回的空列表当成成功。所有编辑只通过 didChange 发送，工程文件保持原样。
- 检查行类型、属性可空性、精确补全、缺失字段、别名变化、撤销。测试客户端只将官方函数级修复返回的本文件编辑作用于内存副本，再检查错误消失和撤销后恢复。桌面快捷键需另测。
- 原始 JSONL 可能包含本机文件路径，留在仓外。仅有 mock URI 不能证明 OpenIDEA 可以打开只读声明。
- 大组夹具通过 project.py 的 `--cases` 传入 OI-001 至 OI-048，另用 `--binary` 提供由 OI-041 的 BinaryPerson.kt 单独编译的依赖。用 matrix.py 代替 probe.py 采集。matched 仅表示对应 LSP 断言成立。多步编辑、跨项目释放、窗口实际导航和 OI-049 的配置操作留在宿主验收清单。
