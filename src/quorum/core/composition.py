"""Internal composition of already-validated framework records.

Never use for plugin/model input. Those boundaries use normal constructors and
deep copies. Rechecking all immutable history on every delivery is quadratic.
"""
from typing import TypeVar

from quorum.core.contracts import Record, immutable, record_adapters, record_fields

T = TypeVar('T', bound=Record)


def compose(cls: type[T], **values: object) -> T:
    if set(values) != set(record_fields(cls)):
        raise ValueError('Composition requires every declared field')
    def check(value: object) -> None:
        if isinstance(value, Record):
            return  # Framework-owned, validated before admission.
        if isinstance(value, (tuple, frozenset)):
            for child in value:
                check(child)
        else:
            immutable(value)
    for name, adapter in record_adapters(cls):
        adapter.validate_python(values[name], strict=True)
        check(values[name])
    result = object.__new__(cls)
    for name, value in values.items():
        object.__setattr__(result, name, value)
    return result
