"""Build include-what-you-use as a self-contained binary for one platform.

include-what-you-use (IWYU) is built inside the LLVM source tree, with the
same flags that cpp-linter/clang-tools-static-binaries uses for clang-tidy:
fully static on Linux, only system libraries on macOS, the static C runtime
on Windows. Both sources are pinned in sources.json: the LLVM release tarball
by its sha256, IWYU by the commit of its release tag.

    python iwyu_build.py --platform linux-amd64   # build into binaries/binary-<platform>/
    python iwyu_build.py platforms                # list the platforms

In CI, binary-wheels.yml runs it on each platform's own runner
([tool.wheels.binaries] in pyproject.toml) and hands binaries/ to the wheel
build (hatch_build.py), which reads it from the same place.

The binary looks for clang's builtin headers (stddef.h, ...) in
../lib/clang/<LLVM major>/include, relative to itself
(IWYU_RESOURCE_RELATIVE_TO=iwyu). The wheels put them there; see
hatch_build.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform as host
import shutil
import struct
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCES = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
WORK = ROOT / ".cache" / "build"
OUTPUT = ROOT / "binaries"

LLVM_URL = (
    "https://github.com/llvm/llvm-project/releases/download/"
    "llvmorg-{version}/llvm-project-{version}.src.tar.xz"
)
IWYU_REPO = "https://github.com/include-what-you-use/include-what-you-use"
TARGET = "include-what-you-use"

# LLVM, clang and IWYU only; no tests, no optional libraries, so the binary
# needs nothing from the system. Only the native LLVM target is built: IWYU
# parses code and never generates any.
COMMON_ARGS = [
    "-DBUILD_SHARED_LIBS=OFF",
    "-DLLVM_ENABLE_PROJECTS=clang",
    "-DLLVM_EXTERNAL_PROJECTS=iwyu",
    "-DIWYU_RESOURCE_RELATIVE_TO=iwyu",
    "-DCMAKE_BUILD_TYPE=MinSizeRel",
    "-DLLVM_INCLUDE_TESTS=OFF",
    "-DLLVM_INCLUDE_BENCHMARKS=OFF",
    "-DLLVM_INCLUDE_EXAMPLES=OFF",
    "-DCLANG_INCLUDE_TESTS=OFF",
    "-DLLVM_ENABLE_ZLIB=OFF",
    "-DLLVM_ENABLE_ZSTD=OFF",
    "-DLLVM_ENABLE_LIBXML2=OFF",
    # Keep this repository's commit out of the version string.
    "-DLLVM_APPEND_VC_REV=OFF",
]

LINUX_ARGS = [
    "-DLLVM_BUILD_STATIC=ON",
    "-DCMAKE_CXX_FLAGS=-s -flto",
]

MACOS_ARGS = [
    (
        "-DCMAKE_CXX_FLAGS=-static-libgcc -static-libstdc++ -flto "
        "-ffunction-sections -fdata-sections"
    ),
    "-DCMAKE_EXE_LINKER_FLAGS=-Wl,-dead_strip",
    "-DCMAKE_OSX_DEPLOYMENT_TARGET=11.0",
]

WINDOWS_ARGS = [
    "-DCMAKE_CXX_FLAGS=/MP",
    "-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded",
]

# platform: (LLVM target, generator arguments, platform arguments, compilers)
PLATFORMS: dict[str, tuple[str, list[str], list[str], tuple[str, str] | None]] = {
    "linux-amd64": ("X86", [], LINUX_ARGS, ("gcc-10", "g++-10")),
    "linux-arm64": ("AArch64", [], LINUX_ARGS, ("gcc-10", "g++-10")),
    "macos-amd64": ("X86", [], MACOS_ARGS, ("gcc-14", "g++-14")),
    "macos-arm64": ("AArch64", [], MACOS_ARGS, ("gcc-14", "g++-14")),
    "windows-amd64": ("X86", ["-Thost=x64"], WINDOWS_ARGS, None),
    "windows-arm64": ("AArch64", ["-Thost=ARM64"], WINDOWS_ARGS, None),
}

# Long paths in LLVM's test inputs that Windows cannot unpack; none is needed.
WINDOWS_EXCLUDES = [
    "clang/test/",
    "llvm/test/",
    "libcxx/test/",
    "libclc/",
]

MACOS_SYSTEM_LIBRARY_DIRS = ("/usr/lib/", "/System/Library/")
WINDOWS_RUNTIME_DLL_PREFIXES = ("msvcp", "vcruntime", "ucrtbase", "api-ms-win-crt-")


def run(cmd: list[str], **kwargs) -> None:
    print(f"\n>>> {' '.join(str(c) for c in cmd)}", flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kwargs)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def host_platform() -> str:
    system = {"linux": "linux", "darwin": "macos", "windows": "windows"}.get(host.system().lower())
    arch = "arm64" if host.machine().lower() in ("arm64", "aarch64") else "amd64"
    return f"{system}-{arch}"


def llvm_major() -> str:
    return SOURCES["llvm"]["version"].split(".")[0]


# --- sources ---------------------------------------------------------------


def unsafe_member(member: tarfile.TarInfo, dest: str) -> str | None:
    """Return why *member* must not be extracted into *dest*, or None."""
    inside = dest + os.sep
    path = os.path.normpath(os.path.join(dest, member.name))
    if os.path.isabs(member.name) or not path.startswith(inside):
        return "its path is outside the target folder"
    if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
        return "it is not a file, folder or link"
    if member.issym() or member.islnk():
        base = os.path.dirname(path) if member.issym() else dest
        target = os.path.normpath(os.path.join(base, member.linkname))
        if os.path.isabs(member.linkname) or not target.startswith(inside):
            return f"it links to {member.linkname}, outside the target folder"
    return None


def fetch_llvm(windows: bool) -> Path:
    """Download, check and unpack the pinned LLVM source release."""
    version, expected = SOURCES["llvm"]["version"], SOURCES["llvm"]["sha256"]
    name = f"llvm-project-{version}.src"
    tarball = WORK / f"{name}.tar.xz"
    source = WORK / name
    WORK.mkdir(parents=True, exist_ok=True)
    if not tarball.exists():
        url = LLVM_URL.format(version=version)
        print(f"Downloading {url}", flush=True)
        urllib.request.urlretrieve(url, tarball.with_suffix(".tmp"))
        tarball.with_suffix(".tmp").rename(tarball)
    actual = sha256_file(tarball)
    if actual != expected:
        raise SystemExit(
            f"{tarball.name}: sha256 {actual} does not match sources.json ({expected})"
        )
    print(f"{tarball.name}: sha256 matches sources.json")
    if source.exists():
        return source

    excludes = [f"{name}/{e}" for e in WINDOWS_EXCLUDES] if windows else []
    dest = str(WORK.resolve())
    print(f"Unpacking {tarball.name}", flush=True)
    with tarfile.open(tarball, "r:xz") as tar:
        members = []
        for member in tar.getmembers():
            if any(member.name.startswith(e) for e in excludes):
                continue
            reason = unsafe_member(member, dest)
            if reason:
                raise SystemExit(f"Refusing to unpack {member.name}: {reason}")
            members.append(member)
        # Every member was checked above.
        tar.extractall(dest, members=members, filter="fully_trusted")
    return source


def fetch_iwyu() -> Path:
    """Clone IWYU at its release tag and check that the tag is the pinned commit."""
    version, commit = SOURCES["iwyu"]["version"], SOURCES["iwyu"]["commit"]
    source = WORK / f"include-what-you-use-{version}"
    if not source.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        run(
            [
                "git",
                "-c",
                "advice.detachedHead=false",
                "clone",
                "--quiet",
                "--depth=1",
                f"--branch={version}",
                IWYU_REPO,
                source,
            ]
        )
    actual = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual != commit:
        raise SystemExit(f"IWYU tag {version} is commit {actual}, sources.json pins {commit}")
    print(f"include-what-you-use {version}: commit matches sources.json")
    return source


# --- checks ----------------------------------------------------------------


def elf_interpreter(path: Path) -> str | None:
    """Return the dynamic loader of the ELF executable *path*, or None if static."""
    with open(path, "rb") as fh:
        header = fh.read(64)
        if header[:4] != b"\x7fELF" or header[4] != 2 or header[5] != 1:
            raise SystemExit(f"{path} is not a 64-bit little-endian ELF file")
        (ph_offset,) = struct.unpack_from("<Q", header, 0x20)
        ph_size, ph_count = struct.unpack_from("<HH", header, 0x36)
        for i in range(ph_count):
            fh.seek(ph_offset + i * ph_size)
            p_type, _, p_offset, _, _, p_filesz = struct.unpack("<IIQQQQ", fh.read(40))
            if p_type == 3:  # PT_INTERP
                fh.seek(p_offset)
                return fh.read(p_filesz).rstrip(b"\0").decode()
    return None


def pe_imports(path: Path) -> list[str]:
    """Return the DLLs in the import table of the Windows executable *path*."""
    data = path.read_bytes()
    (pe_offset,) = struct.unpack_from("<I", data, 0x3C)
    if data[pe_offset : pe_offset + 4] != b"PE\0\0":
        raise SystemExit(f"{path} is not a PE file")
    num_sections, optional_size = struct.unpack_from("<H12xH", data, pe_offset + 6)
    optional = pe_offset + 24
    (magic,) = struct.unpack_from("<H", data, optional)
    data_dirs = optional + (112 if magic == 0x20B else 96)
    (import_rva,) = struct.unpack_from("<I", data, data_dirs + 8)
    sections = [
        struct.unpack_from("<8xIIII", data, optional + optional_size + 40 * i)
        for i in range(num_sections)
    ]

    def file_offset(rva: int) -> int:
        for virtual_size, virtual_address, raw_size, raw_pointer in sections:
            if virtual_address <= rva < virtual_address + max(virtual_size, raw_size):
                return rva - virtual_address + raw_pointer
        raise SystemExit(f"RVA {rva:#x} is outside every section of {path}")

    dlls: list[str] = []
    if import_rva == 0:
        return dlls
    descriptor = file_offset(import_rva)
    while data[descriptor : descriptor + 20] != bytes(20):
        (name_rva,) = struct.unpack_from("<I", data, descriptor + 12)
        name = file_offset(name_rva)
        dlls.append(data[name : data.index(b"\0", name)].decode("ascii"))
        descriptor += 20
    return dlls


def check_dependencies(exe: Path, platform: str) -> None:
    """Fail if *exe* needs a shared library that a clean machine may lack."""
    if platform.startswith("windows"):
        deps = pe_imports(exe)
        bad = [d for d in deps if d.lower().startswith(WINDOWS_RUNTIME_DLL_PREFIXES)]
    elif platform.startswith("macos"):
        output = subprocess.check_output(["otool", "-L", str(exe)], text=True)
        deps = [line.split()[0] for line in output.splitlines() if line[:1] == "\t"]
        bad = [d for d in deps if not d.startswith(MACOS_SYSTEM_LIBRARY_DIRS)]
    else:
        interpreter = elf_interpreter(exe)
        deps = bad = [interpreter] if interpreter else []
    print(f"{exe.name}: {', '.join(deps) or 'no shared libraries'}")
    if bad:
        raise SystemExit(f"{exe.name} needs libraries a clean machine may lack: {', '.join(bad)}")


# --- build -----------------------------------------------------------------


def patch_cmake_implicit_link_macos() -> None:
    """Let Homebrew's CMake recognise libgcc_ext, as clang-tools-static-binaries does."""
    prefix = subprocess.check_output(["brew", "--prefix"], text=True).strip()
    for cmake_file in Path(prefix).rglob("CMakeParseImplicitLinkInfo.cmake"):
        content = cmake_file.read_text()
        patched = content.replace("gcc_eh.*|", "gcc_eh.*|gcc_ext.*|")
        if patched != content:
            print(f"Patching {cmake_file}")
            cmake_file.write_text(patched)


