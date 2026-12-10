"""Prepare final artifact objects locally before reserving remote uploads."""
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from .blob_codec import encode, prepare
from .chunks import FORMAT, MAGIC, TRAILER
from .models import canonical


def pack_import(tables, contents, limits, preserved=()):
    artifacts = tables['artifacts']
    preserved = set(preserved)
    names = {(a['owner_prefix'], a['logical_name']): a for a in artifacts.values()}
    views = {}
    for artifact in artifacts.values():
        name = artifact['logical_name']
        if not name.startswith('model-') or not name.endswith('-request.json'):
            continue
        source = names.get((artifact['owner_prefix'], name.removesuffix('-request.json') + '-record.json'))
        if (source is None or artifact['blob_id'] in preserved or source['blob_id'] in preserved
                or any(source.get(k) != artifact.get(k) for k in ('access_class', 'subject_id'))):
            continue
        offset = contents[source['blob_id']].find(contents[artifact['blob_id']])
        if offset >= 0:
            views[artifact['id']] = source, offset

    groups = {}
    for artifact in sorted(artifacts.values(), key=lambda a: a['id']):
        if (limits.chunk_enabled and artifact['id'] not in views and artifact['blob_id'] not in preserved
                and artifact['size_bytes'] <= min(limits.chunk_member_bytes, limits.max_upload_bytes)):
            groups.setdefault(artifact['owner_prefix'], []).append(artifact)

    physical = {}
    for prefix, members in groups.items():
        buffer, entries, pending = bytearray(MAGIC), [], []

        def flush():
            if not entries:
                return
            index = canonical({'format': FORMAT, 'members': entries})
            content = bytes(buffer) + index + len(index).to_bytes(8, 'big') + TRAILER
            checksum = sha256(content).hexdigest()
            identity = str(uuid5(NAMESPACE_URL, prefix + ':chunk-v1:' + checksum))
            tables['blobs'][identity] = dict(id=identity, owner_prefix=prefix,
                experiment_id=pending[0]['experiment_id'], sha256=checksum, size_bytes=len(content),
                encoding='identity', stored_size_bytes=len(content), chunk_format=FORMAT,
                chunk_data_bytes=len(buffer), state='ready', created_at=pending[0]['created_at'])
            contents[identity] = content
            physical[identity] = ({'encoding': 'identity', 'stored_size_bytes': len(content)}, content)
            for artifact in pending:
                artifact['blob_id'] = identity
            buffer[:] = MAGIC
            entries.clear()
            pending.clear()

        for artifact in members:
            content = contents[artifact['blob_id']]
            metadata, encoded = prepare(content)
            if metadata['encoding'] == 'identity':
                compressed = encode(content, 'gzip')
                if not content or len(compressed) < len(encoded):
                    encoded = compressed
                    metadata = {'encoding': 'gzip', 'stored_size_bytes': len(encoded)}
            part = {**metadata, 'offset': len(buffer), 'stored_sha256': sha256(encoded).hexdigest()}
            entry = {'artifact_id': artifact['id'], 'sha256': artifact['sha256'],
                     'size_bytes': len(content), **part}

            def fits():
                return (len(entries) < limits.chunk_max_artifacts and len(buffer) + len(encoded)
                        + len(canonical({'format': FORMAT, 'members': entries + [entry]}))
                        + 8 + len(TRAILER) <= limits.chunk_target_bytes)

            if not fits():
                flush()
                part['offset'] = entry['offset'] = len(buffer)
            if not fits():
                continue  # Oversized member retains the standalone representation.
            artifact['storage_slice'] = part
            buffer.extend(encoded)
            entries.append(entry)
            pending.append(artifact)
        flush()

    for identity, (source, offset) in views.items():
        artifact = artifacts[identity]
        artifact['blob_id'] = source['blob_id']
        artifact['storage_projection'] = dict(offset=offset, source_size_bytes=source['size_bytes'],
                                              source_sha256=source['sha256'])
        if source.get('storage_slice'):
            artifact['storage_slice'] = dict(source['storage_slice'])
    used = {a['blob_id'] for a in artifacts.values()}
    tables['blobs'] = {identity: blob for identity, blob in tables['blobs'].items() if identity in used}
    for identity in list(contents):
        if identity not in used:
            del contents[identity]
    for identity, content in contents.items():
        if identity not in physical:
            physical[identity] = prepare(content)
    return physical
