"""Create a disposable Gradle consumer. Never replace an installed or published artifact."""
from pathlib import Path
import argparse
import shutil

INPUTS = Path(__file__).resolve().parents[2] / 'contracts/inputs'
PLUGIN = 'com.kotlinorm.kronos-gradle-plugin'
VERSION = '0.5.0'


def install(repo, artifact, jar=None):
    """Use a local project-only Maven repository and the public Gradle plugin marker."""
    group = 'com.kotlinorm' if jar else PLUGIN
    folder = repo.joinpath(*group.split('.'), artifact, VERSION)
    folder.mkdir(parents=True)
    base = folder / f'{artifact}-{VERSION}'
    extra = ''
    if jar:
        shutil.copyfile(jar, str(base) + '.jar')
    else:
        extra = f'''<packaging>pom</packaging><dependencies><dependency>
          <groupId>com.kotlinorm</groupId><artifactId>kronos-gradle-plugin</artifactId>
          <version>{VERSION}</version></dependency></dependencies>'''
    Path(str(base) + '.pom').write_text(f'''<project xmlns="http://maven.apache.org/POM/4.0.0">
      <modelVersion>4.0.0</modelVersion><groupId>{group}</groupId>
      <artifactId>{artifact}</artifactId><version>{VERSION}</version>{extra}</project>''')


def create(args):
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    repo = root / 'repo'
    install(repo, 'kronos-compiler-plugin', args.compiler)
    install(repo, 'kronos-gradle-plugin', args.gradle)
    install(repo, PLUGIN + '.gradle.plugin')
    for jar in ('core', 'syntax'):
        shutil.copyfile(getattr(args, jar), root / f'kronos-{jar}.jar')
    for file in ('gradlew', 'gradle/wrapper/gradle-wrapper.properties', 'gradle/wrapper/gradle-wrapper.jar'):
        (root / file).parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(args.wrapper / file, root / file)
    modules = []
    if args.binary:
        shutil.copyfile(args.binary, root / 'binary-entity.jar')
    for case in args.cases:
        if not case.startswith('OI-') or not case[3:].isdigit():
            raise ValueError(case)
        role = {'OI-044': 'edit-0', 'OI-047': 'surviving'}.get(case, 'editor')
        if case == 'OI-041' and not args.binary:
            raise ValueError('Supply a compiled BinaryPerson dependency with --binary')
        shutil.copytree(INPUTS / case / role, root / case / 'src/main/kotlin')
        modules.append(f'include("{case}")')
    (root / 'settings.gradle.kts').write_text('''pluginManagement {
    repositories {
        maven { url = uri("repo"); content { includeGroup("com.kotlinorm"); includeGroup("com.kotlinorm.kronos-gradle-plugin") } }
        gradlePluginPortal()
        mavenCentral()
    }
}
rootProject.name = "KronosNativeAcceptance"
''' + '\n'.join(modules) + '\n')
    apply = '' if args.control else '    apply(plugin = "com.kotlinorm.kronos-gradle-plugin")'
    (root / 'build.gradle.kts').write_text('''plugins {
    kotlin("jvm") version "2.5.0" apply false
    id("com.kotlinorm.kronos-gradle-plugin") version "0.5.0" apply false
}
subprojects {
    apply(plugin = "org.jetbrains.kotlin.jvm")
''' + apply + '''
    repositories {
        maven { url = rootProject.uri("repo"); content { includeGroup("com.kotlinorm") } }
        mavenCentral()
    }
    dependencies {
        "implementation"(files(rootProject.file("kronos-core.jar"), rootProject.file("kronos-syntax.jar")))
        "implementation"("org.jetbrains.kotlinx:kotlinx-datetime:0.8.0")
        if (project.name == "OI-041") "implementation"(files(rootProject.file("binary-entity.jar")))
    }
    tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile>().configureEach {
        compilerOptions.freeCompilerArgs.addAll("-Xcollection-literals", "-Xcontext-parameters", "-Xcontext-sensitive-resolution")
    }
}
''')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('output', 'wrapper', 'compiler', 'gradle', 'core', 'syntax'):
        parser.add_argument('--' + arg, type=Path, required=True)
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--control', action='store_true')
    parser.add_argument('--cases', nargs='+', default=['OI-002', 'OI-005', 'OI-032'])
    create(parser.parse_args())