def build(platform: str) -> Path:
    llvm_target, generator, platform_args, compilers = PLATFORMS[platform]
    windows = platform.startswith("windows")
    llvm = fetch_llvm(windows)
    iwyu = fetch_iwyu()
    build_dir = WORK / f"build-{platform}"

    if platform.startswith("macos"):
        patch_cmake_implicit_link_macos()
    args = [
        *generator,
        *COMMON_ARGS,
        *platform_args,
        f"-DLLVM_TARGETS_TO_BUILD={llvm_target}",
        f"-DLLVM_EXTERNAL_IWYU_SOURCE_DIR={iwyu.resolve()}",
    ]
    # CC and CXX override the compilers, e.g. for a local build with another GCC.
    if compilers and not os.environ.get("CC"):
        args += [f"-DCMAKE_C_COMPILER={compilers[0]}"]
    if compilers and not os.environ.get("CXX"):
        args += [f"-DCMAKE_CXX_COMPILER={compilers[1]}"]
    run(["cmake", "-S", llvm / "llvm", "-B", build_dir, *args])
    jobs = ["--config", "MinSizeRel"] if windows else [f"-j{os.cpu_count() or 1}"]
    run(["cmake", "--build", build_dir, *jobs, "--target", TARGET])

    exe_name = TARGET + (".exe" if windows else "")
    built = build_dir / ("MinSizeRel/bin" if windows else "bin") / exe_name
    check_dependencies(built, platform)
    run([built, "--version"])

    out = OUTPUT / f"binary-{platform}"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    shutil.copy2(built, out / exe_name)
    (out / "buildinfo.json").write_text(
        json.dumps(
            {
                "platform": platform,
                "include-what-you-use": SOURCES["iwyu"],
                "llvm": SOURCES["llvm"],
                "cmake_args": args,
                "runner": {
                    "image_os": os.environ.get("ImageOS", ""),
                    "image_version": os.environ.get("ImageVersion", ""),
                },
                "sha256": sha256_file(out / exe_name),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"\nBuilt {out / exe_name}")
    return out / exe_name


def main(argv: list[str]) -> int:
    if argv[:1] == ["platforms"]:
        print("\n".join(PLATFORMS))
        return 0
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--platform",
        choices=list(PLATFORMS),
        default=None,
        help="Platform to build for (default: this machine).",
    )
    args = parser.parse_args(argv)
    build(args.platform or host_platform())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
