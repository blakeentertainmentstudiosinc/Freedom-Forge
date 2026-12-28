"""Export limits shared by desktop HTTP transport and disk-backed file exports.

10 GiB is a Forge export policy, not a promise that a single native CAK
entry or overlay CAK can encode 10 GiB. Those native format constraints remain.
"""
MAX_EXPORT_BYTES = 10 * 1024 ** 3
EXPORT_CHUNK_BYTES = 1024 * 1024

def check_export_size(size):
    if type(size) is not int or size < 0 or size > MAX_EXPORT_BYTES:
        raise ValueError('An exported file cannot exceed 10 GiB')
    return size
