"""Release gate for a directory with all three local frozen Nano checkpoints."""
import argparse
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import nano_safetensors as adapter


def _blob(header, data):
    pad = b" " * (-len(header) % 8)
    return (len(header) + len(pad)).to_bytes(8, "little") + header + pad + data


def verify(root):
    paths = {seed: root / f"nano-4x128-seed-{seed}.safetensors" for seed in (17, 23, 41)}
    with patch("socket.socket", side_effect=AssertionError("network socket requested")), \
         patch.object(adapter.nano, "fit", side_effect=AssertionError("fit requested")), \
         patch.object(adapter.nano.Nano, "__init__", side_effect=AssertionError("init requested")):
        valid = [adapter.replay(path, seed) for seed, path in paths.items()]
        data = paths[17].read_bytes()
        length = int.from_bytes(data[:8], "little")
        header = data[8:8 + length].rstrip()
        body = data[8 + length:]
        parsed = json.loads(header)
        overlap = json.loads(header)
        overlap["bias1"]["data_offsets"] = overlap["bias0"]["data_offsets"]
        bad_dtype = json.loads(header)
        bad_dtype["bias0"]["dtype"] = "I32"
        cases = {
            "truncated": (17, data[:-1]),
            "oversized_header": (17, (adapter.MAX_HEADER + 1).to_bytes(8, "little")),
            "wrong_seed": (23, data),
            "trailing_bytes": (17, data + b"x"),
            "duplicate_key": (17, _blob(header[:-1] + b',"bias0":{}}', body)),
            "overlap": (17, _blob(json.dumps(overlap).encode(), body)),
            "wrong_dtype": (17, _blob(json.dumps(bad_dtype).encode(), body)),
            "payload_tamper": (17, data[:-1] + bytes([data[-1] ^ 1])),
        }
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d) / "negative.safetensors"
            for label, (seed, content) in cases.items():
                tmp.write_bytes(content)
                try:
                    adapter.load_checkpoint(tmp, seed)
                except ValueError:
                    continue
                raise AssertionError(f"accepted invalid checkpoint: {label}")
            # Field ordering is not part of the frozen tensor identity.
            reencoded = dict(reversed(list(parsed.items())))
            tmp.write_bytes(_blob(json.dumps(reencoded).encode(), body))
            if adapter.replay(tmp, 17) != valid[0]:
                raise AssertionError("header key order changes inference")
    return {"replays": valid, "rejected_invalid": sorted(cases),
            "network_socket_and_fit_disallowed": True}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("local_release_dir", type=Path)
    print(json.dumps(verify(cli.parse_args().local_release_dir), sort_keys=True))
