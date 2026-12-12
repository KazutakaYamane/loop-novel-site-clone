"""コンテナが別 UID で読む追跡済みファイルのみ、通常の checkout 権限に戻す。"""
from pathlib import Path
import stat
import subprocess

from plan import require


def restore():
    paths = subprocess.check_output(["git", "ls-files", "-z", "--", "docker", "backend/public"],
                                    text=True).split("\0")
    changed = []
    for name in filter(None, paths):
        path = Path(name)
        root = Path("backend/public") if name.startswith("backend/") else Path("docker")
        require(root in path.parents and not any(p.is_symlink() for p in (*path.parents, path)),
                "コンテナ用ファイルにシンボリックリンクがあります")
        while True:
            info = path.lstat()
            directory = stat.S_ISDIR(info.st_mode)
            require(directory or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                    "コンテナ用ファイルの種類が不正")
            bits = 0o055 if directory or info.st_mode & 0o100 else 0o044
            if info.st_mode & bits != bits:
                path.chmod(stat.S_IMODE(info.st_mode) | bits)
                changed.append(str(path))
            if path == root:
                break
            path = path.parent
    return changed


def recover_database(number, restored):
    if not any(path.startswith("docker/db/init") for path in restored):
        return
    name = f"loop-{number}-loop-v2-db-1"
    result = subprocess.run(["docker", "inspect", "--format",
                             '{{.State.Restarting}} {{index .Config.Labels "com.docker.compose.project.working_dir"}}',
                             name], capture_output=True, text=True, timeout=15)
    if result.returncode or result.stdout.strip() != f"true {Path.cwd()}":
        return
    log = subprocess.check_output(["docker", "logs", "--tail", "12", name],
                                  stderr=subprocess.STDOUT, text=True, timeout=15)
    if "ls: cannot open directory '/docker-entrypoint-initdb.d/': Permission denied" in log:
        subprocess.run(["docker", "restart", name], check=True, timeout=60)
