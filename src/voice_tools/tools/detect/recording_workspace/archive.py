"""从同一数据库快照导出录音、判定、规则和复核结果。"""
import csv
import hashlib
from io import StringIO
import json
from tempfile import TemporaryFile
from zipfile import ZipFile

from .. import recording_history, store
from .library import file_stamp, folder_config, read_entry, read_findings


def csv_text(value):
    return "'" + value if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')) else value


def _write_audio(bundle, index, file, path, stamp, digest):
    member = f'audio/{index:04}/{path.name}'
    calculated = hashlib.sha256()
    with path.open('rb') as source, bundle.open(member, 'w', force_zip64=True) as target:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            calculated.update(block)
            target.write(block)
    if file_stamp(path) != stamp or calculated.hexdigest() != digest:
        raise ValueError(f'导出过程中录音变化：{file}，请重试')
    return member


def _recording(db, root, role, bundle, index, file, data_only):
    saved = db.execute('SELECT digest FROM recording_workbench_files WHERE root=? AND relative=?',
                      (str(root), file)).fetchone()
    if saved is None:
        raise ValueError('所选录音不在当前目录清单')
    row = dict(file=file, path=None, sha256=None, status='source_missing', evaluations=[])
    try:
        path, stamp, digest = read_entry(db, root, file)
    except (ValueError, OSError):
        if not data_only:
            raise ValueError(f'源录音不可用：{file}。可改选「仅数据」或重新关联原目录。')
        digest = saved['digest']
    else:
        row.update(sha256=digest, status='not_run')
        if not data_only:
            row['path'] = _write_audio(bundle, index, file, path, stamp, digest)
    if digest:
        row['sha256'] = digest
        row['evaluations'] = recording_history.evaluations(db, digest, role)
        if row['status'] != 'source_missing' and row['evaluations']:
            row['status'] = 'evaluated'
        timing = db.execute('SELECT time_origin FROM recording_workbench_audio WHERE digest=?',
                            (digest,)).fetchone()
        row['time_origin'] = timing[0] if timing else 'original_pcm' if row['evaluations'] else None
    return row


def export_archive(database, default_root, request):
    files = request['files']
    if (not isinstance(files, list) or not files or any(not isinstance(file, str) for file in files)
            or len(files) != len(set(files))):
        raise ValueError('请选择要导出的录音')
    archive = TemporaryFile()
    try:
        with ZipFile(archive, 'w', allowZip64=True) as bundle, store.connect(database) as db:
            db.execute('BEGIN')
            root, role = folder_config(db, default_root)
            manifest, findings, snapshots = [], [], {}
            table = StringIO()
            columns = ('file', 'sha256', 'label', 'definition_id', 'version', 'batch_id', 'start_s',
                       'end_s', 'status', 'reviewer', 'reviewed_at', 'comment', 'ai_channel', 'mapping_recorded')
            writer = csv.DictWriter(table, columns)
            writer.writeheader()
            for index, file in enumerate(files, 1):
                row = _recording(db, root, role, bundle, index, file, request.get('data_only'))
                digest = row['sha256']
                if digest:
                    for evaluation in row['evaluations']:
                        key = evaluation['config_hash']
                        if key not in snapshots:
                            rule = db.execute('SELECT config FROM definitions WHERE hash=?', (key,)).fetchone()
                            snapshots[key] = json.loads(rule[0])
                    for finding in read_findings(db, digest, role, history=request.get('history', False)):
                        if request.get('confirmed_only') and finding['status'] not in ('confirmed', 'corrected'):
                            continue
                        item = dict(finding, file=file, sha256=digest)
                        findings.append(item)
                        writer.writerow({field: csv_text(item.get(field, '')) for field in columns})
                manifest.append(row)
            def encode(value):
                return json.dumps(value, ensure_ascii=False, indent=2)

            # A single legacy manifest field can describe only a homogeneous set of evidence.
            channels = {e['ai_channel'] for row in manifest for e in row['evaluations']}
            manifest_channel = channels.pop() if len(channels) == 1 else None
            metadata = dict(schema_version='1.0', ai_channel=manifest_channel, selected_ai_channel=role,
                            scope='history' if request.get('history') else 'current', recordings=manifest)
            bundle.writestr('recordings.json', encode(metadata))
            bundle.writestr('annotations.json', encode(dict(schema_version='1.0', findings=findings)))
            bundle.writestr('annotations.csv', table.getvalue().encode('utf-8-sig'))
            for key, config in snapshots.items():
                bundle.writestr(f'rules/{key}.json', encode(config))
        return archive
    except BaseException:
        archive.close()
        raise
