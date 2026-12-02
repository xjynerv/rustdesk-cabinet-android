#!/usr/bin/env python3
"""构建柜机 armv7 APK；同一入口支持 Windows 和 Linux，不依赖 Rust 工具链。"""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / 'flutter/android'
WORK = ROOT / 'cabinet/.work'
PREBUILT = WORK / 'prebuilt'
OUT = ROOT / 'cabinet/out'
UNSIGNED = WORK / 'unsigned.apk'
FLUTTER_VERSION = '3.24.5'
BUILD_TOOLS = '36.0.0'
APK_URL = 'https://github.com/rustdesk/rustdesk/releases/download/1.5.3/rustdesk-1.5.3-armv7-signed.apk'
APK_SHA = '226445bae974399fdeb10ebebd0ee3dc60c8918626b68e26d08470bffaf85b16'
CRATE_URL = 'https://crates.io/api/v1/crates/rustls-platform-verifier-android/0.1.1/download'
CRATE_SHA = 'f87165f0995f63a9fbeea62b64d10b4d9d8e78ec6d7d51fb2125fda7bb36788f'
CERT_SHA = '795099c1f49ef2df77567c42eee2b217355d44349b780d704cb68a160a20f794'
SIGNING_NAMES = ('CABINET_KEYSTORE_BASE64', 'CABINET_KEYSTORE_PASSWORD', 'CABINET_KEY_ALIAS', 'CABINET_KEY_PASSWORD')
VERSION_RE = r'1\.5\.3-cabinet\.[1-9][0-9]{0,5}'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(command, cwd=ROOT, **kwargs):
    return subprocess.run([str(x) for x in command], cwd=cwd, check=True, **kwargs)


def checked_download(local, url, expected):
    """只使用摘要匹配的缓存；下载中断不覆盖现有文件。"""
    if local.is_file() and sha(local.read_bytes()) == expected:
        return local.read_bytes()
    for attempt in range(3):
        try:
            with urlopen(url, timeout=90) as response:
                body = response.read()
            break
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
    if sha(body) != expected:
        raise SystemExit(f'下载制品的 SHA-256 不一致：{local.name}')
    local.parent.mkdir(parents=True, exist_ok=True)
    temp = local.with_suffix('.download')
    temp.write_bytes(body)
    temp.replace(local)
    return body


def safe_write(base, name, data):
    rel = PurePosixPath(name)
    if rel.is_absolute() or '..' in rel.parts or '\\' in name or ':' in name:
        raise SystemExit('上游制品包含非法路径')
    destination = base.joinpath(*rel.parts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)


