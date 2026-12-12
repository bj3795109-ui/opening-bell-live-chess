"""gRPC stubs for the analysis service. Regenerated on the fly if the committed stubs do not match the
installed protobuf runtime (see scripts/gen_proto.py)."""
import subprocess
import sys
from pathlib import Path

try:
    from . import analysis_pb2, analysis_pb2_grpc  # noqa: F401
except Exception:  # noqa: BLE001 - stale stubs / protobuf runtime mismatch
    subprocess.check_call([sys.executable, str(Path(__file__).resolve().parents[2] / "scripts" / "gen_proto.py")])
    from . import analysis_pb2, analysis_pb2_grpc  # noqa: F401
