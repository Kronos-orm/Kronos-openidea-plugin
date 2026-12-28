"""Create a disposable Gradle consumer of the published snapshot, without a local mirror."""
import argparse
from pathlib import Path
import shutil

INPUTS = Path(__file__).resolve().parents[2] / 'contracts/inputs'
VERSION = '0.5.1-SNAPSHOT'
REPOSITORY = 'https://central.sonatype.com/repository/maven-snapshots/'


def create(args):
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    for file in ('gradlew', 'gradle/wrapper/gradle-wrapper.properties', 'gradle/wrapper/gradle-wrapper.jar'):
        (root / file).parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(args.wrapper / file, root / file)
    if args.binary:
        shutil.copyfile(args.binary, root / 'binary-entity.jar')
    modules = []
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
        maven("REPO") { content { includeGroup("com.kotlinorm"); includeGroup("com.kotlinorm.kronos-gradle-plugin") } }
        gradlePluginPortal()
        mavenCentral()
    }
}
dependencyResolutionManagement {
    repositories {
        maven("REPO") { content { includeGroup("com.kotlinorm") } }
        mavenCentral()
    }
}
rootProject.name = "KronosNativeAcceptance"
'''.replace('REPO', REPOSITORY) + '\n'.join(modules) + '\n')
    apply = '' if args.control else '    apply(plugin = "com.kotlinorm.kronos-gradle-plugin")'
    (root / 'build.gradle.kts').write_text(('''plugins {
    kotlin("jvm") version "2.5.0" apply false
    id("com.kotlinorm.kronos-gradle-plugin") version "VERSION" apply false
}
subprojects {
    apply(plugin = "org.jetbrains.kotlin.jvm")
''' + apply + '''
    dependencies {
        "implementation"("com.kotlinorm:kronos-core:VERSION")
        if (project.name == "OI-041") "implementation"(files(rootProject.file("binary-entity.jar")))
    }
    tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile>().configureEach {
        compilerOptions.freeCompilerArgs.addAll("-Xcollection-literals", "-Xcontext-parameters", "-Xcontext-sensitive-resolution")
    }
}
''').replace('VERSION', VERSION))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--wrapper', type=Path, required=True)
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--control', action='store_true')
    parser.add_argument('--cases', nargs='+', default=['OI-002', 'OI-005', 'OI-032'])
    create(parser.parse_args())