def prepare(official_apk=None):
    if official_apk:
        body = official_apk.read_bytes()
        if sha(body) != APK_SHA:
            raise SystemExit('本地官方 APK 的 SHA-256 不一致')
    else:
        body = checked_download(WORK / 'cache/official-armv7.apk', APK_URL, APK_SHA)
    crate = checked_download(WORK / 'cache/rustls-android.crate', CRATE_URL, CRATE_SHA)
    if PREBUILT.exists():
        shutil.rmtree(PREBUILT)
    manifest = {}
    with zipfile.ZipFile(io.BytesIO(body)) as apk:
        for name in apk.namelist():
            if re.fullmatch(r'lib/armeabi-v7a/[^/]+\.so', name):
                target = PREBUILT / 'jni/armeabi-v7a', name.rsplit('/', 1)[1]
            elif name.startswith('assets/flutter_assets/') and not name.endswith('/'):
                target = PREBUILT / 'assets', name.removeprefix('assets/')
            else:
                continue
            data = apk.read(name)
            safe_write(*target, data)
            manifest[name] = sha(data)
    if not {'lib/armeabi-v7a/' + name for name in ('libapp.so', 'libflutter.so', 'librustdesk.so', 'libc++_shared.so')} <= manifest.keys():
        raise SystemExit('官方 APK 缺少预期的 armv7 原生库')
    if not any(name.startswith('assets/flutter_assets/') for name in manifest):
        raise SystemExit('官方 APK 缺少 Flutter 资源')
    with tarfile.open(fileobj=io.BytesIO(crate), mode='r:gz') as archive:
        for item in archive.getmembers():
            if '/maven/' in item.name and item.isfile():
                safe_write(PREBUILT / 'rustls-maven', item.name.split('/maven/', 1)[1], archive.extractfile(item).read())
    (WORK / 'official-contents.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(f'官方 APK 与 TLS 依赖已校验，复用 {len(manifest)} 个原生库和 Flutter 资源文件。', flush=True)


def sdk_path():
    sdk = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if sdk is None and os.name == 'nt':
        sdk = Path.home() / 'AppData/Local/Android/Sdk'
    if sdk is None or not (Path(sdk) / 'platforms/android-36/android.jar').is_file():
        raise SystemExit('请设置 ANDROID_HOME，并安装 platforms;android-36 和 build-tools;36.0.0')
    return Path(sdk).resolve()


def android_tool(name):
    extension = ('.bat' if name == 'apksigner' else '.exe') if os.name == 'nt' else ''
    tool = sdk_path() / 'build-tools' / BUILD_TOOLS / (name + extension)
    if not tool.is_file():
        raise SystemExit('请先安装 Android Build Tools ' + BUILD_TOOLS)
    return tool


def locate_flutter(explicit):
    binary = 'flutter.bat' if os.name == 'nt' else 'flutter'
    env_sdk = explicit or os.environ.get('FLUTTER_ROOT')
    entry = Path(env_sdk) / 'bin' / binary if env_sdk else shutil.which(binary)
    if not entry or not Path(entry).is_file():
        raise SystemExit('请将 Flutter 3.24.5 放入 PATH，或传入 --flutter-sdk')
    return Path(entry).resolve()


def check_version(version, code):
    if not re.fullmatch(VERSION_RE, version) or not re.fullmatch(r'[1-9][0-9]{0,9}', code) or int(code) > 2100000000:
        raise SystemExit('版本需为 1.5.3-cabinet.N，versionCode 需为 1 到 2100000000 的整数。')
    return version, code


def verify_reused_parts(apk):
    expected = json.loads((WORK / 'official-contents.json').read_text(encoding='utf-8'))
    with zipfile.ZipFile(apk) as archive:
        names = set(archive.namelist())
        actual_libs = {n for n in names if n.startswith('lib/') and n.endswith('.so')}
        if actual_libs != {n for n in expected if n.startswith('lib/')}:
            raise SystemExit('产物的原生库名单与官方 armv7 APK 不一致')
        for name, digest in expected.items():
            if name not in names or sha(archive.read(name)) != digest:
                raise SystemExit(f'产物中的官方文件不一致：{name}')


def build(args):
    version, code = check_version(args.version, args.version_code)
    flutter = locate_flutter(args.flutter_sdk)
    sdk = sdk_path()
    env = {k: v for k, v in os.environ.items() if k not in SIGNING_NAMES}
    env.update(CI='true', FLUTTER_SUPPRESS_ANALYTICS='true', PUB_HOSTED_URL='https://pub.dev', ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk))
    output = run([flutter, '--version', '--machine'], env=env, capture_output=True, text=True, encoding='utf-8').stdout
    if json.loads(output[output.index('{'):])['frameworkVersion'] != FLUTTER_VERSION:
        raise SystemExit('需要 Flutter ' + FLUTTER_VERSION)
    prepare(args.official_apk)
    run([flutter, 'pub', 'get', '--enforce-lockfile'], cwd=ROOT / 'flutter', env=env)
    flutter_sdk = flutter.parent.parent
    wrapper = flutter_sdk / 'bin/cache/artifacts/gradle_wrapper/gradle/wrapper/gradle-wrapper.jar'
    if not wrapper.is_file():
        run([flutter, 'precache', '--android'], env=env)
    if not wrapper.is_file():
        raise SystemExit('Flutter 缓存中没有 Gradle Wrapper')
    shutil.copyfile(wrapper, ANDROID / 'gradle/wrapper/gradle-wrapper.jar')
    props = (f'sdk.dir={sdk.as_posix()}\nflutter.sdk={flutter_sdk.as_posix()}\nflutter.buildMode=release\n')
    encoded = props.encode('utf-16-be')
    java_units = (int.from_bytes(encoded[i:i + 2], 'big') for i in range(0, len(encoded), 2))
    escaped_props = ''.join(chr(unit) if unit < 128 else f'\\u{unit:04x}' for unit in java_units)
    (ANDROID / 'local.properties').write_text(escaped_props, encoding='ascii')
    gradle_input = ANDROID / 'gradle/wrapper/gradle-wrapper.jar'
    run(['java', '-classpath', gradle_input, 'org.gradle.wrapper.GradleWrapperMain', ':app:testReleaseUnitTest', ':app:assembleRelease',
         '-I', ROOT / 'cabinet/prebuilt.init.gradle', '-Dorg.gradle.jvmargs=-Xmx3072m', '-Ptarget-platform=android-arm',
         '-PcabinetVersion=' + version, '-PcabinetVersionCode=' + code, '--console=plain'], cwd=ANDROID, env=env)
    built = ROOT / 'flutter/build/app/outputs/apk/release/app-release-unsigned.apk'
    verify_reused_parts(built)
    badging = run([android_tool('aapt2'), 'dump', 'badging', built], capture_output=True, text=True, encoding='utf-8').stdout
    package = badging.splitlines()[0]
    for value in ("name='com.carriez.flutter_hbb'", f"versionCode='{code}'", f"versionName='{version}'"):
        if value not in package:
            raise SystemExit('APK 包名或版本不符合请求')
    shutil.copyfile(built, UNSIGNED)
    (WORK / 'build-version.json').write_text(json.dumps([version, code]), encoding='utf-8')


