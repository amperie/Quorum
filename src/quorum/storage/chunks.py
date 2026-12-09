"""Immutable bounded artifact chunks, indexed by logical artifact rows."""
from hashlib import sha256

from .blob_codec import decode, encode, prepare
from .errors import Conflict, IntegrityError
from .models import ArtifactSlice, ArtifactSpec, canonical, now, uid, validate_artifact_bytes
from .ownership import blob_location, check_dependencies
from .selection import select

FORMAT = "quorum.artifact-chunk.v1"
MAGIC = (FORMAT + "\n").encode()
TRAILER = b"QCHUNK1\n"


def member_slice(artifact, blob):
    try:
        part = ArtifactSlice.model_validate(artifact['storage_slice']).model_dump()
        if (blob.get('chunk_format') != FORMAT or blob.get('encoding') != 'identity'
                or part['offset'] < len(MAGIC)
                or part['offset'] + part['stored_size_bytes'] > blob['chunk_data_bytes']
                or blob['chunk_data_bytes'] >= blob['size_bytes']):
            raise ValueError('Invalid chunk range')
        return part
    except (ValueError, KeyError, TypeError) as exc:
        raise IntegrityError('Invalid artifact chunk index') from exc


def decode_member(artifact, part, stored):
    if sha256(stored).hexdigest() != part['stored_sha256']:
        raise IntegrityError('Artifact chunk member checksum differs')
    return decode({**part, 'sha256': artifact['sha256'], 'size_bytes': artifact['size_bytes']}, stored)


class ChunkWriter:
    def __init__(self, projection):
        self.projection = projection
        self.config = projection.config.artifacts
        self.blob = None
        self.buffer = bytearray(MAGIC)
        self.entries = []
        self.index_size = len(canonical({'format': FORMAT, 'members': []}))
        self.names = None

    def put(self, spec, content, *, key):
        p = self.projection
        spec = ArtifactSpec.model_validate(spec).model_dump(mode='json')
        if spec['owner'] != {'kind': 'run', 'id': p.run_id}:
            raise Conflict('Artifact chunk owner differs from the recording run')
        validate_artifact_bytes(spec, content)
        checksum = sha256(content).hexdigest()
        physical, encoded = prepare(content)
        if physical['encoding'] == 'identity':
            compressed = encode(content, 'gzip')
            if not content or len(compressed) < len(encoded):
                encoded = compressed
                physical = {'encoding': 'gzip', 'stored_size_bytes': len(encoded)}
        part = {**physical, 'offset': len(self.buffer), 'stored_sha256': sha256(encoded).hexdigest()}
        entry = {'artifact_id': spec['id'], 'sha256': checksum, 'size_bytes': len(content), **part}
        added = len(canonical(entry)) + bool(self.entries)
        if (self.entries and (len(self.entries) >= self.config.chunk_max_artifacts
                or len(self.buffer) + len(encoded) + self.index_size + added + 8 + len(TRAILER) > self.config.chunk_target_bytes)):
            self.flush()
            part['offset'] = entry['offset'] = len(self.buffer)
            added = len(canonical(entry))
        if len(self.buffer) + len(encoded) + self.index_size + added + 8 + len(TRAILER) > self.config.chunk_target_bytes:
            return None  # Oversized member uses the existing standalone path.

        def publish(state, operation):
            p._owner(state, spec['owner'])
            if self.names is None:
                self.names = {a['logical_name'] for a in select(state, 'artifacts',
                    {'owner.kind': {spec['owner']['kind']}, 'owner.id': {spec['owner']['id']}})}
            if spec['id'] in state['artifacts'] or spec['logical_name'] in self.names:
                raise Conflict('Artifact identity or logical name already exists')
            check_dependencies(state, spec['owner'], spec['dependencies'])
            for identity in spec['dependencies']:
                p._artifact(state, identity)
            if self.blob is None:
                self.blob = {**blob_location(state, spec['owner']), 'id': uid(), 'state': 'ready', 'encoding': 'identity',
                    'chunk_format': FORMAT, 'created_at': now(), 'sha256': '0' * 64,
                    'size_bytes': 0, 'stored_size_bytes': 0}
                p._insert(state, 'blobs', self.blob)
            p._insert(state, 'artifacts', {**spec, 'blob_id': self.blob['id'],
                'sha256': checksum, 'size_bytes': len(content), 'storage_slice': part})
            for dependency in set(spec['dependencies']):
                identity = uid()
                state['artifact_dependencies'][identity] = {'id': identity, 'artifact_id': spec['id'],
                    'required_artifact_id': dependency}
            self.buffer.extend(encoded)
            self.entries.append(entry)
            self.index_size += added
            self.names.add(spec['logical_name'])
            return {'artifact_id': spec['id']}
        return p._mutation('upload', [spec, checksum, len(content)], key, publish)

    def flush(self):
        if not self.entries:
            return
        p = self.projection
        index = canonical({'format': FORMAT, 'members': self.entries})
        content = bytes(self.buffer) + index + len(index).to_bytes(8, 'big') + TRAILER
        if len(content) > self.config.chunk_target_bytes:
            raise IntegrityError('Artifact chunk exceeds configured bound')
        checksum = sha256(content).hexdigest()
        blob = {**self.blob, 'sha256': checksum, 'size_bytes': len(content),
            'stored_size_bytes': len(content), 'chunk_data_bytes': len(self.buffer),
            'object_key': f"{self.blob['owner_prefix']}/chunk-v1-{checksum}"}
        blob['version_id'] = p.backend._publish_recording_blob(blob, content)
        if p.backend._read_blob(blob) != content:
            raise IntegrityError('Artifact chunk failed publication verification')
        p.state['blobs'][blob['id']] = blob
        self.blob = None
        self.buffer = bytearray(MAGIC)
        self.entries = []
        self.index_size = len(canonical({'format': FORMAT, 'members': []}))
