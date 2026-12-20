"""关联目录、录音清单、文件变更检测和复核记录的读取。"""
import json
import os
from pathlib import Path

from voice_tools.core.files import sha256
from .. import recording_history, store
from ..definition import canonical

FORMATS = {'.wav', '.flac', '.mp3', '.m4a', '.ogg'}


def browse_folders(request):
    selected = request.get('folder', '')
    if not isinstance(selected, str):
        raise ValueError('请选择有效的文件夹')
    try:
        directory = Path(selected).expanduser() if selected else Path.home()
        if not directory.is_absolute():
            raise ValueError('请输入绝对路径，或从主目录开始浏览')
        directory = directory.resolve(strict=True)
        children = []
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.name.startswith('.') and not request.get('show_hidden'):
                    continue
                try:
                    if entry.is_dir():
                        children.append({'name': entry.name, 'path': entry.path})
                except OSError:
                    continue
    except PermissionError:
        raise ValueError('没有权限浏览这个文件夹，可以选择其他目录') from None
    except (OSError, RuntimeError):
        raise ValueError('无法打开这个文件夹，可以从主目录重新选择') from None
    children.sort(key=lambda child: (child['name'].casefold(), child['name']))
    parent = str(directory.parent) if directory.parent != directory else None
    return dict(folder=str(directory), parent=parent, children=children)


def file_stamp(path):
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def public_finding(finding):
    return {key: value for key, value in finding.items() if key != 'sources'}


def folder_config(db, default_root):
    saved = db.execute('SELECT root,ai_channel FROM recording_workbench_config WHERE id=1').fetchone()
    return (Path(saved['root']), saved['ai_channel']) if saved else (default_root, None)


def scan(db, root):
    if root is None:
        return
    if not root.is_dir():
        return
    for path in root.rglob('*'):
        if path.suffix.lower() not in FORMATS or path.is_symlink():
            continue
        try:
            if not path.is_file() or path.resolve() != path:
                continue
            stamp = canonical(file_stamp(path))
        except OSError:
            continue
        db.execute('''INSERT INTO recording_workbench_files VALUES (?, ?, ?, NULL)
                   ON CONFLICT(root,relative) DO UPDATE SET stamp=excluded.stamp,digest=NULL
                   WHERE stamp!=excluded.stamp''', (str(root), path.relative_to(root).as_posix(), stamp))


def read_entry(db, root, relative):
    row = db.execute('SELECT * FROM recording_workbench_files WHERE root=? AND relative=?',
                     (str(root), relative)).fetchone()
    if row is None or root is None:
        raise ValueError('录音不在已关联的目录清单中，请刷新文件夹')
    path = root / relative
    if path.resolve() != path or not path.is_file():
        raise ValueError('源录音已移走或不可读取')
    stamp = file_stamp(path)
    digest = row['digest'] if json.loads(row['stamp']) == stamp else None
    if digest is None:
        digest = sha256(path)
        if file_stamp(path) != stamp:
            raise ValueError('源录音在读取期间变化，请重试')
        db.execute('UPDATE recording_workbench_files SET stamp=?,digest=? WHERE root=? AND relative=?',
                   (canonical(stamp), digest, str(root), relative))
    return path, stamp, digest


def list_entries(db, root, channel):
    rows = db.execute('SELECT relative,stamp,digest FROM recording_workbench_files WHERE root=? ORDER BY relative',
                      (str(root),)).fetchall()
    counts = {}
    durations = dict(db.execute('SELECT id,duration_s FROM recordings'))
    processed = {r[0] for r in db.execute('SELECT DISTINCT recording_id FROM evaluations')}
    known = {}
    for row in db.execute('SELECT id,sources FROM recordings'):
        for source in json.loads(row['sources']):
            known[source] = row['id']
    result = []
    for row in rows:
        relative = row['relative']
        path = root / relative
        try:
            exists = path.resolve() == path and path.is_file()
            fresh = exists and file_stamp(path) == json.loads(row['stamp'])
        except OSError:
            exists = fresh = False
        digest = row['digest'] if fresh else None
        if digest:
            if digest not in counts:
                counts[digest] = len(recording_history.current_ids(db, digest, channel))
            status = 'completed' if digest in processed else 'not_run'
        elif fresh and str(path) in known:
            status = 'history'
        else:
            status = 'not_run' if exists else 'missing'
        result.append(dict(id=relative, size=json.loads(row['stamp'])[2], status=status,
                           findings=counts.get(digest, 0), duration=durations.get(digest)))
    return result


def read_findings(db, digest, channel, *, history=False):
    selected = None if history else recording_history.current_ids(db, digest, channel)
    snapshots = dict(db.execute('''SELECT m.batch_id,m.ai_channel FROM recording_workbench_batch_channels m
                                JOIN evaluations e USING(batch_id) WHERE e.recording_id=?''', (digest,)))
    result = []
    for row in store.query(db, exact_recording=digest):
        if selected is None or row['id'] in selected:
            batch = row['batch_id']
            result.append(dict(public_finding(row), ai_channel=snapshots.get(batch), mapping_recorded=batch in snapshots))
    return result