def finalize(args):
    version, code = check_version(args.version, args.version_code)
    if json.loads((WORK / 'build-version.json').read_text(encoding='utf-8')) != [version, code]:
        raise SystemExit('请先构建相同版本的 APK')
    verify_reused_parts(UNSIGNED)
    target = OUT / f'rustdesk-{version}-armv7.apk'
    signed = all(os.environ.get(key) for key in SIGNING_NAMES)
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='rustdesk-apk-') as directory:
        work = Path(directory)
        aligned, verified = work / 'aligned.apk', work / 'verified.apk'
        # APK 对齐后再签名。签名密钥只在临时目录，密码只通过子进程环境读取。
        run([android_tool('zipalign'), '-f', '-P', '16', '4', UNSIGNED, aligned])
        if signed:
            try:
                key_bytes = base64.b64decode(os.environ['CABINET_KEYSTORE_BASE64'].strip(), validate=True)
            except ValueError:
                raise SystemExit('CABINET_KEYSTORE_BASE64 不是有效的 Base64') from None
            keyfile = work / 'release.p12'
            keyfile.write_bytes(key_bytes)
            env = {k: v for k, v in os.environ.items() if k not in ('CABINET_KEYSTORE_BASE64', 'CABINET_KEY_ALIAS')}
            try:
                run([android_tool('apksigner'), 'sign', '--ks', keyfile, '--ks-key-alias', os.environ['CABINET_KEY_ALIAS'],
                     '--ks-pass', 'env:CABINET_KEYSTORE_PASSWORD', '--key-pass', 'env:CABINET_KEY_PASSWORD',
                     '--v1-signing-enabled', 'true', '--v2-signing-enabled', 'true', '--v4-signing-enabled', 'false',
                     '--out', verified, aligned], env=env, capture_output=True)
                text = run([android_tool('apksigner'), 'verify', '--print-certs', verified], capture_output=True, text=True, encoding='utf-8').stdout
            except subprocess.CalledProcessError:
                raise SystemExit('正式签名或验签失败，请检查签名文件、别名和密码。') from None
            certs = re.findall(r'certificate SHA-256 digest:\s*([0-9a-f]{64})', text, re.IGNORECASE)
            if certs != [CERT_SHA]:
                raise SystemExit('正式签名证书与柜屏守护预期指纹不一致，不输出 APK。')
            print(f'正式签名已校验，证书 SHA-256：{CERT_SHA}')
        else:
            verified = aligned
            print('::warning::未配齐四个 CABINET_* Secrets；本次输出未签名 APK，仅用于构建验证，不可装机。')
        verify_reused_parts(verified)
        shutil.copyfile(verified, target)
    (OUT / 'SHA256SUMS.txt').write_text(f'{sha(target.read_bytes())}  {target.name}\n', encoding='ascii', newline='\n')
    if output := os.environ.get('GITHUB_OUTPUT'):
        with open(output, 'a', encoding='utf-8') as f:
            f.write(f'signed={str(signed).lower()}\n')
    print(f'产物：{target}')


def metadata():
    event = os.environ['GITHUB_EVENT_NAME']
    if event == 'workflow_dispatch':
        version, code = check_version(os.environ['INPUT_VERSION'], os.environ['INPUT_VERSION_CODE'])
    else:
        match = re.fullmatch(r'cabinet-(' + VERSION_RE + r')(?:-([1-9][0-9]{0,9}))?', os.environ['GITHUB_REF_NAME'])
        if not match:
            raise SystemExit('标签格式：cabinet-1.5.3-cabinet.1 或 cabinet-1.5.3-cabinet.1-7101')
        version, code = check_version(match[1], match[2] or str(7100 + int(match[1].rsplit('.', 1)[-1])))
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
        f.write(f'version={version}\nversion_code={code}\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for command in ('all', 'build', 'finalize'):
        cmd = sub.add_parser(command)
        cmd.add_argument('--version', default='1.5.3-cabinet.1')
        cmd.add_argument('--version-code', default='7101')
        if command != 'finalize':
            cmd.add_argument('--flutter-sdk', type=Path)
            cmd.add_argument('--official-apk', type=Path)
    sub.add_parser('metadata')
    args = parser.parse_args()
    try:
        if args.action == 'metadata':
            metadata()
        if args.action in ('all', 'build'):
            build(args)
        if args.action in ('all', 'finalize'):
            finalize(args)
    except subprocess.CalledProcessError as error:
        raise SystemExit(f'构建工具失败，退出码 {error.returncode}；见上方工具日志。') from None
